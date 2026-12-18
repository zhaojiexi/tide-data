@echo off
setlocal
cd /d "%~dp0"
python.exe scripts\collect.py
if errorlevel 1 (
  echo Update failed. Check the connection and the Python 3.10+ installation.
  pause
  exit /b 1
)
echo Statistics are ready in the data folder.
pause
