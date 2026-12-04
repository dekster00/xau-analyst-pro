@echo off
REM XAU Analyst Pro launcher: double-click to run.
REM First run creates a Python environment and installs packages (a few minutes).
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto :launch

REM Find a real Python 3.11+ (the "python" Microsoft Store shortcut is not a real install).
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python 3.11 or newer was not found on this PC.
  echo.
  echo 1. Download it from https://www.python.org/downloads/
  echo 2. In the installer, tick "Add python.exe to PATH", then click Install Now.
  echo 3. Close this window and double-click run.bat again.
  echo.
  start "" https://www.python.org/downloads/
  pause
  exit /b 1
)
echo Using: %PY%
%PY% --version
echo First run: setting up, please wait (a few minutes)...
if exist ".venv" rmdir /s /q ".venv"
%PY% -m venv .venv || goto :fail
".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail

:launch
echo Starting XAU Analyst Pro...
".venv\Scripts\python.exe" -m xau_analyst
if errorlevel 1 goto :fail
exit /b 0

:fail
echo.
echo Something went wrong. Take a screenshot of this window and send it to Claude.
echo Log file: %APPDATA%\XAUAnalystPro\logs\xau_analyst.log
pause
exit /b 1
