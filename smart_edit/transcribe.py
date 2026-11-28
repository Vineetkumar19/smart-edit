"""Local speech-to-text with word timings (faster-whisper). Nothing is uploaded."""
from dataclasses import dataclass

MODELS = {'turbo': 'large-v3-turbo', 'small': 'small', 'large': 'large-v3'}
# A short prompt nudges Whisper to write hesitations ("umm") instead of silently dropping them.
PROMPTS = {'hi': 'Umm, uh, toh... haan bhai.', 'en': 'Umm, uh, so... yeah.'}


@dataclass
class Word:
    text: str
    start: float
    end: float
    probability: float = 1.0


def _expose_cuda_libraries():
    """faster-whisper (CTranslate2) needs cuBLAS + cuDNN. The CUDA build of PyTorch already ships them:
    importing torch loads them on Linux; on Windows we also put torch's DLL folder on the search path."""
    import os
    import torch
    if os.name == 'nt':
        lib = os.path.join(os.path.dirname(torch.__file__), 'lib')
        if os.path.isdir(lib):
            os.add_dll_directory(lib)
            os.environ['PATH'] = lib + os.pathsep + os.environ.get('PATH', '')


class Transcriber:
    def __init__(self, model='turbo', device='cpu', language='hi', cpu_threads=4, progress=print):
        from faster_whisper import WhisperModel
        self.name = MODELS.get(model, model)
        self.cpu_threads = cpu_threads
        self.progress = progress
        self.language = None if language == 'auto' else language
        self.model = None
        if device == 'cuda':
            try:
                _expose_cuda_libraries()
                self.model = WhisperModel(self.name, device='cuda', compute_type='float16')
                self.device = 'cuda'
            except Exception as error:
                progress(f'  GPU speech model unavailable ({str(error)[:120]}); using CPU instead.')
        if self.model is None:
            self._use_cpu()

    def _use_cpu(self):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(self.name, device='cpu', compute_type='int8', cpu_threads=self.cpu_threads)
        self.device = 'cpu'

    def __call__(self, samples):
        try:
            return self._transcribe(samples)
        except Exception as error:   # e.g. a missing cuDNN DLL only shows up when decoding starts
            if self.device != 'cuda':
                raise
            self.progress(f'  GPU transcription failed ({str(error)[:120]}); continuing on CPU.')
            self._use_cpu()
            return self._transcribe(samples)

    def _transcribe(self, samples):
        segments, _ = self.model.transcribe(
            samples, language=self.language, task='transcribe', word_timestamps=True,
            vad_filter=True, beam_size=5, condition_on_previous_text=False,
            initial_prompt=PROMPTS.get(self.language or '', None))
        words = []
        for segment in segments:
            for w in segment.words or []:
                text = w.word.strip()
                if text and w.end > w.start:
                    words.append(Word(text, float(w.start), float(w.end), float(w.probability)))
        return words
