@echo off
rem One-click start for the Self-Healing Pipeline Agent console.
rem First run installs everything into .venv (a few minutes, needs internet); later runs start in seconds.
title SHPA - Self-Healing Pipeline Agent
cd /d "%~dp0..\.."

rem Windows limits paths to 260 characters and some dependencies nest deeply: insist on a short folder
powershell -NoProfile -Command "if ((Get-Location).Path.Length -gt 60) { exit 1 }" || (
  echo.
  echo  This folder's path is too long for the Python packages to install:
  echo    %~dp0
  echo  Move the SHPA folder somewhere short, for example  C:\SHPA  , and run this file again.
  echo.
  pause
  exit /b 1
)

set "PY="
where py >nul 2>nul && py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo  Python was not found. Install Python 3.12 from https://www.python.org/downloads/
  echo  and tick "Add python.exe to PATH" during setup, then run this file again.
  echo.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo  First run: setting up the Python environment. This takes a few minutes...
  %PY% -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
)

if not exist ".env" copy ".env.example" ".env" >nul

if not exist "frontend\dist\index.html" (
  where npm >nul 2>nul || (
    echo  The web console is not built and Node.js is not installed. Install Node.js 20+ and run again.
    pause
    exit /b 1
  )
  pushd frontend
  call npm install || goto :fail
  call npm run build || goto :fail
  popd
)

echo.
echo  Starting SHPA... the browser opens automatically at http://127.0.0.1:8000
echo  Keep this window open while you use the app. Close it (or press Ctrl+C) to stop.
echo  To add your Gemini API key, edit the .env file in this folder and restart.
echo.
if not defined SHPA_NO_BROWSER start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 90;$i++){try{Invoke-WebRequest 'http://127.0.0.1:8000/api/state' -UseBasicParsing -TimeoutSec 2 | Out-Null; Start-Process 'http://127.0.0.1:8000'; break}catch{Start-Sleep 1}}"
".venv\Scripts\python.exe" run.py --fresh --wipe-memory
goto :eof

:fail
echo.
echo  Setup failed. Check your internet connection and that Python 3.12 is installed, then run this file again.
pause
exit /b 1
