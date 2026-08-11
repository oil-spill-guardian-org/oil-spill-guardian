@echo off
chcp 65001 >nul
echo ==========================================
echo   Oil Spill Guardian - Offline Demo
echo ==========================================
echo.

:: Check Docker is running
docker info >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Docker is not running. Please start Docker Desktop and try again.
    pause
    exit /b 1
)

:: Check Wi-Fi status (Windows)
netsh interface show interface | findstr /C:"Connected" | findstr /C:"Wi-Fi" >nul 2>&1
if not errorlevel 1 (
    echo [WARNING] Wi-Fi appears to be connected.
    echo         For the true offline demo, please turn OFF Wi-Fi now.
    echo.
    pause
)

echo [1/4] Building backend Docker image...
docker compose build
if errorlevel 1 (
    echo [ERROR] Docker build failed.
    pause
    exit /b 1
)

echo.
echo [2/4] Starting Postgres + Backend (this takes ~30s on first run)...
docker compose up -d
if errorlevel 1 (
    echo [ERROR] docker compose up failed.
    pause
    exit /b 1
)

echo.
echo [3/4] Waiting for backend to be healthy...
:wait_loop
timeout /t 2 >nul
curl -s http://localhost:8000/ >nul 2>&1
if errorlevel 1 goto wait_loop

echo [4/4] Backend is ready!
echo.
echo ==========================================
echo   Backend API:  http://localhost:8000
echo   API docs:     http://localhost:8000/docs
echo ==========================================
echo.
echo Next steps:
echo   1. Open http://localhost:5173 in your browser (frontend dev server)
echo      or serve the built frontend:  cd frontend ^&^& npm run preview
echo   2. In another terminal, run a curated scenario replay:
echo      python scripts/replay_ais.py --scenario B --speed 24
echo      (B = gone_dark; or A = sudden_stop, C = heading_change)
echo   3. Watch the anomaly fire, SAR fuse, and an alert toast appear.
echo.
echo Press Ctrl+C to stop the backend when done.
echo.

:: Keep this terminal alive so the user can see logs
docker compose logs -f backend
