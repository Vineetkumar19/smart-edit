# 🎬 Smart Edit

**Give it your clips and your script. It makes the edit for you:**

- 📜 puts the clips in the **same order as your script**
- 🔁 if you said a line many times, it keeps only the **last take**
- 🤐 removes **"umm", "uh"** and stutters

Free. Runs on your own laptop. Works with Hindi, Hinglish and English.

Made by **Vineet** · Instagram [@thisis.vineet](https://instagram.com/thisis.vineet)

---

## 📝 Before you start: put your clips and script in one folder

```
My Reel\
   VID_001.mp4
   VID_002.mp4
   VID_003.mp4
   script.txt      ← your script, just paste the text in it
```

- Clips are used in **file-name order** (phone recordings are already in the right order).
- No `script.txt`? Smart Edit will **ask you to paste your script** first.

---

## 🚀 Way 1: Run it on your laptop (free)

**1. Install Python** (only once; skip if you already have it)

Windows, paste in Command Prompt:
```
winget install -e --id Python.Python.3.12
```
Mac: download it from [python.org](https://www.python.org/downloads/)

**2. Download this project**

Click the green **Code** button above → **Download ZIP** → unzip it.

**3. Open the folder and run one command**

Open the unzipped `smart-edit` folder, click the address bar, type `cmd`, press **Enter**. Then paste:

Windows:
```
smart-edit.bat "C:\path\to\My Reel"
```
Mac / Linux:
```
./smart-edit.sh "/path/to/My Reel"
```

✅ The first run sets everything up by itself (about 10 minutes, only once; it downloads the speech AI).
✅ Your edited video appears in the **`output`** folder.

> 💡 **Graphics card?** If your laptop has an NVIDIA graphics card, Smart Edit uses it automatically (much faster).
> No graphics card? It runs on your normal processor (CPU), just slower. You don't need to change anything.

---

## 🤖 Way 2: Let Claude or ChatGPT do it for you

Use this if you pay for **Claude (Pro/Max)** or **ChatGPT (Plus/Pro)**. Your AI will install and run everything for you.

**1. Install the AI helper** (only once)

Claude: paste in PowerShell (Windows)
```
irm https://claude.ai/install.ps1 | iex
```
ChatGPT: paste in PowerShell (Windows)
```
irm https://chatgpt.com/codex/install.ps1 | iex
```
Mac: `curl -fsSL https://claude.ai/install.sh | bash` (Claude) or `curl -fsSL https://chatgpt.com/codex/install.sh | sh` (ChatGPT)

**2. Download this project** (same as Way 1, step 2), open a terminal in the `smart-edit` folder and type:
```
claude
```
(or `codex` for ChatGPT) and sign in with your account.

**3. Just ask:**
```
Edit my clips in "C:\Videos\My Reel" using my script, for Instagram Reels.
```

If you don't have a `script.txt`, it will ask you to paste your script. Then it does the rest.

> Note: the normal chat websites (claude.ai / chatgpt.com) can't do this. Use the helper from step 1.

---

## ⚙️ Optional settings

Add these after your command:

| Add this | What it does |
|---|---|
| `--format vertical` | Makes a 9:16 video for Reels / Shorts |
| `--language en` | For English videos (default is Hindi/Hinglish) |
| `--script "C:\path\script.txt"` | Use a script from another place |
| `--keep-fillers` | Don't remove "umm / uh" |
| `--no-loudness` | Keep the original volume (by default the voice is set to the Reels/Shorts level) |

Example:
```
smart-edit.bat "C:\Videos\My Reel" --format vertical
```

## 📁 What you get

- `edited.mp4`: your finished edit
- `timeline.xml`: open it in Premiere Pro or DaVinci Resolve if you want to adjust anything
- `report.html`: open it in your browser to see which takes were kept and removed, and any script line it couldn't find

Your original clips are never changed.

## ❓ Problems?

| Problem | Fix |
|---|---|
| "Python was not found" | Install Python (step 1), then **close and reopen** the window |
| A script line is missing | You didn't record it, or said it very differently. Check `report.html` |
| Clips in the wrong order | Rename the files so they sort in the right order |
| English video looks wrong | Add `--language en` |
| Something not working? | Run `smart-edit.bat --doctor` (Mac: `./smart-edit.sh --doctor`). It tells you exactly what to fix |

**Tip:** for extra-tight pauses, run **Smart Clean** on the finished video.

---
Free and open source (MIT License). Built with faster-whisper, RapidFuzz, PyTorch and FFmpeg.
