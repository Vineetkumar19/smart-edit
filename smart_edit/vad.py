"""Silero VAD speech regions: used to make sure no word ending (or start) is clipped by a cut."""
import math

from .media import SAMPLE_RATE, read_audio

THRESHOLD = 0.35
BLOCK_SECONDS = 60


def merge(ranges):
    merged = []
    for a, b in sorted(ranges):
        if b <= a:
            continue
        if merged and a <= merged[-1][1] + 1e-9:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


class SpeechDetector:
    def __init__(self, cpu_threads=4):
        import torch
        from silero_vad import load_silero_vad
        torch.set_num_threads(cpu_threads)
        self.model = load_silero_vad()   # tiny model; CPU is fast enough everywhere

    def regions(self, wav, duration):
        """Analyse in 60 s blocks with 2 s overlap so a word on a block edge is never split."""
        import torch
        from silero_vad import get_speech_timestamps
        found = []
        for start in range(0, math.ceil(duration), BLOCK_SECONDS):
            end = min(duration, start + BLOCK_SECONDS)
            left, right = max(0, start - 2), min(duration, end + 2)
            samples = read_audio(wav, left, right)
            if len(samples) < SAMPLE_RATE // 10:
                continue
            stamps = get_speech_timestamps(
                torch.from_numpy(samples.copy()), self.model, sampling_rate=SAMPLE_RATE,
                threshold=THRESHOLD, min_speech_duration_ms=50, min_silence_duration_ms=100,
                speech_pad_ms=0, return_seconds=False)
            for r in stamps:
                a, b = left + r['start'] / SAMPLE_RATE, left + r['end'] / SAMPLE_RATE
                if a < end and b > start:
                    found.append((max(start, a), min(end, b)))
        return merge(found)
