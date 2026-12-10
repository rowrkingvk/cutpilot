#!/bin/bash
# CutPilot setup for macOS (untested on real Macs so far: please report problems).
# Run from the CutPilot folder (a git clone or an unzipped release):  bash scripts/install_mac.sh
#   - Python 3.12 and FFmpeg through Homebrew (asks first)
#   - engine environment in ~/Library/Application Support/CutPilot/app
#   - Premiere panel via Adobe's plugin installer
#   - LaunchAgent: the engine starts at log-in; "Start CutPilot Engine.command" for the panel's Start button
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
APPDIR="$HOME/Library/Application Support/CutPilot"
APP="$APPDIR/app"
ask() { read -r -p "$1 [Y/n] " a; [[ -z "$a" || "$a" =~ ^[Yy] ]]; }

echo "== CutPilot setup (macOS)"
if ! command -v brew >/dev/null; then
  echo "Homebrew is needed (https://brew.sh). Install it, then run this again."; exit 1
fi
PY="$(command -v python3.12 || true)"
if [[ -z "$PY" ]]; then
  ask "Install Python 3.12 with Homebrew?" || { echo "Python 3.12 is required."; exit 1; }
  brew install python@3.12; PY="$(brew --prefix)/bin/python3.12"
fi
if ! command -v ffmpeg >/dev/null; then
  ask "Install FFmpeg with Homebrew?" && brew install ffmpeg
fi

echo "== Copying CutPilot to $APP"
mkdir -p "$APP"
rsync -a --delete --exclude .venv --exclude __pycache__ "$SRC/engine/" "$APP/engine/"
rsync -a "$SRC/assets/" "$APP/assets/"
mkdir -p "$APP/build"

CCX="$(ls -t "$SRC"/build/cutpilot-*.ccx 2>/dev/null | head -1 || true)"
if [[ -z "$CCX" ]]; then
  echo "== Building the panel (needs Node.js)"
  (cd "$SRC/panel" && npm install --silent && node build.mjs --pack)
  CCX="$(ls -t "$SRC"/build/cutpilot-*.ccx | head -1)"
fi
cp "$CCX" "$APP/build/"

echo "== Engine packages"
[[ -x "$APP/engine/.venv/bin/python" ]] || "$PY" -m venv "$APP/engine/.venv"
"$APP/engine/.venv/bin/python" -m pip install --upgrade pip --quiet
"$APP/engine/.venv/bin/python" -m pip install -r "$APP/engine/requirements.txt" --quiet

echo "== Premiere panel"
UPIA="/Library/Application Support/Adobe/Adobe Desktop Common/RemoteComponents/UPI/UnifiedPluginInstallerAgent/UnifiedPluginInstallerAgent.app/Contents/MacOS/UnifiedPluginInstallerAgent"
if [[ -x "$UPIA" ]]; then
  "$UPIA" --remove CutPilot >/dev/null 2>&1 || true
  "$UPIA" --install "$APP/build/$(basename "$CCX")"
else
  echo "Adobe's plugin installer wasn't found: double-click $APP/build/$(basename "$CCX") to install the panel."
fi

echo "== Engine start-up"
START="$APPDIR/Start CutPilot Engine.command"
cat > "$START" <<EOF
#!/bin/bash
cd "$APP/engine" && nohup ./.venv/bin/python -m cutpilot_engine >/dev/null 2>&1 &
osascript -e 'tell application "Terminal" to close (every window whose name contains "Start CutPilot Engine")' >/dev/null 2>&1 &
exit 0
EOF
chmod +x "$START"
PLIST="$HOME/Library/LaunchAgents/com.cutpilot.engine.plist"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.cutpilot.engine</string>
  <key>ProgramArguments</key><array><string>$APP/engine/.venv/bin/python</string><string>-m</string><string>cutpilot_engine</string></array>
  <key>WorkingDirectory</key><string>$APP/engine</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
  <key>RunAtLoad</key><true/>
</dict></plist>
EOF
launchctl unload "$PLIST" >/dev/null 2>&1 || true
launchctl load "$PLIST"

command -v ollama >/dev/null || echo "Optional: Ollama (https://ollama.com) for the AI tools, then: ollama pull qwen2.5:7b-instruct"
echo "Done. Restart Premiere Pro, then open Window > UXP Plugins > CutPilot."
echo "On a Mac, transcription runs on the CPU (no NVIDIA GPU): expect it to be slower than on a Windows PC with a GPU."
