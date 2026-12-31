@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.10 or newer from python.org with the Windows launcher.
  pause
  exit /b 1
)
py -3 -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo FFmpeg is not on PATH. Run: winget install --id Gyan.FFmpeg -e
  echo Then close and reopen this window.
)
where ffprobe >nul 2>nul
if errorlevel 1 echo FFprobe must also be on PATH.
echo Auto mode also requires Tesseract OCR (English); see AUTO-README.md.
echo Setup complete. Double-click launch.bat to open Replay Coach.
pause
exit /b 0
:failed
echo Setup failed. Review the error above.
pause
exit /b 1
