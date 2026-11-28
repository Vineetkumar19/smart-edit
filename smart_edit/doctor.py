"""`smart-edit --doctor`: a plain-language health check with the exact fix for anything that is wrong."""
from fractions import Fraction
from importlib import import_module
from pathlib import Path
import os
import shutil
import sys
import tempfile

PACKAGES = ['torch', 'torchaudio', 'silero_vad', 'faster_whisper', 'ctranslate2', 'rapidfuzz', 'uroman',
            'av', 'numpy', 'pyloudnorm', 'scipy']
WHISPER_REPOS = {'large-v3-turbo': 'mobiuslabsgmbh/faster-whisper-large-v3-turbo',
                 'large-v3': 'Systran/faster-whisper-large-v3'}


def _runner():
    return 'smart-edit.bat' if os.name == 'nt' else './smart-edit.sh'


def _installer():
    return 'install.bat' if os.name == 'nt' else './install.sh'


def run_doctor(output_folder):
    problems = 0

    def ok(text):
        print(f'  [OK]  {text}', flush=True)

    def fix(text, how):
        nonlocal problems
        problems += 1
        print(f'  [FIX] {text} -> {how}', flush=True)

    def note(text):
        print(f'  [i]   {text}', flush=True)

    print('Smart Edit health check\n', flush=True)

    # Python
    v = sys.version_info
    if v >= (3, 10):
        ok(f'Python {v.major}.{v.minor}.{v.micro}')
    else:
        fix(f'Python {v.major}.{v.minor} is too old', 'install Python 3.12: winget install -e --id Python.Python.3.12')

    # Packages
    loaded = {}
    for name in PACKAGES:
        try:
            module = import_module(name)
            loaded[name] = module
            ok(f'{name} {getattr(module, "__version__", "")}'.rstrip())
        except Exception as error:
            fix(f'{name} is missing or broken ({str(error)[:80]})', f'delete the .venv folder and run {_installer()}')

    # GPU
    torch = loaded.get('torch')
    if torch is not None:
        try:
            if torch.cuda.is_available():
                ok(f'NVIDIA GPU: {torch.cuda.get_device_name(0)} (speech-to-text will use it)')
            else:
                note('No NVIDIA GPU found - Smart Edit will use the CPU (works, just slower)')
        except Exception as error:
            note(f'GPU check failed ({str(error)[:80]}) - the CPU will be used')
    ct2 = loaded.get('ctranslate2')
    if ct2 is not None:
        try:
            count = ct2.get_cuda_device_count()
            if count:
                ok(f'Speech engine sees {count} NVIDIA GPU(s)')
            elif torch is not None and torch.cuda.is_available():
                note('Speech engine cannot see the GPU - speech-to-text will fall back to CPU automatically')
        except Exception:
            pass

    # Encoder
    av = loaded.get('av')
    if av is not None:
        try:
            test = av.CodecContext.create('h264_nvenc', 'w')
            test.width, test.height, test.pix_fmt = 256, 256, 'yuv420p'
            test.time_base = Fraction(1, 30)
            test.open()
            ok('NVIDIA video encoder (NVENC) available - fast MP4 export')
        except Exception:
            note('NVIDIA video encoder not available - MP4 export uses x264 on the CPU (same quality)')

    # Speech models
    try:
        from huggingface_hub import try_to_load_from_cache
        for name, repo in WHISPER_REPOS.items():
            found = try_to_load_from_cache(repo, 'model.bin')
            if isinstance(found, str) and Path(found).is_file():
                ok(f'Speech model {name} is downloaded')
            else:
                note(f'Speech model {name} not downloaded yet - it will download on first use')
    except Exception:
        note('Could not check the speech model cache - it will download on first use if needed')

    # Disk + folder
    output = Path(output_folder).expanduser().resolve()
    try:
        output.mkdir(parents=True, exist_ok=True)
        probe = output / '.doctor-write-test'
        probe.write_text('ok', encoding='utf-8')
        probe.unlink()
        ok(f'Output folder is writable: {output}')
    except Exception as error:
        fix(f'Cannot write to {output} ({str(error)[:80]})', 'choose another folder with  -o "D:\\SomeFolder"')
    try:
        free_gb = shutil.disk_usage(output if output.exists() else output.parent).free / 1e9
        if free_gb < 5:
            fix(f'Only {free_gb:.1f} GB free disk space', 'free up space (at least 5 GB recommended)')
        else:
            ok(f'{free_gb:.0f} GB free disk space')
    except Exception:
        pass

    # Tiny end-to-end encode test
    if av is not None:
        try:
            import numpy as np
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, 'test.mp4')
                with av.open(path, 'w') as out:
                    video = out.add_stream('libx264', rate=30)
                    video.width, video.height, video.pix_fmt = 64, 64, 'yuv420p'
                    audio = out.add_stream('aac', rate=48000)
                    audio.layout = 'mono'
                    for i in range(30):
                        frame = av.VideoFrame.from_ndarray(np.zeros((64, 64, 3), np.uint8), format='rgb24')
                        frame.pts = i
                        for packet in video.encode(frame):
                            out.mux(packet)
                    for i in range(0, 48000, 1024):
                        chunk = av.AudioFrame.from_ndarray(np.zeros((1, 1024), np.float32), format='fltp', layout='mono')
                        chunk.sample_rate, chunk.pts = 48000, i
                        for packet in audio.encode(chunk):
                            out.mux(packet)
                    for packet in video.encode():
                        out.mux(packet)
                    for packet in audio.encode():
                        out.mux(packet)
                with av.open(path) as check:
                    frames = sum(1 for _ in check.decode(video=0))
                if frames == 30:
                    ok('Video read/write test passed')
                else:
                    fix(f'Video test produced {frames} frames instead of 30', f'delete the .venv folder and run {_installer()}')
        except Exception as error:
            fix(f'Video read/write test failed ({str(error)[:80]})', f'delete the .venv folder and run {_installer()}')

    print()
    if problems:
        print(f'{problems} problem(s) found. Do the [FIX] steps above, then run  {_runner()} --doctor  again.', flush=True)
        return 1
    print(f'Everything looks good. Run:  {_runner()} "path\\to\\your clips folder"', flush=True)
    return 0
