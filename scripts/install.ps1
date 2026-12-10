# One-click setup / update for CutPilot on this PC. Safe to run again: it updates what is already there.
#   1. Python venv + engine dependencies
#   2. Build the Premiere panel and install it with Adobe's plugin installer (replaces older versions)
#   3. "Start CutPilot Engine" shortcut (no console window) that the panel's ▶ Start engine button opens
#   4. Start the engine automatically at log-in (skip with -NoStartup)
#   5. Start the engine now
param([switch]$NoStartup)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

Write-Host "== Engine" -ForegroundColor Cyan
Set-Location "$root\engine"
if (-not (Test-Path ".venv")) { python -m venv .venv }
& ".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
& ".venv\Scripts\pip.exe" install -r requirements.txt --quiet

Write-Host "== Panel" -ForegroundColor Cyan
Set-Location "$root\panel"
npm install --silent
node build.mjs --pack
$ccx = Get-ChildItem "$root\build\cutpilot-*.ccx" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$upia = "C:\Program Files\Common Files\Adobe\Adobe Desktop Common\RemoteComponents\UPI\UnifiedPluginInstallerAgent\UnifiedPluginInstallerAgent.exe"
& $upia /remove CutPilot | Out-Null  # Premiere loads the first registered copy
& $upia /install $ccx.FullName

Write-Host "== Engine shortcut" -ForegroundColor Cyan
$appDir = Join-Path $env:LOCALAPPDATA "CutPilot"
New-Item -ItemType Directory -Force $appDir | Out-Null
$sh = New-Object -ComObject WScript.Shell
function New-EngineShortcut([string]$path) {
  $s = $sh.CreateShortcut($path)
  $s.TargetPath = "$root\engine\.venv\Scripts\pythonw.exe"  # pythonw: runs without a console window
  $s.Arguments = "-m cutpilot_engine"
  $s.WorkingDirectory = "$root\engine"
  $s.Description = "CutPilot engine (local AI for the Premiere panel)"
  $s.Save()
}
New-EngineShortcut (Join-Path $appDir "Start CutPilot Engine.lnk")
if (-not $NoStartup) {
  New-EngineShortcut (Join-Path ([Environment]::GetFolderPath("Startup")) "CutPilot Engine.lnk")
  Write-Host "The engine will start automatically when you log in."
}

Write-Host "== Starting the engine" -ForegroundColor Cyan
$running = $false
try { $running = (Invoke-RestMethod "http://127.0.0.1:47800/health" -TimeoutSec 2).ok } catch { }
if (-not $running) { Start-Process (Join-Path $appDir "Start CutPilot Engine.lnk") }

Write-Host "Done (panel $($ccx.BaseName)). Restart Premiere Pro, then open Window > UXP Plugins > CutPilot." -ForegroundColor Green
