@echo off
rem Double-click to install or update CutPilot (engine, Premiere panel, auto-start).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1" %*
echo.
pause
