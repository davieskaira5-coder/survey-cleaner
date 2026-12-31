@echo off
cd /d "%~dp0"
set PY=python
where py >nul 2>nul
if not errorlevel 1 set PY=py
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Get it from https://www.python.org/downloads/
  echo During setup, tick "Add python.exe to PATH", then run this file again.
  pause
  exit /b
)
echo Preparing Survey Studio. The first time takes a few minutes and needs internet.
%PY% -m pip install -r requirements.txt
%PY% -m streamlit run app.py --server.showEmailPrompt false --browser.gatherUsageStats false
pause
