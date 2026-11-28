"""Command line: smart-edit [clips folder] [--script script.txt] [options]"""
import argparse
import os
from pathlib import Path
import sys
import warnings
import webbrowser

from . import __version__

warnings.filterwarnings('ignore', category=FutureWarning)   # torch.jit notice from the voice detector

HOME = Path(os.environ.get('SMART_EDIT_HOME') or '.').resolve()

BANNER = '''
  SMART EDIT  v{v}  -  script order, last take, no fillers
  free & open source  |  runs 100% on your own computer
'''


def resolve_device(choice):
    if choice in ('cpu', 'cuda'):
        return choice
    try:
        import torch
        return 'cuda' if torch.cuda.is_available() else 'cpu'
    except Exception:
        return 'cpu'


def ask_for_script(inputs):
    """Smart Edit arranges clips BY the script, so it always needs one. Ask the user to paste it."""
    first = Path(inputs[0]).expanduser().resolve()
    folder = first if first.is_dir() else first.parent
    if not sys.stdin.isatty():
        raise ValueError(f'Smart Edit needs your script. Save it as "script.txt" in {folder} '
                         'or pass --script path/to/script.txt')
    print('Smart Edit needs your SCRIPT to arrange the clips.\n'
          'Paste it below, then press Enter on an empty line twice to finish:\n', flush=True)
    lines, blanks = [], 0
    while blanks < 2:
        try:
            line = input()
        except EOFError:
            break
        blanks = blanks + 1 if not line.strip() else 0
        lines.append(line)
    text = '\n'.join(lines).strip()
    if not text:
        raise ValueError('No script was given, so nothing can be arranged.')
    path = folder / 'script.txt'
    path.write_text(text + '\n', encoding='utf-8')
    print(f'Saved your script to {path} (edit it anytime and run again).\n', flush=True)
    return path


def build_parser():
    p = argparse.ArgumentParser(
        prog='smart-edit',
        description='Turn many raw takes into one edit: arrange clips in script order, keep only the LAST take '
                    'of every retake, and remove filler words (umm, uh) and stutters. Exports an MP4 and an '
                    'editable Premiere Pro / DaVinci Resolve timeline. Everything runs locally.',
        epilog='Examples:\n'
               '  smart-edit                                  clips + script.txt in the input folder\n'
               '  smart-edit D:\\Shoot\\reel1 --script D:\\Shoot\\reel1\\script.txt --format vertical\n'
               '  smart-edit --language en                    English videos\n',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('inputs', nargs='*', type=Path, help='clip files or a folder (default: ./input). Clips are used in file-name order.')
    p.add_argument('--script', type=Path, help='your script .txt (default: script.txt inside the clips folder). '
                                               'If none is found you will be asked to paste it.')
    p.add_argument('-o', '--output', type=Path, default=HOME / 'output', help='results folder (default: ./output)')
    p.add_argument('-f', '--format', choices=('source', 'vertical', 'horizontal', 'square'), default='source',
                   help='output canvas: source, vertical (9:16 Reels), horizontal (16:9), square')
    p.add_argument('-l', '--language', default='hi',
                   help='spoken language code: hi = Hindi/Hinglish (default), en = English, auto = detect')
    p.add_argument('-m', '--model', choices=('auto', 'turbo', 'small', 'large'), default='auto',
                   help='speech model: auto = large on an NVIDIA GPU, turbo on CPU (default); '
                        'turbo = best balance, small = faster/lower quality, large = most accurate/slowest')
    p.add_argument('--keep-retakes', action='store_true', help='do not remove retakes')
    p.add_argument('--keep-fillers', action='store_true', help='do not remove filler words')
    p.add_argument('--keep-repeats', action='store_true', help='do not remove stutters like "chair chair chair"')
    p.add_argument('--extra-fillers', default='', help='more words to remove, comma separated, e.g. "matlab,basically"')
    p.add_argument('--order', choices=('script', 'recorded'), default='script', help='script = follow the script order (default); recorded = keep the chosen takes in recording order')
    p.add_argument('--device', choices=('auto', 'cpu', 'cuda'), default='auto', help='auto uses an NVIDIA GPU if found')
    p.add_argument('--quality', type=int, default=18, help='MP4 quality 0-51, lower is better (default 18)')
    p.add_argument('--no-loudness', action='store_true',
                   help='keep the original volume (default: voice is brought to -14 LUFS, the Reels/Shorts level)')
    p.add_argument('--xml-only', action='store_true', help='skip the MP4, only make the editable timeline')
    p.add_argument('--doctor', action='store_true', help='check that everything is installed and working, then exit')
    p.add_argument('--open', action='store_true', help='open the report page when finished')
    p.add_argument('--version', action='version', version=f'smart-edit {__version__}')
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    print(BANNER.format(v=__version__), flush=True)
    if args.doctor:
        from .doctor import run_doctor
        return run_doctor(args.output)
    try:
        if not 0 <= args.quality <= 51:
            raise ValueError('--quality must be 0 to 51')
        inputs = args.inputs or [HOME / 'input']
        if not args.inputs:
            (HOME / 'input').mkdir(exist_ok=True)
        from .pipeline import Options, run, find_script
        if args.script and not args.script.is_file():
            raise FileNotFoundError(f'Script not found: {args.script}')
        script = find_script(inputs, args.script) or ask_for_script(inputs)
        device = resolve_device(args.device)
        model = args.model if args.model != 'auto' else ('large' if device == 'cuda' else 'turbo')
        options = Options(
            script=script, model=model, language=args.language, device=device,
            retakes=not args.keep_retakes, fillers=not args.keep_fillers, repeats=not args.keep_repeats,
            extra_fillers=tuple(w for w in args.extra_fillers.split(',') if w.strip()),
            order=args.order, output_format=args.format, mp4=not args.xml_only, quality=args.quality,
            loudness=not args.no_loudness,
            cpu_threads=max(1, min(16, (os.cpu_count() or 4) - 1)))
        print(f'Language: {args.language} | Model: {model} | Running on: '
              f'{"NVIDIA GPU" if options.device == "cuda" else "CPU"}', flush=True)
        batch, report = run(inputs, args.output, options, lambda m: print(m, flush=True))
        page = batch / 'report.html'
        print(f'\nFinished: {report["original_seconds"]:.1f}s of clips -> {report["edited_seconds"]:.1f}s edit.'
              f'\nResults: {batch}\nOpen this page to watch it: {page}', flush=True)
        if args.open:
            webbrowser.open(page.as_uri())
        return 0 if report['status'] == 'READY' else 2
    except KeyboardInterrupt:
        print('\nStopped. Finished transcriptions are saved; run the same command again to continue.', file=sys.stderr)
        return 130
    except Exception as error:
        print(f'\nCould not complete: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
