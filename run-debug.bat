@echo off
rem Same as run.bat but keeps a console open so errors are visible.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m readby %*
pause
