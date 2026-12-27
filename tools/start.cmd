@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>&1 || (echo Install uv 0.8 or newer first. & goto fail)
where npm >nul 2>&1 || (echo Install Node.js 22 and npm first. & goto fail)
uv sync --frozen || goto fail
if not exist "frontend\node_modules\.bin\vite.cmd" (
  call npm --prefix frontend ci --ignore-scripts --no-audit --no-fund || goto fail
)
start "ShopFlow API" cmd /k uv run --frozen python -m uvicorn voyager.server:app --app-dir backend --host 127.0.0.1 --port 8001
echo Open http://127.0.0.1:5180/#overview after both servers start.
call npm --prefix frontend run dev -- --strictPort
if errorlevel 1 goto fail
exit /b 0
:fail
pause
exit /b 1
