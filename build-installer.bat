@echo off
rem Builds dist\Steady-Setup.exe (needs NSIS 3: winget install NSIS.NSIS)
cd /d "%~dp0"
set "MAKENSIS=makensis"
where makensis >nul 2>nul || set "MAKENSIS=%ProgramFiles(x86)%\NSIS\makensis.exe"
if not exist dist mkdir dist
rem one version everywhere (from steady\__init__.py): launcher resource, installer, Mac script
python tools\sync_version.py || py tools\sync_version.py
python -c "import ziglang" 2>nul && (cd installer\launcher && python -m ziglang cc -target x86_64-windows-gnu -O2 -municode -Wl,--subsystem,windows launcher.c launcher.rc -lshell32 -lgdi32 -luser32 -o Steady.exe & cd ..\..)
"%MAKENSIS%" installer\Steady.nsi
if errorlevel 1 (echo Build failed & pause & exit /b 1)
echo.
echo Built dist\Steady-Setup.exe
pause
