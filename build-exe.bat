@echo off
REM ============================================================================
REM  Builds a standalone Steady.exe  -  no Python needed on the machines you
REM  give it to. Result: dist\Steady\Steady.exe  (+ Steady-Windows.zip)
REM  Needs: Python 3.11 or 3.12 installed on THIS machine, one time.
REM ============================================================================
cd /d "%~dp0"
setlocal
REM In CI (STEADY_CI=1) never wait for a key press.
if defined STEADY_CI set "PAUSE_CMD=rem" 
if not defined STEADY_CI set "PAUSE_CMD=pause"

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.12 from python.org, then run this again.
  %PAUSE_CMD% & exit /b 1
)

if not exist .venv-build\Scripts\python.exe python -m venv .venv-build
call .venv-build\Scripts\activate.bat
python -m pip install --upgrade pip >nul
pip install -r requirements.txt -r requirements-build.txt || goto :fail
pip install "faster-whisper>=1.0"
if errorlevel 1 echo [note] faster-whisper (transcripts) did not install on this Python - everything else, including the AI upscaler, is built in.

if not exist assets\steady.ico if exist make_icon.py python make_icon.py

pyinstaller --noconfirm --clean --windowed --name Steady ^
  --icon assets\steady.ico ^
  --add-data "assets;assets" ^
  --collect-all imageio_ffmpeg ^
  --collect-all onnxruntime ^
  --collect-submodules steady ^
  --exclude-module tkinter --exclude-module matplotlib --exclude-module PIL.ImageTk ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick3D --exclude-module PySide6.QtCharts ^
  --exclude-module PySide6.QtDataVisualization --exclude-module PySide6.QtPdf ^
  run.py || goto :fail

echo. & echo Zipping portable build...
powershell -NoLogo -Command "Compress-Archive -Force -Path 'dist\Steady' -DestinationPath 'Steady-Windows.zip'"

echo.
echo ============================================================
echo  DONE.
echo    Run it:    dist\Steady\Steady.exe
echo    Share it:  Steady-Windows.zip  (unzip anywhere, run Steady.exe)
echo ============================================================
%PAUSE_CMD% & exit /b 0

:fail
echo. & echo BUILD FAILED - read the messages above. & %PAUSE_CMD% & exit /b 1
