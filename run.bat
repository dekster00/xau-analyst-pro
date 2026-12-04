@echo off
REM XAU Analyst Pro launcher: double-click to run.
REM First run creates a Python environment and installs packages (a few minutes).
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Install Python 3.11 or newer from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during setup. Then run this file again.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo First run: setting up, please wait...
  python -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
)
".venv\Scripts\python.exe" -m xau_analyst
if errorlevel 1 goto :fail
exit /b 0
:fail
echo.
echo Something went wrong. Copy the messages above and send them to Claude.
echo Log file: %APPDATA%\XAUAnalystPro\logs\xau_analyst.log
pause
exit /b 1
