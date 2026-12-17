@echo off
cd /d "%~dp0"
".\backend\.venv\Scripts\python.exe" scripts\preflight_check.py --reset
