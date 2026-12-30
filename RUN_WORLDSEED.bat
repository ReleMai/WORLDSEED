@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    set PY=py -3
) else (
    set PY=python
)
%PY% -c "import pygame, moderngl, glcontext" >nul 2>nul
if not errorlevel 1 (
    %PY% run_worldseed_gpu.py %*
    if not errorlevel 1 exit /b 0
    if not errorlevel 3 goto failed
)
echo The release HUD needs the GPU dependencies and OpenGL 3.3.
echo Starting the software renderer.
%PY% -c "import pygame" >nul 2>nul
if errorlevel 1 (
    echo Installing pygame-ce...
    %PY% -m pip install "pygame-ce>=2.5.3,<3"
    if errorlevel 1 goto failed
)
%PY% run_worldseed.py --window
if not errorlevel 1 exit /b 0
:failed
echo WORLDSEED failed to start. Check the error message above.
pause
exit /b 1
