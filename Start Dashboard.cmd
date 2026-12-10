@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    set "py=.venv\Scripts\python.exe"
) else (
    set "py=python"
)
if "%~1"=="" (
    "%py%" -B dashboard.py --demo
) else (
    "%py%" -B dashboard.py --workspace "%~1"
)
if errorlevel 1 pause
