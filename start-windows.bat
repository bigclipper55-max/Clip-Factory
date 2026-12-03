@echo off
REM Double-click this file to start Clip Factory on Windows.
cd /d "%~dp0"
where python >nul 2>nul || (
  echo Python is not installed. Get it from https://www.python.org/downloads/
  echo IMPORTANT: tick "Add python.exe to PATH" during install. Then try again.
  pause & exit /b 1
)
if not exist ".venv" (
  echo First run: setting things up, takes a few minutes...
  python -m venv .venv || (pause & exit /b 1)
)
call .venv\Scripts\activate.bat
python -m pip install --quiet --upgrade pip
python -m pip install --quiet --upgrade -r requirements.txt || (echo Install failed. Send a screenshot of this window to Claude. & pause & exit /b 1)
python -m pip install --quiet --upgrade --no-deps faster-whisper
python -m pip install --quiet --upgrade av >nul 2>nul || echo Optional package av skipped, that is OK.
python -m pip install --quiet --upgrade onnxruntime >nul 2>nul || echo Optional package onnxruntime skipped, that is OK.
if not exist "%USERPROFILE%\.streamlit" mkdir "%USERPROFILE%\.streamlit"
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (echo [general]& echo email = "")> "%USERPROFILE%\.streamlit\credentials.toml"
echo Opening Clip Factory in your browser... keep this window open while you use it.
python -m streamlit run app.py --browser.gatherUsageStats false
pause
