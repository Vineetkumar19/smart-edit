# Instructions for AI assistants (Claude Code, Codex, etc.)

This repository is **Smart Edit**: a local tool that turns many raw takes into one edit.
It (1) arranges clips in the order of the user's script, (2) keeps only the LAST take when a line was recorded
more than once, and (3) removes filler words (umm, uh) and stutters ("chair chair chair").
It does NOT remove ordinary silences inside a line; that is the separate tool "Smart Clean".
The user is usually a content creator, not a programmer. Do the work for them and explain results simply.

## Setup (only once)
- If `.venv/.smart-edit-ready` does not exist, run `install.bat` (Windows) or `./install.sh` (Mac/Linux).
  Add `--cpu` if the GPU install fails. The installer also downloads the speech model (~1.6 GB; on an NVIDIA
  GPU also the most accurate large-v3 model, which is used automatically there).
- If Python is missing, give the user the README command (Windows: `winget install -e --id Python.Python.3.12`,
  Mac: `brew install python@3.12`) and wait.
- Never install packages globally or edit the code to work around a missing dependency; re-run the installer.
- **If anything fails, run `smart-edit.bat --doctor` (or `./smart-edit.sh --doctor`) first.** It prints a checklist
  with the exact fix for each problem.

## Running
Always use the run script:
- Windows: `smart-edit.bat <clips-folder> [options]`
- Mac / Linux: `./smart-edit.sh <clips-folder> [options]`
- Quote paths with spaces. Clips are used in **file-name order** (phone names like VID2026... are already in time order).
- **A script is required.** Smart Edit arranges clips by the user's script. Before running, check for
  `script.txt` in the clips folder. If there is none, ASK the user to paste their script, save it as
  `script.txt` (UTF-8) in the clips folder, then run. Never invent or guess a script.

Map the user's words to options:
| User says | Option |
|---|---|
| "for Reels / Shorts / vertical" | `--format vertical` |
| "for YouTube / horizontal" | `--format horizontal` |
| "English video" | `--language en` |
| "Hindi / Hinglish" (default) | `--language hi` |
| "keep all takes" | `--keep-retakes` |
| "keep the umms" | `--keep-fillers` |
| "also remove matlab / basically" | `--extra-fillers "matlab,basically"` |
| "faster, quality doesn't matter" | `--model small` |
| "keep my original volume" | `--no-loudness` |
| "I will finish it in Premiere / Resolve" | `--xml-only` |

## After a run
- Results: `output/<date-time>/` with `edited.mp4`, `timeline.xml` (Premiere/Resolve: File > Import),
  `report.html`, `report.json`.
- Read `report.json` and tell the user: clips -> final length, number of retakes and fillers removed,
  and especially `missing_script_lines` (script lines that were not found in any clip) and `off_script`.
- If lines look wrong, the usual fixes are: the script differs from what was said (edit `script.txt`),
  wrong language (`--language`), or a clip in the wrong order (rename files). Re-running is fast because
  transcriptions are cached in `output/.cache`.

## Rules
- Never modify, move or delete the user's original clips.
- Do not upload the user's videos anywhere; everything runs on this computer.
- CPU transcription takes roughly as long as the footage. Let it finish; a stopped run resumes.
