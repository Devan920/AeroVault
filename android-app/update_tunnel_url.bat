@echo off
setlocal
cd /d "%~dp0"
set "PATH=%LOCALAPPDATA%\Programs\nodejs;%PATH%"

echo === MyCloud Android Tunnel URL Updater ===
echo.
set /p TUNNEL_URL="Enter your Cloudflare Tunnel URL (e.g. https://example.trycloudflare.com): "

if "%TUNNEL_URL%"=="" (
    echo [ERROR] No URL entered. Aborting.
    pause
    exit /b 1
)

node -e "const fs=require('fs'); let u=process.argv[1].trim().replace(/^['\"]|['\"]$/g,'').replace(/\/+$/,''); if(!/^https?:\/\//i.test(u)) u='https://'+u; if(u.startsWith('http://')) u='https://'+u.slice(7); const cfg=JSON.parse(fs.readFileSync('capacitor.config.json','utf8')); cfg.server=cfg.server||{}; cfg.server.url=u; cfg.server.cleartext=false; fs.writeFileSync('capacitor.config.json', JSON.stringify(cfg,null,2)+'\n'); console.log('Updated server.url to:', u);" "%TUNNEL_URL%"
if errorlevel 1 (
    echo [ERROR] Failed to update capacitor.config.json
    pause
    exit /b 1
)

echo.
echo Syncing Capacitor Android project...
call npx.cmd cap sync android
if errorlevel 1 (
    echo [ERROR] npx cap sync android failed.
    pause
    exit /b 1
)

echo.
echo Done! You can now build or run the app in Android Studio.
pause
