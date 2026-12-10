# CutPilot

An original, AutoCut-style editing toolkit for **Adobe Premiere Pro 2027** on Windows. It has two parts:
- a panel docked in Premiere;
- a local engine (127.0.0.1:47800) that does the audio analysis and AI work on your PC (GPU Whisper and Ollama).

By default your video and audio never leave your PC. Things are sent online only when you use them:
- B-roll and music search words, to Openverse, Pexels, Pixabay or Wikimedia;
- your audio or transcript, to Google, if you switch on **Gemini** in Settings (optional, uses your own API key).

## Install

### Easiest: the release download (Windows)
1. Download `CutPilot-<version>-windows.zip` from the repository's **Releases** page and unzip it.
2. Double-click **Install CutPilot.cmd**. It installs Python 3.12 and FFmpeg with winget if they're missing (it asks first), then the engine and the Premiere panel. No Git or Node.js needed.
3. Restart Premiere Pro and open **Window → UXP Plugins → CutPilot**.

To update, run the new release's installer. To remove CutPilot, run **Uninstall CutPilot.cmd**.

Developers make the zip with `scripts\make_release.ps1` (it lands in `build\`).

### macOS (prepared, not yet tested on a real Mac)
```bash
bash scripts/install_mac.sh
```
It needs Homebrew; Python 3.12 and FFmpeg are installed through it. The engine starts at log-in through a LaunchAgent. Transcription runs on the CPU, so it's slower than on a PC with an NVIDIA GPU.

### From source (developers)

#### 1. Prerequisites (once per PC)

| What | Why | How |
|---|---|---|
| Premiere Pro 2027 | the host app | Creative Cloud |
| Git | download the code | https://git-scm.com |
| Python 3.12 | the engine | https://python.org (tick **Add Python to PATH**) |
| Node.js LTS | builds the panel | https://nodejs.org |
| FFmpeg | audio, video and caption rendering | `winget install Gyan.FFmpeg` |
| Ollama *(optional)* | AI tools: Chapters, Viral, B-Roll, AI zoom | https://ollama.com, then `ollama pull qwen2.5:7b-instruct` |

An NVIDIA GPU makes transcription much faster. Without one it runs on the CPU.

#### 2. Download

```powershell
git clone https://github.com/rowrkingvk/cutpilot.git D:\cutpilot
```

#### 3. Set up

Double-click **`Setup CutPilot.cmd`** in the folder. It is safe to run again. It:
1. creates the engine's Python environment and installs its packages;
2. builds the panel and installs it into Premiere, replacing any older CutPilot;
3. creates a **Start CutPilot Engine** shortcut, which runs the engine without a window, and starts the engine at log-in. Add `-NoStartup` to skip starting it at log-in;
4. starts the engine.

#### 4. Open it

Restart Premiere Pro, then open **Window → UXP Plugins → CutPilot**. The top bar shows a green **GPU** or **CPU** dot when the engine is connected. If it says **Engine offline**, click **▶ Start engine**.

The first transcription downloads the speech model (Whisper large-v3-turbo, about 1.5 GB).

#### Update

```powershell
cd D:\cutpilot
git pull
```
Then run **`Setup CutPilot.cmd`** again and restart Premiere. When a newer panel build is on the PC, the panel shows **⬆ Update**.

### Optional models

The engine works without these, and uses each one only when its file is present.

**Voice isolation** removes background music before transcription.
- Put `Kim_Vocal_2.onnx` (MDX-Net, from the UVR model collection) in `%LOCALAPPDATA%\CutPilot\models\`.

**Better Telugu transcription.**
1. Download the Hugging Face model `ARTPARK-IISc/whisper-large-v3-vaani-telugu` (Apache-2.0) to `tools\hf\whisper-large-v3-vaani-telugu`.
2. Create a converter environment in `tools\convert` with `torch` (CPU), `transformers` and `ctranslate2`.
3. Run `scripts\convert_telugu_model.ps1`. Its paths assume the repository is at `D:\atc`; edit them if it is somewhere else.
4. The result goes to `%LOCALAPPDATA%\CutPilot\models\whisper-large-v3-vaani-telugu-ct2`.

For Tenglish, the Gemini SRT route below is usually the most accurate and needs neither model.

## Tools

| Group | Tool | What it does |
|---|---|---|
| Text | **Animated Captions** | 60 word-by-word caption presets, rendered as a transparent overlay and placed above the video. Optional emoji stickers, pop sounds, a text editor before rendering, and **Edit selected captions** to fix or restyle captions already placed. |
| Text | **Translation** | Captions in another language (English, Hindi, Tenglish and more), timed to the original lines. Uses the local AI or Gemini. |
| Text | **Captions (SRT)** | Transcription to a readable SRT (line length, lines, case, punctuation, masking) in 20+ languages including **Tenglish**, with a "names & words" list for spellings. |
| Text | **Chapters** | The local AI splits the talk into chapters: markers plus YouTube timestamps copied to the clipboard. |
| Cut | **Silences** | Removes quiet gaps (automatic or manual threshold, padding) in a copy of the sequence, or adds markers. |
| Cut | **Repeat** | Finds restarted takes and filler words and keeps the last take. |
| Cut | **Profanity** | Mutes swear words, with an optional bleep track. |
| Camera | **Podcast** | One mic and camera per speaker; shows whoever is talking, with an optional wide shot. |
| Camera | **Angles** | With one camera, alternates wide and close framing on sentence boundaries. |
| Camera | **Zoom** | Punch-in zooms on emphasized moments, toward the face. |
| Camera | **Resize** | Copy at 9:16, 1:1, 4:5 or 16:9 that follows the speaker's face. |
| Create | **Viral Clips** | The AI finds self-contained 15–60 s moments and builds a sequence for each, optionally vertical, with animated captions and an on-screen hook title. |
| Create | **B-Roll** | The AI picks what to show and places matching clips above your video. Works without a key using free Openverse images; Pexels and Pixabay keys add stock video. |
| More | **Library** | 27 animated graphics (lower third, hook title, quote, big number, checklist, versus, price tag…), 35 sound effects, free music and sound search (Creative Commons, credits saved), Premiere's transitions, and your own folders. |

Tools that cut always work on a **copy** of your sequence; your original is never changed. New media goes in a **CutPilot Media** folder next to your project.

## Captions from Gemini (Tenglish)

1. In **Captions (SRT)** or **Animated Captions**, click **⬇ Export audio for Gemini**. This saves the sequence's audio as an MP3, so the timings match the timeline, and copies a ready-made prompt.
2. Upload the MP3 to Gemini, paste the prompt, and save its answer as a `.srt` file.
3. Click **📄 Use SRT file…**, then generate. Gemini's line breaks are kept. Use **Shift timing** if the captions run early or late.

## Optional: Gemini

In **Settings → AI services** you can switch speech-to-text and/or the AI tools to Google Gemini with your own API key (from aistudio.google.com). Gemini is much better at Tenglish and other mixed languages, and its AI answers are stronger than a small local model. Audio is sent in 5-minute pieces and results are cached, so the same audio isn't sent twice.

## Limits

- Premiere's scripting API can't create a caption track from an SRT. Captions (SRT) puts the file in a **CutPilot** bin; drag it onto the timeline once. Animated captions are placed for you.
- Animated captions are video overlays, not Premiere text layers. Change them with **Edit selected captions**. Premiere 2027's scripting API can insert caption templates (MOGRTs) but can't set their text reliably, so native text captions aren't possible yet; the Diagnostics page has tests to re-check after Premiere updates.
- DaVinci Resolve isn't supported. It would need a separate integration.

## Layout

```
panel/    UXP plugin (React + TypeScript, esbuild): src/ppro/* talks to Premiere, src/ui/* is the UI
engine/   Python FastAPI service: cutpilot_engine/tools/* is one module per tool
assets/   fonts (OFL), test media
scripts/  install.ps1 (used by Setup CutPilot.cmd), engine_smoke.py, convert_telugu_model.ps1
```

## Development

```powershell
cd engine; .venv\Scripts\python -m pytest -q             # engine tests
cd panel; npx tsc --noEmit -p .; node build.mjs --pack   # type-check and build build\cutpilot-x.y.z.ccx
```
Bump `version` in `panel/static/manifest.json` for each panel build, then reinstall it (Setup does this).
Logs, including a snapshot of the last sequence each tool saw, are in `%LOCALAPPDATA%\CutPilot\logs`.

## Licence

CutPilot is released under the [MIT licence](LICENSE). The bundled fonts in `assets/fonts` are under the SIL Open Font Licence (`assets/fonts/licenses/OFL.txt`).
