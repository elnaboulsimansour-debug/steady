@echo off
REM Checks this PC end to end and writes selftest_report.txt (send that file if something fails).
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run Install-Steady.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
python tools\selftest.py
echo.
echo Report saved to selftest_report.txt
pause
