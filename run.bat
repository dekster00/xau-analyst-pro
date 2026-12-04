@echo off
REM XAU Analyst Pro launcher: double-click to run.
REM First run creates a Python environment and installs packages (a few minutes).
REM The MetaTrader5 package supports Python 3.11 to 3.14 only (not 3.15 yet).
cd /d "%~dp0"

if exist ".venv\setup_ok.txt" goto :launch

set "PY="
for %%V in (3.14 3.13 3.12 3.11) do (
  if not defined PY py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 14) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  REM Newer Python install manager can add 3.14 next to 3.15.
  where py >nul 2>nul && (
    echo Python 3.14 is needed for MetaTrader 5. Trying to install it automatically...
    py install 3.14 && py -3.14 -c "import sys" >nul 2>nul && set "PY=py -3.14"
  )
)
if not defined PY (
  echo Python 3.11 to 3.14 was not found. The MetaTrader5 package does not support Python 3.15 yet.
  echo.
  echo 1. Download Python 3.14 from https://www.python.org/downloads/ (look for "Python 3.14.x").
  echo 2. In the installer, tick "Add python.exe to PATH", then click Install Now.
  echo    You can keep Python 3.15 installed; this launcher picks 3.14 automatically.
  echo 3. Close this window and double-click run.bat again.
  echo.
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
echo ok> ".venv\setup_ok.txt"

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
