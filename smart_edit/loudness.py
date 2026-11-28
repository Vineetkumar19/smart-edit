"""Make the voice as loud as other Reels/Shorts (-14 LUFS), without distortion."""
import math

TARGET_LUFS = -14.0      # Instagram / YouTube / TikTok playback level
MAX_BOOST_DB = 12.0      # never boost a quiet recording more than this (keeps noise down)
PEAK_LIMIT = 0.89        # about -1 dBFS: leave headroom so nothing clips


def gain_for(samples, sample_rate, target=TARGET_LUFS, offset_db=0.0):
    """Linear gain that brings `samples` (mono float32, -1..1) to `target` LUFS.

    offset_db corrects for the export layout (+3 dB when a mono measurement becomes stereo).
    Returns (gain, measured_lufs). Gain is 1.0 when the audio is too short or silent.
    """
    import numpy as np
    import pyloudnorm
    if samples is None or len(samples) < sample_rate * 0.5:
        return 1.0, None
    try:
        measured = pyloudnorm.Meter(sample_rate).integrated_loudness(samples.astype(np.float64))
    except ValueError:
        return 1.0, None
    if not math.isfinite(measured):
        return 1.0, None
    measured += offset_db
    change_db = max(-MAX_BOOST_DB, min(MAX_BOOST_DB, target - measured))
    gain = 10 ** (change_db / 20)
    peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
    if peak > 0 and peak * gain > PEAK_LIMIT:
        gain = PEAK_LIMIT / peak        # quieter than target is better than clipping
    return gain, round(measured, 1)
