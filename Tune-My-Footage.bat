@echo off
REM Drag a video onto this file: it measures the shake and recommends settings (writes <video>.tune.txt)
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python tools\tune.py %*
pause
