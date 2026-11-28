"""One-time setup: private Python environment + the right PyTorch for this computer.

Called by install.bat (Windows) or install.sh (Mac/Linux). Safe to run again.
    python install.py          auto-detect NVIDIA GPU
    python install.py --cpu    force the smaller CPU-only install
    python install.py --skip-model   do not pre-download the speech model
"""
from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
VENV = ROOT / '.venv'
PY = VENV / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
TOOLS = ROOT / '.venv-tools'
TORCH_CPU = 'https://download.pytorch.org/whl/cpu'
# Tried in order. cu128/cu130 support RTX 50-series; cu126 is for older NVIDIA drivers.
TORCH_NVIDIA = ['https://download.pytorch.org/whl/cu128', 'https://download.pytorch.org/whl/cu130',
                'https://download.pytorch.org/whl/cu126']
SUPPORTED = ((3, 10), (3, 13))   # Python versions every library has ready-made packages for


def say(text):
    print(f'  {text}', flush=True)


def run(*args, required=True):
    result = subprocess.run([str(PY), '-m', *args])
    if result.returncode and not required:
        return False
    if result.returncode:
        raise SystemExit(f'\n  Install step failed: {" ".join(args[:3])}...\n'
                         '  Check your internet connection and run the installer again.')
    return True


def has_nvidia_gpu():
    tool = shutil.which('nvidia-smi')
    if not tool:
        return False
    try:
        return subprocess.run([tool, '-L'], capture_output=True, text=True, timeout=20).stdout.strip().startswith('GPU')
    except (OSError, subprocess.SubprocessError):
        return False


def supported(version):
    return SUPPORTED[0] <= tuple(version[:2]) <= SUPPORTED[1]


def env_version():
    try:
        out = subprocess.run([str(PY), '-c', 'import sys; print(sys.version_info[0], sys.version_info[1])'],
                             capture_output=True, text=True, timeout=60).stdout.split()
        return int(out[0]), int(out[1])
    except Exception:
        return None


def find_uv():
    for name in ('uv.exe', 'uv'):
        for path in TOOLS.rglob(name):
            if path.is_file():
                return path
    return None


def make_environment():
    """Create .venv with a Python that every library supports. Rebuild a broken or unsupported one."""
    if VENV.exists():
        version = env_version()
        if version and supported(version):
            return
        say('Rebuilding the private environment (previous one was incomplete or used an unsupported Python) ...')
        shutil.rmtree(VENV, ignore_errors=True)

    if supported(sys.version_info):
        say(f'Creating a private Python {sys.version_info[0]}.{sys.version_info[1]} environment in .venv ...')
        try:
            venv.create(VENV, with_pip=True)
            return
        except Exception as error:
            say(f'Standard setup failed ({error}); using the automatic Python instead ...')
            shutil.rmtree(VENV, ignore_errors=True)
    else:
        say(f'Your Python is {platform.python_version()}; the AI libraries need 3.10-3.13.')
        say('Downloading a private Python 3.12 just for Smart Edit (your own Python is not changed) ...')

    uv = find_uv()
    if uv is None:
        result = subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check',
                                 '--target', str(TOOLS), 'uv'])
        uv = find_uv() if result.returncode == 0 else None
    if uv is None:
        raise SystemExit('  Could not prepare Python 3.12 automatically.\n'
                         '  Install Python 3.12 (Windows: winget install -e --id Python.Python.3.12), then run again.')
    result = subprocess.run([str(uv), 'venv', '--python', '3.12', '--seed', '--quiet', str(VENV)])
    if result.returncode or not PY.exists():
        raise SystemExit('  Could not create the Python 3.12 environment. Check your internet connection and run again.')


def main():
    print('\n  SMART EDIT - one-time setup (about 5-10 minutes)\n', flush=True)
    make_environment()
    run('pip', 'install', '--quiet', '--upgrade', 'pip')

    system = platform.system()
    if system == 'Darwin':
        say('Mac detected: installing PyTorch ...')
        run('pip', 'install', '--quiet', 'torch', 'torchaudio')
    elif '--cpu' not in sys.argv and has_nvidia_gpu():
        say('NVIDIA GPU detected: installing PyTorch with CUDA (bigger download, faster cleaning) ...')
        for index in TORCH_NVIDIA:
            if run('pip', 'install', '--quiet', 'torch', 'torchaudio', '--index-url', index, required=False):
                break
            say('Trying another NVIDIA package ...')
        else:
            say('GPU version could not be installed; installing the CPU version instead ...')
            run('pip', 'install', '--quiet', 'torch', 'torchaudio', '--index-url', TORCH_CPU)
    else:
        say('Installing the CPU version of PyTorch (works on every computer) ...')
        run('pip', 'install', '--quiet', 'torch', 'torchaudio', '--index-url', TORCH_CPU)

    say('Installing Smart Edit requirements ...')
    run('pip', 'install', '--quiet', '-r', str(ROOT / 'requirements.txt'))

    say('Checking the installation ...')
    check = subprocess.run([str(PY), '-c',
                            'import torch, torchaudio, av, faster_whisper, rapidfuzz, uroman, silero_vad, pyloudnorm, scipy;'
                            'silero_vad.load_silero_vad();'
                            'print("cuda" if torch.cuda.is_available() else "cpu")'],
                           capture_output=True, text=True)
    if check.returncode:
        raise SystemExit('  The check failed:\n' + check.stderr[-1500:])
    device = check.stdout.strip().splitlines()[-1]

    if '--skip-model' not in sys.argv:
        # GPU computers use the most accurate model (large-v3); every computer gets turbo as well.
        models = ['large-v3-turbo'] + (['large-v3'] if device == 'cuda' else [])
        for name in models:
            say(f'Downloading the speech model {name} (about 1.6-3 GB, one time only) ...')
            model = subprocess.run([str(PY), '-c', 'from faster_whisper import WhisperModel;'
                                    f'WhisperModel("{name}", device="cpu", compute_type="int8")'])
            if model.returncode:
                say('Model download did not finish. It will be retried automatically on the first run.')
    (VENV / '.smart-edit-ready').write_text(device, encoding='utf-8')
    runner = 'smart-edit.bat' if os.name == 'nt' else './smart-edit.sh'
    print(f'''
  Done! Smart Edit will run on: {"NVIDIA GPU" if device == "cuda" else "CPU"}

  Next:  put videos in the "input" folder and run   {runner}
     or: {runner} "path/to/your video.mp4"
''', flush=True)


if __name__ == '__main__':
    main()
