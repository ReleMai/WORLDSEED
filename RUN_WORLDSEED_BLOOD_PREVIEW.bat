@echo off
setlocal
cd /d "%~dp0"
python tools\play_blood_preview.py %*
if not errorlevel 1 exit /b 0
echo The WORLDSEED Blood preview could not start. Check the error above.
pause
exit /b 1
