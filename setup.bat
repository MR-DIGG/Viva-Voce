@echo off
setlocal
title Viva Voce - setup
cd /d "%~dp0"

echo.
echo   Viva Voce setup
echo   -------------
echo.

where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3.11") else (set "PY=python")
%PY% --version >nul 2>nul
if errorlevel 1 (
    set "PY=python"
    python --version >nul 2>nul
    if errorlevel 1 (
        echo   Python was not found. Install Python 3.11 from https://www.python.org
        echo   and tick "Add python.exe to PATH", then run setup.bat again.
        pause
        exit /b 1
    )
)

if not exist ".venv\Scripts\python.exe" (
    echo   Creating environment in .venv ...
    %PY% -m venv .venv || (echo   Could not create the environment. & pause & exit /b 1)
)
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip >nul

echo   What would you like to install?
echo.
echo     1  Core            player, Windows voices, export, Voice Builder basics
echo     2  + Natural       adds Kokoro neural voices (offline)
echo     3  Everything      adds transcription + voice cloning (large; GPU recommended)
echo.
set /p CHOICE="  Choose 1, 2 or 3 [1]: "
if "%CHOICE%"=="" set CHOICE=1

echo.
echo   Installing core ...
"%VPY%" -m pip install -r requirements.txt || goto :fail
if "%CHOICE%"=="1" goto :done

if "%CHOICE%"=="3" (
    echo   Installing PyTorch ...
    "%VPY%" tools\install_voice.py torch || goto :fail
)
echo   Installing Natural voices ...
"%VPY%" -m pip install -r requirements-natural.txt || goto :fail
if not "%CHOICE%"=="3" goto :done
echo   Installing voice tools (this can take a while) ...
"%VPY%" tools\install_voice.py voice || goto :fail

:done
echo.
where ffmpeg >nul 2>nul || echo   Note: FFmpeg isn't on PATH - using the bundled copy. For the system one: winget install Gyan.FFmpeg
echo.
echo   Done. Start Viva Voce with run.bat
echo.
pause
exit /b 0

:fail
echo.
echo   Installation failed - see the messages above.
pause
exit /b 1
