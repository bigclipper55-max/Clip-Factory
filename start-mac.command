#!/bin/bash
# Double-click this file to start Clip Factory on a Mac.
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python is not installed. Get it from https://www.python.org/downloads/ then try again."
  read -p "Press Enter to close"; exit 1
fi
if [ ! -d ".venv" ]; then
  echo "First run: setting things up (takes a few minutes)..."
  python3 -m venv .venv || { read -p "Setup failed. Press Enter to close"; exit 1; }
fi
source .venv/bin/activate
python -m pip install --quiet --upgrade pip
echo "Using $(python --version) on $(uname -m), macOS $(sw_vers -productVersion)"
python -m pip install --quiet --upgrade -r requirements.txt || { echo "Install failed. Send a screenshot of this window to Claude."; read -p "Press Enter to close"; exit 1; }
python -m pip install --quiet --upgrade --no-deps faster-whisper
# optional extras: fine if these fail on some Macs
python -m pip install --quiet --upgrade av >/dev/null 2>&1 || echo "(optional package 'av' skipped, that's OK)"
python -m pip install --quiet --upgrade onnxruntime >/dev/null 2>&1 || echo "(optional package 'onnxruntime' skipped, that's OK)"
mkdir -p ~/.streamlit; [ -f ~/.streamlit/credentials.toml ] || printf '[general]\nemail = ""\n' > ~/.streamlit/credentials.toml
echo "Opening Clip Factory in your browser... (keep this window open while you use it)"
python -m streamlit run app.py --browser.gatherUsageStats false
