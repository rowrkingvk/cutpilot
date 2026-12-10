# Build a downloadable CutPilot release on the developer's PC:
#   build\CutPilot-<version>-windows.zip  (upload it to GitHub > Releases)
# The zip needs no Git or Node.js on the user's PC: "Install CutPilot.cmd" does the rest.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$ver = (Get-Content "$root\panel\static\manifest.json" -Raw | ConvertFrom-Json).version

Write-Host "== Building panel $ver" -ForegroundColor Cyan
Push-Location "$root\panel"
$env:CP_RELEASE = "1"
node build.mjs --pack
Remove-Item Env:CP_RELEASE
Pop-Location

$name = "CutPilot-$ver"
$out = Join-Path $root "build\release\$name"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
New-Item -ItemType Directory -Force $out, "$out\build", "$out\scripts", "$out\assets" | Out-Null

robocopy "$root\engine" "$out\engine" /E /NFL /NDL /NJH /NJS /NP /XD .venv __pycache__ tests .pytest_cache /XF requirements.lock.txt | Out-Null
robocopy "$root\assets\fonts" "$out\assets\fonts" /E /NFL /NDL /NJH /NJS /NP | Out-Null
Copy-Item "$root\build\cutpilot-$ver.ccx" "$out\build\"
Copy-Item "$root\scripts\setup_release.ps1", "$root\scripts\uninstall.ps1", "$root\scripts\install_mac.sh" "$out\scripts\"
Set-Content "$out\Install CutPilot.cmd" -Encoding ascii -Value @'
@echo off
rem Installs or updates CutPilot (engine + Premiere panel). Safe to run again.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup_release.ps1" %*
echo.
pause
'@
Set-Content "$out\Uninstall CutPilot.cmd" -Encoding ascii -Value @'
@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall.ps1" %*
echo.
pause
'@
Set-Content "$out\READ ME.txt" -Encoding utf8 -Value @"
CutPilot $ver for Adobe Premiere Pro 2027 (Windows)

1. Unzip this folder anywhere.
2. Double-click "Install CutPilot.cmd". It installs Python 3.12 and FFmpeg if they are missing
   (it asks first), sets up the engine and installs the Premiere panel.
3. Restart Premiere Pro and open Window > UXP Plugins > CutPilot.

Optional: Ollama (https://ollama.com) for Chapters, Viral clips and AI B-roll:
   ollama pull qwen2.5:7b-instruct
To update: download the new release and run "Install CutPilot.cmd" again.
To remove: "Uninstall CutPilot.cmd".
"@

$zip = Join-Path $root "build\$name-windows.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path "$out\*" -DestinationPath $zip
Write-Host "Release: $zip ($([math]::Round((Get-Item $zip).Length / 1MB, 1)) MB)" -ForegroundColor Green
