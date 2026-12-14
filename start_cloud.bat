@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment not found at .venv\Scripts\python.exe
    pause
    exit /b 1
)

echo Launching MyCloud FastAPI backend on port 8000...
start "MyCloud Backend" cmd /k .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000

timeout /t 2 /nobreak >nul

echo Launching Cloudflare Quick Tunnel...
where cloudflared >nul 2>&1
if errorlevel 1 (
    start "Cloudflare Quick Tunnel" cmd /k echo [!] cloudflared was not found in PATH. Install it with: winget install --id Cloudflare.cloudflared
) else (
    start "Cloudflare Quick Tunnel" cmd /k cloudflared tunnel --url http://localhost:8000
)

echo.
echo Both windows are open. Copy the https://*.trycloudflare.com URL from the Cloudflare Tunnel window.
