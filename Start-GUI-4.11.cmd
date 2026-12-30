@echo off
setlocal
"%~dp0.venv\Scripts\python.exe" -I -X utf8 "%~dp0tools\gui_411.py"
if errorlevel 1 (
    echo Check the virtual environment and config.local.411.json.
    pause
    exit /b 1
)
