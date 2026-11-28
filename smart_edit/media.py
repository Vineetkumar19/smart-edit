"""Reading videos, fixing phone footage, and extracting analysis audio. Uses PyAV (FFmpeg inside)."""
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import hashlib
import math
import struct
import wave

SAMPLE_RATE = 16000  # Silero VAD works at 16 kHz mono
EXTENSIONS = {'.mp4', '.mov', '.mkv', '.avi', '.m4v', '.webm', '.mts', '.m2ts'}
CONFORM_VERSION = 'v1'
STANDARD_RATES = ([Fraction(x) for x in (24, 25, 30, 48, 50, 60)]
                  + [Fraction(x * 1000, 1001) for x in (24, 30, 60)])


class NeedsConform(ValueError):
    """Phone footage that must become constant-frame-rate first."""


@dataclass
class Media:
    path: str
    duration: float
    fps: str
    width: int
    height: int
    channels: int
    sample_rate: int
    video_start: float = 0.0

    @property
    def rate(self):
        return Fraction(self.fps)


def fingerprint(path):
    """Fast content identity: size + start, middle and end of the file."""
    path = Path(path)
    size = path.stat().st_size
    h = hashlib.sha256(str(size).encode())
    chunk = 4 * 1024 * 1024
    with path.open('rb') as f:
        for offset in sorted({0, max(0, size // 2 - chunk // 2), max(0, size - chunk)}):
            f.seek(offset)
            h.update(f.read(chunk))
    return h.hexdigest()[:24]


def _rotation_from_matrix(matrix):
    if len(matrix) != 36:
        return 0
    values = struct.unpack('<9i', matrix)
    if values[0] == 0 and values[1] == 0:
        return 0
    degrees = (-math.degrees(math.atan2(values[1], values[0]))) % 360
    nearest = round(degrees / 90) * 90 % 360
    return nearest if abs(degrees - nearest) < 1 else 0


def video_rotation(path):
    """Phones often store 'rotate 90°' as metadata instead of rotating pixels."""
    import av
    with av.open(str(path)) as container:
        for frame in container.decode(container.streams.video[0]):
            container_ = frame.side_data
            for item in container_:
                # PyAV < 14 yields SideData objects; newer versions yield Type keys.
                side_data = item if hasattr(item, 'type') else container_[item]
                if str(getattr(side_data, 'type', item)).endswith('DISPLAYMATRIX'):
                    return _rotation_from_matrix(bytes(side_data))
            return 0
    return 0


def probe(path):
    """Inspect a video. Raises NeedsConform for variable frame rate or rotated phone clips."""
    import av
    path = Path(path).resolve()
    with av.open(str(path)) as container:
        if not container.streams.video:
            raise ValueError(f'{path.name}: no video stream')
        if not container.streams.audio:
            raise ValueError(f'{path.name}: no audio track, so there is no speech to detect')
        v, a = container.streams.video[0], container.streams.audio[0]
        if not v.average_rate or v.average_rate <= 0:
            raise NeedsConform(f'{path.name}: unknown frame rate')
        fps = min(STANDARD_RATES, key=lambda x: abs(float(x - v.average_rate)))
        if abs(float(fps - v.average_rate)) > 0.001:
            raise NeedsConform(f'{path.name}: unusual frame rate {float(v.average_rate):.3f}')
        if v.sample_aspect_ratio not in (None, Fraction(1)):
            raise NeedsConform(f'{path.name}: non-square pixels')
        if int(v.metadata.get('rotate', '0')) % 360 or video_rotation(path):
            raise NeedsConform(f'{path.name}: rotated phone recording')
        times = sorted(float(p.pts * v.time_base) for p in container.demux(v) if p.pts is not None)
        if len(times) < 2:
            raise ValueError(f'{path.name}: too few video frames')
        step = 1 / float(fps)
        tolerance = max(float(v.time_base) * 1.1, step * 0.005)
        if any(abs((b - x) - step) > tolerance for x, b in zip(times, times[1:])):
            raise NeedsConform(f'{path.name}: variable frame rate')
        return Media(str(path), len(times) / float(fps), str(fps), v.width, v.height,
                     a.codec_context.channels, a.codec_context.sample_rate, times[0])


def _encode(output, stream, frame, number):
    converted = frame.reformat(width=stream.width, height=stream.height, format='yuv420p')
    converted.pts = number
    converted.time_base = Fraction(1, 30)
    for packet in stream.encode(converted):
        output.mux(packet)


def conform_video(source, destination, progress=print):
    """Write a constant 30 fps, upright working copy. The original file is never touched."""
    import av
    import numpy as np
    source, destination = Path(source).resolve(), Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.stem + '.partial.mp4')
    partial.unlink(missing_ok=True)
    rotation = video_rotation(source)
    with av.open(str(source)) as inp, av.open(str(partial), 'w') as out:
        sv, sa = inp.streams.video[0], inp.streams.audio[0]
        width, height = (sv.height, sv.width) if rotation in (90, 270) else (sv.width, sv.height)
        width, height = width // 2 * 2, height // 2 * 2
        video = out.add_stream('libx264', rate=30)
        video.width, video.height, video.pix_fmt = width, height, 'yuv420p'
        video.options = {'crf': '18', 'preset': 'fast'}
        audio = out.add_stream('aac', rate=48000)
        audio.layout = 'stereo' if sa.codec_context.channels >= 2 else 'mono'

        # Each output frame shows the latest source frame: timing stays true, rate becomes fixed.
        previous, first, last, n = None, None, 0.0, 0
        for frame in inp.decode(sv):
            if frame.pts is None:
                continue
            t = float(frame.pts * frame.time_base)
            if rotation:
                frame = av.VideoFrame.from_ndarray(
                    np.rot90(frame.to_ndarray(format='rgb24'), rotation // 90).copy(), format='rgb24')
            if first is None:
                first, previous, last = t, frame, t
                continue
            while n / 30 < t - first:
                _encode(out, video, previous, n)
                n += 1
            previous, last = frame, t
        if previous is None:
            raise ValueError(f'{source.name}: no readable video frames')
        total = inp.duration / av.time_base if inp.duration else last - first + 1 / 30
        while n / 30 < max(last - first + 1 / 30, total):
            _encode(out, video, previous, n)
            n += 1
        for packet in video.encode():
            out.mux(packet)

        with av.open(str(source)) as audio_in:
            resampler = av.AudioResampler(format='fltp', layout=audio.layout.name, rate=48000)
            position = 0

            def write(frames):
                nonlocal position
                for converted in frames:
                    converted.pts, converted.time_base = position, Fraction(1, 48000)
                    position += converted.samples
                    for packet in audio.encode(converted):
                        out.mux(packet)
            for frame in audio_in.decode(audio_in.streams.audio[0]):
                write(resampler.resample(frame))
            write(resampler.resample(None))
            for packet in audio.encode():
                out.mux(packet)
    partial.replace(destination)
    return probe(destination)


def prepare_media(source, cache_folder, progress=print):
    """Return the source as-is, or a fixed 30 fps copy when it is phone VFR/rotated footage."""
    source = Path(source).resolve()
    try:
        return probe(source), None
    except NeedsConform as reason:
        note = str(reason)
    copy = Path(cache_folder) / f'{source.stem}-{fingerprint(source)[:16]}-{CONFORM_VERSION}-30fps.mp4'
    if copy.exists():
        try:
            return probe(copy), note
        except ValueError:
            copy.unlink()
    progress(f'  Phone footage detected ({note.split(": ", 1)[-1]}). Making a steady 30 fps copy first...')
    return conform_video(source, copy, progress), note


def extract_audio(media, destination):
    """Decode to 16 kHz mono WAV, aligned to the first video frame."""
    import av
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    limit = round(media.duration * SAMPLE_RATE)
    written = 0
    with av.open(media.path) as container, wave.open(str(destination), 'wb') as out:
        out.setparams((1, 2, SAMPLE_RATE, 0, 'NONE', 'not compressed'))
        resampler = av.AudioResampler(format='s16', layout='mono', rate=SAMPLE_RATE)

        def write(frame):
            nonlocal written
            data = frame.to_ndarray().reshape(-1).astype('<i2', copy=False)
            target = (round((float(frame.pts * frame.time_base) - media.video_start) * SAMPLE_RATE)
                      if frame.pts is not None else written)
            if target > written:
                pad = min(target - written, limit - written)
                out.writeframesraw(bytes(max(0, pad) * 2))
                written += max(0, pad)
            overlap = max(0, written - target)
            data = data[overlap:overlap + max(0, limit - written)]
            out.writeframesraw(data.tobytes())
            written += len(data)
        for frame in container.decode(container.streams.audio[0]):
            for converted in resampler.resample(frame):
                write(converted)
        for converted in resampler.resample(None):
            write(converted)
        while written < limit:
            size = min(limit - written, SAMPLE_RATE * 10)
            out.writeframesraw(bytes(size * 2))
            written += size


def read_audio(path, start=0, end=None):
    import numpy as np
    with wave.open(str(path), 'rb') as f:
        begin = min(f.getnframes(), max(0, round(start * SAMPLE_RATE)))
        stop = f.getnframes() if end is None else min(f.getnframes(), round(end * SAMPLE_RATE))
        f.setpos(begin)
        return np.frombuffer(f.readframes(max(0, stop - begin)), dtype='<i2').astype(np.float32) / 32768.0


def valid_analysis_wav(path, media):
    try:
        with wave.open(str(path), 'rb') as f:
            return (f.getframerate() == SAMPLE_RATE and f.getnchannels() == 1
                    and f.getnframes() == round(media.duration * SAMPLE_RATE))
    except (OSError, wave.Error, EOFError):
        return False
