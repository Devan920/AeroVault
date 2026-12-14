@echo off
cd /d "%~dp0"
set "PATH=%ProgramFiles%\Tailscale;%PATH%"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment not found at .venv\Scripts\python.exe
    pause
    exit /b 1
)

echo Launching MyCloud FastAPI server on port 8000...
start "MyCloud Backend" cmd /k .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000

timeout /t 2 /nobreak >nul

echo Starting Tailscale Serve in background (port 8000)...
tailscale serve --bg 8000
if errorlevel 1 (
    echo [!] tailscale serve --bg 8000 failed. Ensure Tailscale is installed and running.
) else (
    echo.
    echo MyCloud is live at: https://desktop-k9ggiuq.tailad05a7.ts.net
    tailscale serve status
)
pause
