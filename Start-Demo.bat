@echo off
setlocal
cd /d "%~dp0"
echo IrisVote - isolated academic demonstration
if not exist ".demo-env\Scripts\python.exe" (
  where py >nul 2>&1
  if errorlevel 1 (
    python -m venv .demo-env
  ) else (
    py -3.13 -m venv .demo-env || py -3.12 -m venv .demo-env || py -3.11 -m venv .demo-env
  )
)
if not exist ".demo-env\Scripts\python.exe" goto failed
".demo-env\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r backend\requirements.txt
if errorlevel 1 goto failed
".demo-env\Scripts\python.exe" backend\demo_local.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Setup failed. Check Python, Node.js and network access. See INSTALLATION.md.
if not defined IRIS_DEMO_NO_BROWSER pause
exit /b 1
