@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Run run.bat once first so the local Python environment exists.
  pause
  exit /b 1
)

echo Building ChestTracker.exe ...
".venv\Scripts\python.exe" -m pip install pyinstaller
".venv\Scripts\python.exe" -m PyInstaller --noconfirm chesttracker.spec
if errorlevel 1 (
  echo.
  echo The build failed. Read the messages above.
  pause
  exit /b 1
)

echo.
echo Built. Start this file:
echo   %cd%\dist\ChestTracker\ChestTracker.exe
explorer "%cd%\dist\ChestTracker"
endlocal
