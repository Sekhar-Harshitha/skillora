@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_phase4.ps1"
if errorlevel 1 (
    echo.
    pause
)
