# CutPilot installer for a downloaded release (no Git or Node.js needed).
# Run through "Install CutPilot.cmd". Safe to run again to repair or update.
#   - copies the app to %LOCALAPPDATA%\CutPilot\app
#   - installs Python 3.12 and FFmpeg with winget if they are missing (asks first)
#   - creates the engine's Python environment and installs its packages
#   - installs the Premiere panel (.ccx) with Adobe's plugin installer
#   - "Start CutPilot Engine" shortcut + start at log-in (skip with -NoStartup), then starts the engine
param([switch]$NoStartup, [switch]$Yes, [switch]$Test)  # -Test: leave the log-in shortcut alone (for trying a release)
$ErrorActionPreference = "Stop"
$src = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$appDir = Join-Path $env:LOCALAPPDATA "CutPilot"
$app = Join-Path $appDir "app"

function Ask([string]$q) {
  if ($Yes) { return $true }
  $a = Read-Host "$q [Y/n]"
  return ($a -eq "" -or $a -match "^[Yy]")
}
function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Find-Python {
  foreach ($c in @(@("py", "-3.12"), @("py", "-3.11"), @("python"))) {
    try {
      $v = & $c[0] $c[1..9] -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
      if ($LASTEXITCODE -eq 0 -and $v -match "^3\.(1[0-2])$") { return ,$c }
    } catch { }
  }
  return $null
}

Write-Host "== CutPilot setup" -ForegroundColor Cyan
if (-not (Test-Path "C:\Program Files\Adobe\Adobe Premiere Pro 2027")) {
  Write-Host "Premiere Pro 2027 was not found. CutPilot's panel needs it; continuing anyway." -ForegroundColor Yellow
}

# ---- prerequisites
$py = Find-Python
if (-not $py) {
  if (-not (Ask "Python 3.12 is needed. Install it now with winget?")) { throw "Python 3.12 is required." }
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  Refresh-Path
  $py = Find-Python
  if (-not $py) { throw "Python was installed but isn't on PATH yet. Close this window and run the installer again." }
}
Write-Host "Python: $($py -join ' ')"
$ff = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $ff) {
  if (Ask "FFmpeg is needed for audio and video. Install it now with winget?") {
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
    Refresh-Path
  } else { Write-Host "Skipping FFmpeg: most tools won't work until it is installed." -ForegroundColor Yellow }
}

# ---- app files
Write-Host "== Copying CutPilot to $app" -ForegroundColor Cyan
New-Item -ItemType Directory -Force $app | Out-Null
foreach ($d in @("engine", "assets", "build")) {
  robocopy (Join-Path $src $d) (Join-Path $app $d) /E /NFL /NDL /NJH /NJS /NP /XD .venv __pycache__ | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "Copying $d failed (robocopy $LASTEXITCODE)" }
}
Copy-Item (Join-Path $src "scripts\uninstall.ps1") (Join-Path $app "uninstall.ps1") -Force

# ---- engine environment
Write-Host "== Engine packages (first time: a few minutes)" -ForegroundColor Cyan
$venv = Join-Path $app "engine\.venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) { & $py[0] $py[1..9] -m venv $venv }
& "$venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
& "$venv\Scripts\python.exe" -m pip install -r (Join-Path $app "engine\requirements.txt") --quiet
if ($LASTEXITCODE -ne 0) { throw "Installing the engine's packages failed." }

# ---- Premiere panel
Write-Host "== Premiere panel" -ForegroundColor Cyan
$ccx = Get-ChildItem (Join-Path $app "build\cutpilot-*.ccx") | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$upia = "C:\Program Files\Common Files\Adobe\Adobe Desktop Common\RemoteComponents\UPI\UnifiedPluginInstallerAgent\UnifiedPluginInstallerAgent.exe"
if (Test-Path $upia) {
  & $upia /remove CutPilot | Out-Null
  & $upia /install $ccx.FullName
} else {
  Write-Host "Adobe's plugin installer wasn't found. Double-click $($ccx.FullName) to install the panel." -ForegroundColor Yellow
}

# ---- shortcuts and start
$sh = New-Object -ComObject WScript.Shell
function New-EngineShortcut([string]$path) {
  $s = $sh.CreateShortcut($path)
  $s.TargetPath = "$venv\Scripts\pythonw.exe"
  $s.Arguments = "-m cutpilot_engine"
  $s.WorkingDirectory = Join-Path $app "engine"
  $s.Description = "CutPilot engine (local AI for the Premiere panel)"
  $s.Save()
}
New-EngineShortcut (Join-Path $appDir "Start CutPilot Engine.lnk")
$startup = Join-Path ([Environment]::GetFolderPath("Startup")) "CutPilot Engine.lnk"
if ($Test) { } elseif ($NoStartup) { Remove-Item $startup -ErrorAction SilentlyContinue } else { New-EngineShortcut $startup }

# restart the engine so an update takes effect
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -like '*cutpilot_engine*' } | Sort-Object { $_.CommandLine -like '*--serve*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 1
Start-Process (Join-Path $appDir "Start CutPilot Engine.lnk")

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  Write-Host "Optional: for Chapters, Viral clips and AI B-roll install Ollama (https://ollama.com), then run: ollama pull qwen2.5:7b-instruct"
}
Write-Host "Done ($($ccx.BaseName)). Restart Premiere Pro, then open Window > UXP Plugins > CutPilot." -ForegroundColor Green
