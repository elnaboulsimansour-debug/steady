@echo off
setlocal
cd /d "%~dp0"
title Steady - one-time setup
echo.
echo  === STEADY SETUP ===
echo  Needs internet ONCE to download components. After that Steady works fully offline.
echo.
set "PY="
py -3.12 --version >nul 2>nul && set "PY=py -3.12"
if not defined PY py -3.11 --version >nul 2>nul && set "PY=py -3.11"
if not defined PY py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY (
  echo  Python not found. Installing Python 3.12 with winget...
  winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
  echo.
  echo  Python is installed. Please DOUBLE-CLICK Install-Steady.bat AGAIN to finish.
  pause
  exit /b
)
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip -q
pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo  Install failed. Check your internet connection and run this file again.
  pause
  exit /b 1
)
echo.
echo  Installing the offline AI upscaler (optional, ~45 MB)...
pip install "faster-whisper>=1.0"
if errorlevel 1 echo  Some optional AI parts could not be installed The AI upscaler can be downloaded later inside Steady (Export section, DOWNLOAD AI UPSCALER). Steady works without it.
if defined STEADY_CI (
  echo CI mode: setup finished.
  exit /b 0
)
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Steady.lnk'); $s.TargetPath='%~dp0.venv\Scripts\pythonw.exe'; $s.Arguments='run.py'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0assets\steady.ico'; $s.Save()"
echo.
echo  Done! A "Steady" shortcut is now on your Desktop. Starting Steady...
start "" ".venv\Scripts\pythonw.exe" run.py
timeout /t 3 >nul
