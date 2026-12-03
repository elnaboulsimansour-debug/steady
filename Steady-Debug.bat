@echo off
REM Runs Steady with a visible console so any error message can be copied and sent.
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python run.py
pause
