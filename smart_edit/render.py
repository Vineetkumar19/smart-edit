"""Render cuts taken from several clips, in any order, into one MP4 (same frames as the XML)."""
from fractions import Fraction
from pathlib import Path
import time


def pick_encoder(device, quality, width, height):
    """NVIDIA NVENC whenever this computer can open it (fast, good quality), otherwise x264 (works everywhere).

    `device` is kept for compatibility; the encoder is chosen by what actually opens.
    """
    import av
    try:
        test = av.CodecContext.create('h264_nvenc', 'w')
        test.width, test.height, test.pix_fmt = width, height, 'yuv420p'
        test.time_base = Fraction(1, 30)
        test.open()
        return 'h264_nvenc', {'preset': 'p5', 'cq': str(quality), 'b': '0'}
    except Exception:
        return 'libx264', {'preset': 'fast', 'crf': str(quality)}


def _fit(frame, media, width, height):
    import av
    import numpy as np
    scale = min(width / media.width, height / media.height)
    fit_w = max(2, min(width, int(media.width * scale) // 2 * 2))
    fit_h = max(2, min(height, int(media.height * scale) // 2 * 2))
    if (fit_w, fit_h) == (width, height):
        return frame.reformat(width=width, height=height, format='yuv420p')
    pixels = np.zeros((height, width, 3), dtype=np.uint8)
    x, y = (width - fit_w) // 2, (height - fit_h) // 2
    pixels[y:y + fit_h, x:x + fit_w] = frame.reformat(width=fit_w, height=fit_h, format='rgb24').to_ndarray()
    return av.VideoFrame.from_ndarray(pixels, format='rgb24').reformat(format='yuv420p')


def _video_frames(media, cut):
    """Yield exactly cut.duration frames of the source (repeats the last frame if the file is short)."""
    import av
    fps = float(media.rate)
    with av.open(media.path) as container:
        stream = container.streams.video[0]
        stream.thread_type = 'AUTO'
        start_time = cut.start_frame / fps + media.video_start
        container.seek(max(0, int((start_time - 1.0) / stream.time_base)), stream=stream, backward=True)
        expected, last = cut.start_frame, None
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            number = round((float(frame.pts * frame.time_base) - media.video_start) * fps)
            if number < expected:
                continue
            if number >= cut.end_frame:
                break
            while expected <= number:   # fill any dropped frame with this one
                yield frame
                expected += 1
            last = frame
        while expected < cut.end_frame and last is not None:
            yield last
            expected += 1


def _audio_samples(media, cut, sr, layout):
    """Return float32 samples (channels, n) for this cut, sample-accurate, with 5 ms edge fades."""
    import av
    import numpy as np
    fps = media.rate
    first = round(Fraction(cut.start_frame * sr) / fps)
    count = round(Fraction(cut.end_frame * sr) / fps) - first
    channels = 1 if layout == 'mono' else 2
    out = np.zeros((channels, count), dtype=np.float32)
    with av.open(media.path) as container:
        stream = container.streams.audio[0]
        start_time = first / sr + media.video_start
        container.seek(max(0, int((start_time - 1.0) / stream.time_base)), stream=stream, backward=True)
        resampler = av.AudioResampler(format='fltp', layout=layout, rate=sr)
        position = None

        def place(frames):
            nonlocal position
            for f in frames:
                data = f.to_ndarray()
                begin = (round((float(f.pts * f.time_base) - media.video_start) * sr)
                         if f.pts is not None else position)
                if begin is None:
                    continue
                position = begin + data.shape[1]
                lo, hi = max(begin, first), min(position, first + count)
                if hi > lo:
                    out[:, lo - first:hi - first] = data[:, lo - begin:hi - begin]
            return position is not None and position >= first + count

        for frame in container.decode(stream):
            if place(resampler.resample(frame)):
                break
        else:
            place(resampler.resample(None))
    fade = min(240, count // 2)
    if fade:
        ramp = np.linspace(0, 1, fade, dtype=np.float32)
        out[:, :fade] *= ramp
        out[:, -fade:] *= ramp[::-1]
    return out


def render_mp4(cuts, medias, destination, canvas, device='cpu', quality=18, progress=print, gain=1.0):
    """`gain` multiplies every audio sample (loudness), clipped to -1..1 so nothing distorts."""
    import av
    import numpy as np
    destination = Path(destination)
    partial = destination.with_name(destination.stem + '.partial.mp4')
    fps = medias[cuts[0].clip].rate
    width, height = canvas
    sr = 48000
    layout = 'stereo' if any(medias[c.clip].channels >= 2 for c in cuts) else 'mono'
    total = sum(c.duration for c in cuts)
    codec, options = pick_encoder(device, quality, width, height)
    frames_written = samples_written = 0
    last_update = time.monotonic()
    with av.open(str(partial), 'w', options={'movflags': '+faststart'}) as out:
        video = out.add_stream(codec, rate=fps)
        video.width, video.height, video.pix_fmt = width, height, 'yuv420p'
        video.options = options
        audio = out.add_stream('aac', rate=sr)
        audio.layout = layout
        audio.bit_rate = 192000
        for index, cut in enumerate(cuts, 1):
            media = medias[cut.clip]
            for frame in _video_frames(media, cut):
                converted = _fit(frame, media, width, height)
                converted.pts, converted.time_base = frames_written, 1 / fps
                for packet in video.encode(converted):
                    out.mux(packet)
                frames_written += 1
            # Audio length follows the cumulative frame count, so it never drifts from the picture.
            target = round(Fraction(frames_written * sr) / fps)
            samples = _audio_samples(media, cut, sr, layout)
            samples = samples[:, :target - samples_written]
            if samples.shape[1] < target - samples_written:
                samples = np.pad(samples, ((0, 0), (0, target - samples_written - samples.shape[1])))
            if gain != 1.0:
                samples = np.clip(samples * np.float32(gain), -1.0, 1.0)
            for start in range(0, samples.shape[1], 4096):
                chunk = np.ascontiguousarray(samples[:, start:start + 4096])
                f = av.AudioFrame.from_ndarray(chunk, format='fltp', layout=layout)
                f.sample_rate, f.time_base, f.pts = sr, Fraction(1, sr), samples_written
                samples_written += chunk.shape[1]
                for packet in audio.encode(f):
                    out.mux(packet)
            if time.monotonic() - last_update > 5:
                progress(f'  Saving MP4: {100 * frames_written / total:.0f}%')
                last_update = time.monotonic()
        for packet in video.encode():
            out.mux(packet)
        for packet in audio.encode():
            out.mux(packet)
    if frames_written != total:
        raise ValueError('Rendered frames do not match the edit plan')
    partial.replace(destination)
    return {'encoder': codec, 'video_frames': frames_written, 'audio_samples': samples_written, 'audio_gain': round(gain, 4)}
