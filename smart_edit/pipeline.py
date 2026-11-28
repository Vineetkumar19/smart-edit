"""Smart Edit run: prepare clips -> transcribe -> retakes/script order -> fillers -> MP4 + XML + report."""
from dataclasses import asdict, dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path
import json
import math
import os
import re
import shutil
import time

from .edit import (build_phrases, mark_noise, build_script, arrange_by_script,
                   ordered_kept, mark_word_removals, phrase_cuts, neighbours_of)
from .media import (EXTENSIONS, conform_video, extract_audio, fingerprint, prepare_media, read_audio,
                    valid_analysis_wav, CONFORM_VERSION)
from .premiere import export_xml
from .render import render_mp4
from .report import write_report
from .text import filler_keys, split_script, romanize
from .transcribe import Transcriber, Word
from .vad import SpeechDetector, THRESHOLD as VAD_THRESHOLD
from .loudness import gain_for, TARGET_LUFS

FORMATS = {'source': None, 'vertical': (1080, 1920), 'horizontal': (1920, 1080), 'square': (1080, 1080)}


@dataclass
class Options:
    script: Path | None = None
    model: str = 'turbo'
    language: str = 'hi'
    device: str = 'cpu'
    cpu_threads: int = 4
    retakes: bool = True
    fillers: bool = True
    repeats: bool = True
    extra_fillers: tuple = ()
    order: str = 'script'          # script | recorded
    output_format: str = 'source'
    mp4: bool = True
    quality: int = 18
    loudness: bool = True          # bring the voice to -14 LUFS (Reels/Shorts level)


def natural_key(path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', path.name)]


def find_videos(inputs):
    found = []
    for item in inputs:
        path = Path(item).expanduser().resolve()
        if path.is_file() and path.suffix.lower() in EXTENSIONS:
            found.append(path)
        elif path.is_dir():
            found += sorted((p for p in path.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS), key=natural_key)
        elif path.is_file():
            raise ValueError(f'Not a supported video: {path.name}')
        else:
            raise FileNotFoundError(f'Not found: {path}')
    if not found:
        raise ValueError('No videos found. Put your clips in the "input" folder or pass a folder path.')
    return list(dict.fromkeys(found))


def find_script(inputs, explicit):
    if explicit:
        return Path(explicit).expanduser().resolve()
    for item in inputs:
        folder = Path(item) if Path(item).is_dir() else Path(item).parent
        for name in ('script.txt', 'Script.txt', 'SCRIPT.txt'):
            if (folder / name).is_file():
                return (folder / name).resolve()
    return None


def _link_or_copy(source, destination):
    try:
        os.link(source, destination)
    except OSError:
        shutil.copyfile(source, destination)


def prepare_all(videos, cache_root, progress):
    medias, notes = [], []
    for v in videos:
        m, note = prepare_media(v, cache_root / 'conformed', progress)
        medias.append(m)
        notes.append(note)
    if len({m.rate for m in medias}) > 1:   # one timeline needs one frame rate
        progress('  Clips have different frame rates; making 30 fps copies so they fit one timeline...')
        for i, (v, m) in enumerate(zip(videos, medias)):
            if m.rate != Fraction(30):
                copy = cache_root / 'conformed' / f'{v.stem}-{fingerprint(v)[:16]}-{CONFORM_VERSION}-30fps.mp4'
                medias[i] = conform_video(v, copy, progress) if not copy.exists() else prepare_media(copy, cache_root / 'conformed')[0]
                notes[i] = 'converted to 30 fps to match the other clips'
    return medias, notes


def clip_folder(video, media, cache_root):
    return cache_root / fingerprint(video) / Path(media.path).stem


def analysis_wav(video, media, cache_root):
    """16 kHz mono WAV of the clip (used for speech-to-text, VAD and loudness). Made once, then reused."""
    wav = clip_folder(video, media, cache_root) / 'analysis.wav'
    if not valid_analysis_wav(wav, media):
        partial = wav.with_name('analysis.partial.wav')
        extract_audio(media, partial)
        partial.replace(wav)
    return wav


def transcribe_all(videos, medias, cache_root, options, progress):
    transcriber, all_words = None, []
    for i, (v, m) in enumerate(zip(videos, medias)):
        cached = clip_folder(v, m, cache_root) / f'words-{options.model}-{options.language}.json'
        if cached.exists():
            words = [Word(**w) for w in json.loads(cached.read_text(encoding='utf-8'))]
        else:
            wav = analysis_wav(v, m, cache_root)
            if transcriber is None:
                progress(f'  Loading the speech model ({options.model}). First time downloads it once...')
                transcriber = Transcriber(options.model, options.device, options.language, options.cpu_threads, progress)
            progress(f'  Listening to clip {i + 1}/{len(videos)}: {v.name}')
            words = transcriber(read_audio(wav))
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_text(json.dumps([asdict(w) for w in words], ensure_ascii=False), encoding='utf-8')
        all_words.append(words)
    return all_words


def speech_all(videos, medias, cache_root, options, progress):
    """Silero VAD speech regions per clip, so cut edges never clip a word ending."""
    detector, regions = None, []
    for i, (v, m) in enumerate(zip(videos, medias)):
        cached = clip_folder(v, m, cache_root) / f'speech-vad-{VAD_THRESHOLD}.json'
        if cached.exists():
            found = [tuple(r) for r in json.loads(cached.read_text(encoding='utf-8'))]
        else:
            wav = analysis_wav(v, m, cache_root)
            if detector is None:
                detector = SpeechDetector(options.cpu_threads)
            progress(f'  Checking word edges in clip {i + 1}/{len(videos)}')
            found = detector.regions(wav, m.duration)
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_text(json.dumps(found), encoding='utf-8')
        regions.append(found)
    return regions


def kept_audio(cuts, medias, wavs):
    """The 16 kHz mono audio of the final edit, for measuring loudness."""
    import numpy as np
    pieces = []
    for c in cuts:
        fps = float(medias[c.clip].rate)
        pieces.append(read_audio(wavs[c.clip], c.start_frame / fps, c.end_frame / fps))
    return np.concatenate(pieces) if pieces else None


def run(inputs, output_root, options, progress=print):
    started = time.monotonic()
    videos = find_videos(inputs)
    script_path = find_script(inputs, options.script)
    output_root = Path(output_root).resolve()
    cache_root = output_root / '.cache'
    batch = output_root / datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    batch.mkdir(parents=True, exist_ok=False)
    progress(f'{len(videos)} clip(s), in this recording order: ' + ', '.join(v.name for v in videos))
    if not script_path:
        raise ValueError('Smart Edit needs your script (script.txt).')
    progress(f'Script: {script_path}')

    progress('\nPreparing clips')
    medias, notes = prepare_all(videos, cache_root, progress)
    progress('\nTranscribing (100% on this computer)')
    words = transcribe_all(videos, medias, cache_root, options, progress)
    speech = speech_all(videos, medias, cache_root, options, progress)

    progress('\nEditing')
    phrases = [p for i, w in enumerate(words) for p in build_phrases(i, w)]
    if not phrases:
        raise ValueError('No speech was recognised in these clips.')
    mark_noise(phrases)
    sentences, missing = [], []
    if script_path:
        sentences = split_script(script_path.read_text(encoding='utf-8-sig'))
        script_key, spans = build_script(sentences)
        missing = arrange_by_script(phrases, script_key, spans)
    if not options.retakes:   # user wants every take kept
        for p in phrases:
            if p.status == 'retake':
                p.status, p.reason = 'kept', ''
    ordered = ordered_kept(phrases, by_script=bool(script_path) and options.order == 'script')
    if not ordered:
        raise ValueError('Nothing matched. Check that the script belongs to these clips, or run without --script.')

    fillers = filler_keys(options.extra_fillers)
    cuts, labels = [], []
    for p in ordered:
        mark_word_removals(p, words[p.clip], fillers, options.fillers, options.repeats)
        for c in phrase_cuts(p, words[p.clip], neighbours_of(p, phrases), medias[p.clip], speech=speech[p.clip]):
            cuts.append(c)
            labels.append(romanize(p.text))
    if not cuts:
        raise ValueError('Nothing left to export after editing.')

    loudness = {'target': TARGET_LUFS, 'measured_lufs': None, 'gain_db': 0.0, 'applied': False}
    gain = 1.0
    if options.loudness and options.mp4:
        wavs = [analysis_wav(v, m, cache_root) for v, m in zip(videos, medias)]   # before media paths change
        # The analysis audio is mono; a stereo export plays about 3 dB louder, so correct for it.
        stereo = any(medias[c.clip].channels >= 2 for c in cuts)
        gain, measured = gain_for(kept_audio(cuts, medias, wavs), 16000,
                                  offset_db=10 * math.log10(2) if stereo else 0.0)
        gain = float(gain)
        loudness.update(measured_lufs=None if measured is None else float(measured),
                        gain_db=round(20 * math.log10(gain), 1), applied=bool(abs(gain - 1.0) > 1e-6))
        if measured is not None:
            progress(f'  Voice loudness {measured} LUFS -> adjusting {loudness["gain_db"]:+.1f} dB for Reels/Shorts level')

    (batch / 'media').mkdir()
    for i, m in enumerate(medias):
        if any(c.clip == i for c in cuts):
            target = batch / 'media' / f'{i + 1:02d}-{Path(videos[i]).stem}{Path(m.path).suffix.lower()}'
            _link_or_copy(m.path, target)
            m.path = str(target.resolve())

    first = medias[cuts[0].clip]
    canvas = FORMATS[options.output_format] or (first.width // 2 * 2, first.height // 2 * 2)
    export_xml(batch / 'timeline.xml', cuts, medias, canvas, labels)
    fps = float(first.rate)
    report = {
        'status': 'READY', 'script': str(script_path) if script_path else None,
        'clips': [{'name': v.name, 'seconds': round(m.duration, 2), 'note': n} for v, m, n in zip(videos, medias, notes)],
        'original_seconds': round(sum(m.duration for m in medias), 2),
        'edited_seconds': round(sum(c.duration for c in cuts) / fps, 2),
        'mp4_created': False, 'settings': {k: (str(v) if isinstance(v, Path) else v) for k, v in asdict(options).items()},
        'kept': [], 'retakes_removed': [], 'off_script': [], 'fillers_removed': [],
        'missing_script_lines': [sentences[i] for i in missing],
        'loudness': loudness,
    }
    for p in ordered:
        report['kept'].append({'clip': videos[p.clip].name, 'start': round(p.start, 2), 'end': round(p.end, 2),
                               'text': romanize(p.text), 'match': p.score, 'note': p.reason})
        for index, kind in p.removed_words:
            w = words[p.clip][index]
            report['fillers_removed'].append({'clip': videos[p.clip].name, 'time': round(w.start, 2),
                                              'word': romanize(w.text), 'kind': kind})
    for p in phrases:
        if p.status == 'retake':
            report['retakes_removed'].append({'clip': videos[p.clip].name, 'start': round(p.start, 2),
                                              'text': romanize(p.text), 'reason': romanize(p.reason)})
        elif p.status == 'off_script':
            report['off_script'].append({'clip': videos[p.clip].name, 'start': round(p.start, 2),
                                         'text': romanize(p.text), 'reason': p.reason})
    progress(f'  Kept {len(ordered)} lines, removed {len(report["retakes_removed"])} retakes, '
             f'{len(report["fillers_removed"])} filler/stutter words, {len(report["off_script"])} off-script bits.')
    if missing:
        progress(f'  Note: {len(missing)} script line(s) were not found in the clips (listed in the report).')

    if options.mp4:
        progress(f'  Saving MP4 ({report["original_seconds"]:.0f}s of clips -> {report["edited_seconds"]:.1f}s edit)...')
        try:
            report['render'] = render_mp4(cuts, medias, batch / 'edited.mp4', canvas, options.device, options.quality, progress,
                                          gain=gain)
            report['mp4_created'] = True
        except Exception as error:
            report['status'] = 'MP4_FAILED_XML_READY'
            report['render_error'] = str(error)
            progress(f'  MP4 export failed ({error}). The XML timeline is still ready.')
    report['elapsed_seconds'] = round(time.monotonic() - started, 1)
    (batch / 'report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    write_report(batch, report)
    return batch, report
