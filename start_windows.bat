@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    py -m venv .venv
    if errorlevel 1 goto :error
)

rem Do not skip dependencies merely because the virtual environment already exists.
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, sqlalchemy, jinja2, multipart" >nul 2>&1
if errorlevel 1 (
    echo Installing required libraries...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :error
)

if not exist "cinema.sqlite3" (
    echo Creating initial database...
    ".venv\Scripts\python.exe" seed_demo.py
    if errorlevel 1 goto :error
)

rem Stop if another process already uses this address (possibly an older version).
".venv\Scripts\python.exe" -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',8000)); s.close()" >nul 2>&1
if errorlevel 1 (
    echo.
    echo PORT 8000 IS ALREADY IN USE.
    echo Close the previous CinemaAnalytics server window and try again.
    pause
    exit /b 1
)

echo Starting CinemaAnalytics...
start "CinemaAnalytics Server" cmd /k ".venv\Scripts\python.exe run.py"
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:8000"
exit /b 0

:error
echo.
echo Failed to start CinemaAnalytics. Check the error above.
pause
exit /b 1
