"""The editing brain: phrases -> retakes (keep the LAST take) -> script order -> fillers -> frame cuts."""
from dataclasses import dataclass, field
import math

from rapidfuzz import fuzz

from .text import key, word_key


@dataclass
class Phrase:
    clip: int                 # index into clips (recording order)
    first: int                # word index range [first, last)
    last: int
    start: float
    end: float
    text: str
    key: str
    status: str = 'kept'      # kept | retake | off_script | noise
    reason: str = ''
    score: float = 0.0
    script_start: int = -1    # position inside the normalised script
    script_end: int = -1
    removed_words: list = field(default_factory=list)   # [(word index, 'filler'|'repeat')]


@dataclass
class Cut:
    clip: int
    start_frame: int
    end_frame: int

    @property
    def duration(self):
        return self.end_frame - self.start_frame


# ---------------------------------------------------------------- phrases

def build_phrases(clip_index, words, max_gap=0.6):
    """Split a clip's words into phrases at sentence ends or real pauses."""
    phrases, begin = [], 0
    for i in range(1, len(words) + 1):
        end_here = i == len(words)
        if not end_here:
            gap = words[i].start - words[i - 1].end
            sentence_end = words[i - 1].text[-1:] in '.?!।…'
            end_here = gap >= max_gap or (sentence_end and gap >= 0.2)
        if end_here:
            chunk = words[begin:i]
            text = ' '.join(w.text for w in chunk)
            phrases.append(Phrase(clip_index, begin, i, chunk[0].start, chunk[-1].end, text, key(text)))
            begin = i
    return phrases


def mark_noise(phrases, min_chars=4):
    for p in phrases:
        if len(p.key.replace(' ', '')) < min_chars:
            p.status, p.reason = 'noise', 'too short to be a line'


# ---------------------------------------------------------------- script mode

def build_script(sentences):
    """One normalised script string, plus where each sentence sits inside it."""
    spans, parts, position = [], [], 0
    for s in sentences:
        k = key(s)
        spans.append((position, position + len(k)))
        parts.append(k)
        position += len(k) + 1
    return ' '.join(parts), spans


def arrange_by_script(phrases, script_key, sentence_spans, min_score=60, overlap_limit=0.6):
    """Place every phrase in the script. Where several takes cover the same lines, keep the LAST one."""
    for p in phrases:
        if p.status != 'kept':
            continue
        a = fuzz.partial_ratio_alignment(p.key, script_key)
        p.script_start, p.script_end = a.dest_start, a.dest_end   # dest = position in the script
        p.score = round(a.score, 1)
        if a.score < min_score:
            p.status, p.reason = 'off_script', f'not in the script (match {a.score:.0f}%)'

    accepted = []
    for p in reversed([p for p in phrases if p.status == 'kept']):   # newest first
        length = max(1, p.script_end - p.script_start)
        overlap = max([max(0, min(p.script_end, q.script_end) - max(p.script_start, q.script_start)) / length
                       for q in accepted] + [0])
        if overlap >= overlap_limit:
            newer = max(accepted, key=lambda q: min(p.script_end, q.script_end) - max(p.script_start, q.script_start))
            p.status, p.reason = 'retake', f'a later take was kept: "{newer.text[:60]}"'
        else:
            accepted.append(p)

    # Safety net: a script sentence nobody covers is restored from its best dropped take.
    missing = []
    for index, (s, e) in enumerate(sentence_spans):
        if _covered(s, e, accepted):
            continue
        candidates = [p for p in phrases if p.status == 'retake' and _overlap(s, e, p) > 0]
        if candidates:
            best = max(candidates, key=lambda p: (_overlap(s, e, p), p.clip, p.start))
            best.status, best.reason = 'kept', 'restored: only take with this line'
            accepted.append(best)
        else:
            missing.append(index)
    return missing


def _overlap(s, e, p):
    return max(0, min(e, p.script_end) - max(s, p.script_start))


def _covered(s, e, phrases):
    return sum(_overlap(s, e, p) for p in phrases) >= 0.5 * max(1, e - s)


def ordered_kept(phrases, by_script):
    kept = [p for p in phrases if p.status == 'kept']
    if by_script:
        return sorted(kept, key=lambda p: (p.script_start, p.clip, p.start))
    return sorted(kept, key=lambda p: (p.clip, p.start))


# ---------------------------------------------------------------- fillers and stutters

def mark_word_removals(phrase, words, fillers, remove_fillers=True, remove_repeats=True):
    phrase.removed_words = []
    keys = [word_key(w.text) for w in words[phrase.first:phrase.last]]
    for offset, k in enumerate(keys):
        index = phrase.first + offset
        if remove_fillers and k in fillers:
            phrase.removed_words.append((index, 'filler'))
    if remove_repeats:  # "chair chair chair chair ka" -> keep the last "chair"
        run = 0
        for offset in range(1, len(keys) + 1):
            if offset < len(keys) and keys[offset] and keys[offset] == keys[offset - 1]:
                run += 1
                continue
            if run >= 2:
                for back in range(offset - run - 1, offset - 1):
                    phrase.removed_words.append((phrase.first + back, 'repeat'))
            run = 0
    phrase.removed_words = sorted(set(phrase.removed_words))
    if len(phrase.removed_words) == phrase.last - phrase.first:  # never empty a whole phrase
        phrase.removed_words = []


# ---------------------------------------------------------------- frame cuts

MAX_EDGE_EXTENSION = 0.4   # seconds a VAD region may stretch a phrase edge


def phrase_cuts(phrase, words, neighbours, media, pre_pad=0.10, post_pad=0.20, speech=None):
    """Time ranges for one phrase, padded but never reaching into a neighbouring phrase.

    `speech` (optional) is a list of VAD speech regions for this clip. When a region continues past
    the last kept word's end (or starts before the first kept word), the edge is stretched to cover it,
    so a trailing syllable that Whisper timed too early is not clipped.
    """
    removed = {i for i, _ in phrase.removed_words}
    kept_idx = [i for i in range(phrase.first, phrase.last) if i not in removed]
    previous_end, next_start = neighbours
    lo_bound = max(0.0, (previous_end + words[phrase.first].start) / 2 if previous_end is not None else 0.0)
    hi_bound = min(media.duration,
                   (words[phrase.last - 1].end + next_start) / 2 if next_start is not None else media.duration)
    # A removed filler right before/after the kept words must stay outside the edges.
    leading = [i for i in removed if i < kept_idx[0]]
    trailing = [i for i in removed if i > kept_idx[-1]]
    if leading:
        lo_bound = max(lo_bound, words[max(leading)].end)
    if trailing:
        hi_bound = min(hi_bound, words[min(trailing)].start)
    first_start, last_end = words[kept_idx[0]].start, words[kept_idx[-1]].end
    lo = max(lo_bound, first_start - pre_pad)
    hi = min(hi_bound, last_end + post_pad)
    for a, b in speech or ():
        if a <= last_end <= b:
            hi = max(hi, min(b, last_end + MAX_EDGE_EXTENSION, hi_bound))
        if a <= first_start <= b:
            lo = min(lo, max(a, first_start - MAX_EDGE_EXTENSION, lo_bound))
    ranges, current = [], lo
    for i in sorted(removed):
        if i < kept_idx[0] or i > kept_idx[-1]:
            continue  # leading/trailing removals are already outside [lo, hi]
        before = words[i - 1].end if i > phrase.first else lo
        after = words[i + 1].start if i + 1 < phrase.last else hi
        cut_from = max(before, words[i].start - 0.02)
        cut_to = min(after, words[i].end + 0.02)
        if cut_to > cut_from:
            ranges.append((current, cut_from))
            current = cut_to
    ranges.append((current, hi))
    fps = float(media.rate)
    limit = math.floor(media.duration * fps + 1e-6)
    frames = []
    for a, b in ranges:
        fa, fb = max(0, math.floor(a * fps)), min(limit, math.ceil(b * fps))
        if fb - fa >= 2:
            if frames and fa - frames[-1][1] <= 1:
                frames[-1] = (frames[-1][0], fb)
            else:
                frames.append((fa, fb))
    return [Cut(phrase.clip, a, b) for a, b in frames]


def neighbours_of(phrase, all_phrases):
    """Ends/starts of the phrases right before and after, inside the same clip."""
    same = sorted((p for p in all_phrases if p.clip == phrase.clip), key=lambda p: p.start)
    i = same.index(phrase)
    return (same[i - 1].end if i > 0 else None, same[i + 1].start if i + 1 < len(same) else None)
