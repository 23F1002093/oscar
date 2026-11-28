@echo off
REM ============================================================
REM  Oscar - start everything with one double-click.
REM  Opens two windows (tunnel + app) and the dashboard.
REM  To stop: close both windows (or press Ctrl+C in each).
REM ============================================================
cd /d "%~dp0"
title Oscar - starter

if not exist ".venv\Scripts\python.exe" (
  echo [!] Python environment not found in %CD%\.venv
  echo     Run the setup steps in README.md first.
  pause & exit /b 1
)
if not exist ".env" (
  echo [!] .env not found. Copy .env.example to .env and fill in your keys.
  pause & exit /b 1
)

REM Read the public ngrok address from .env
set "PUBLIC_URL="
for /f "tokens=1,* delims==" %%a in ('findstr /b "PUBLIC_BASE_URL=" .env') do set "PUBLIC_URL=%%b"
if "%PUBLIC_URL%"=="" (
  echo [!] PUBLIC_BASE_URL is empty in .env - the bot can't send you the transcript without it.
  pause & exit /b 1
)

REM Don't start twice
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if %errorlevel%==0 (
  echo [i] Something is already running on port 8000 - Oscar may already be open.
  echo     Opening the dashboard instead.
  start "" http://localhost:8000
  timeout /t 5 >nul
  exit /b 0
)

where ngrok >nul 2>nul
if errorlevel 1 (
  echo [!] ngrok not found. Install it with:  winget install ngrok.ngrok
  pause & exit /b 1
)

echo Starting the tunnel (%PUBLIC_URL%) ...
start "Oscar - TUNNEL (keep open during meetings)" cmd /k ngrok http 8000 --url=%PUBLIC_URL%

echo Starting the app ...
start "Oscar - APP (keep open during meetings)" cmd /k "set PYTHONIOENCODING=utf-8&& .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

REM Wait for the app to answer, then open the dashboard
echo Waiting for the app to be ready ...
for /l %%i in (1,1,30) do (
  powershell -NoProfile -Command "try { Invoke-WebRequest http://127.0.0.1:8000/ -UseBasicParsing -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>nul && goto ready
  timeout /t 1 >nul
)
echo [!] The app didn't start within 30 seconds. Look at the APP window for an error.
pause & exit /b 1

:ready
start "" http://localhost:8000
echo.
echo  Oscar is running.
echo   - Dashboard: http://localhost:8000
echo   - Keep the TUNNEL and APP windows open (and the computer awake) until your meetings are over.
echo   - To stop: close both windows.
echo.
timeout /t 8
