# Start the CutPilot engine (local only: http://127.0.0.1:47800). Leave this window open while editing.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here
if (-not (Test-Path ".venv\Scripts\python.exe")) { Write-Host "Run scripts\install.ps1 first." -ForegroundColor Red; exit 1 }
& ".venv\Scripts\python.exe" -m cutpilot_engine
