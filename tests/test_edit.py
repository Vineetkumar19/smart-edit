"""Pure-logic tests (no speech model needed). Run:  python tests/test_edit.py   (or python -m pytest tests)"""
from dataclasses import dataclass
from fractions import Fraction
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from rapidfuzz import fuzz

from smart_edit.edit import (arrange_by_script, build_phrases, build_script, mark_word_removals,
                             ordered_kept, phrase_cuts)
from smart_edit.text import filler_keys, key, split_script
from smart_edit.transcribe import Word


def words_from(text, start=0.0, step=0.4, pause_after=()):
    """Fake word timings: one word every `step` seconds, a 1 s pause after indexes in pause_after."""
    out, t = [], start
    for i, w in enumerate(text.split()):
        out.append(Word(w, t, t + step * 0.8))
        t += step + (1.0 if i in pause_after else 0)
    return out


@dataclass
class FakeMedia:
    duration: float
    fps: str = '30'

    @property
    def rate(self):
        return Fraction(self.fps)


def test_sound_keys_match_spellings():
    assert fuzz.ratio(key('cheezein'), key('ciizem')) >= 70
    assert fuzz.ratio(key('PG mein basic cheezein hongi hi'), key('PG mem to basic ciize homgii hii')) >= 75


def test_split_script():
    parts = split_script('Wi-Fi? Nahi. Fridge? Nahi.\n\nBed mast hai… Next episode!')
    assert parts == ['Wi-Fi?', 'Nahi.', 'Fridge?', 'Nahi.', 'Bed mast hai…', 'Next episode!']


def test_last_take_wins_and_missing_line_reported():
    sentences = ['Toh flat nahi mila PG le liya.', 'Socha PG mein toh basic cheezein hongi hi.',
                 'Next episode Rapido ka scam.']
    script_key, spans = build_script(sentences)
    clip0 = words_from('toh flat nahi mila PG le liya')
    clip1 = words_from('socha chalo PG mein toh saari cheezein hongi hi '
                       'socha PG mein toh basic cheezein hongi hi', pause_after={8})
    phrases = build_phrases(0, clip0) + build_phrases(1, clip1)
    assert len(phrases) == 3
    missing = arrange_by_script(phrases, script_key, spans)
    kept = ordered_kept(phrases, by_script=True)
    assert [p.text.split()[:2] for p in kept] == [['toh', 'flat'], ['socha', 'PG']]   # second take kept
    assert phrases[1].status == 'retake'
    assert missing == [2]                                                               # line 3 never recorded


def test_fillers_and_stutters_removed():
    words = words_from('umm chair chair chair ka character assassination uh na hi karun')
    phrase = build_phrases(0, words)[0]
    mark_word_removals(phrase, words, filler_keys())
    removed = {words[i].text: kind for i, kind in phrase.removed_words}
    assert removed['umm'] == 'filler' and removed['uh'] == 'filler'
    assert [i for i, kind in phrase.removed_words if kind == 'repeat'] == [1, 2]       # last "chair" stays
    cuts = phrase_cuts(phrase, words, (None, None), FakeMedia(10))
    assert cuts and all(c.end_frame > c.start_frame for c in cuts)


def test_two_repeats_are_kept():
    words = words_from('nahi nahi bilkul nahi')
    phrase = build_phrases(0, words)[0]
    mark_word_removals(phrase, words, filler_keys())
    assert phrase.removed_words == []


def test_vad_extends_clipped_word_ending():
    words = words_from('bed mast hai')                   # last word ends at 0.8 + 0.32 = 1.12 s
    phrase = build_phrases(0, words)[0]
    mark_word_removals(phrase, words, filler_keys())
    media = FakeMedia(10)
    plain = phrase_cuts(phrase, words, (None, None), media)
    stretched = phrase_cuts(phrase, words, (None, None), media, speech=[(0.0, 1.45)])
    assert stretched[-1].end_frame > plain[-1].end_frame                    # voice continued past the word
    assert stretched[-1].end_frame <= round((1.12 + 0.4) * 30) + 1          # never more than +0.4 s
    capped = phrase_cuts(phrase, words, (None, 1.3), media, speech=[(0.0, 3.0)])
    assert capped[-1].end_frame <= round((1.12 + 1.3) / 2 * 30) + 1         # never into the next phrase


def test_loudness_gain_sanity():
    import numpy as np
    from smart_edit.loudness import gain_for, PEAK_LIMIT
    sr = 16000
    t = np.arange(sr * 3) / sr
    quiet = (0.02 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    gain, measured = gain_for(quiet, sr)
    assert measured is not None and gain > 1                                 # quiet voice gets boosted
    assert float(np.max(np.abs(quiet))) * gain <= PEAK_LIMIT + 1e-6          # but never clips
    loud = (0.8 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    assert gain_for(loud, sr)[0] < 1                                         # too loud gets turned down
    assert gain_for(np.zeros(sr * 3, np.float32), sr)[0] == 1.0              # silence: untouched


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
            print('ok', name)
