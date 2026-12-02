@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
  set "PY=py -3"
) else (
  set "PY=python"
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating a local Python environment...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo.
    echo Python was not found. Install Python 3.10 or newer from https://www.python.org/downloads/
    echo During setup, check "Add python.exe to PATH", then run this file again.
    pause
    exit /b 1
  )
)

echo Checking components...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 (
  echo.
  echo Setup failed. Read the messages above, then run this file again.
  pause
  exit /b 1
)

set "PYTHONPATH=%~dp0src"
".venv\Scripts\python.exe" -c "import PySide6, mss, pynput, cv2, chesttracker"
if errorlevel 1 (
  echo.
  echo Chest Tracker could not start. See the messages above.
  pause
  exit /b 1
)

start "Chest Tracker" "%~dp0.venv\Scripts\pythonw.exe" -m chesttracker
endlocal
