@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Viva Voce isn't installed yet - running setup first.
    call setup.bat || exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m readby %*
