@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Creating Python environment...
    python -m venv .venv
    if errorlevel 1 goto :error
    echo [2/2] Installing dependencies...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :error
)

start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:5000"
".venv\Scripts\python.exe" run.py
goto :eof

:error
echo.
echo Setup failed. Please make sure Python 3.10+ is installed.
pause
