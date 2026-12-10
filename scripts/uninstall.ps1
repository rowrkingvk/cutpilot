# Remove CutPilot: the Premiere panel, the engine, its shortcuts and the installed app.
# Your settings, logs and downloaded models in %LOCALAPPDATA%\CutPilot are kept unless you add -All.
# Media CutPilot made ("CutPilot Media" folders next to your projects) is never touched.
param([switch]$All)
$appDir = Join-Path $env:LOCALAPPDATA "CutPilot"
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -like '*cutpilot_engine*' } | Sort-Object { $_.CommandLine -like '*--serve*' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
$upia = "C:\Program Files\Common Files\Adobe\Adobe Desktop Common\RemoteComponents\UPI\UnifiedPluginInstallerAgent\UnifiedPluginInstallerAgent.exe"
if (Test-Path $upia) { & $upia /remove CutPilot }
Remove-Item (Join-Path ([Environment]::GetFolderPath("Startup")) "CutPilot Engine.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $appDir "Start CutPilot Engine.lnk") -ErrorAction SilentlyContinue
Start-Sleep 1
if ($All) { Remove-Item $appDir -Recurse -Force -ErrorAction SilentlyContinue }
else { Remove-Item (Join-Path $appDir "app") -Recurse -Force -ErrorAction SilentlyContinue }
Write-Host "CutPilot removed. Restart Premiere Pro." -ForegroundColor Green
