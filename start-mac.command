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
python -m pip install --quiet --upgrade -r requirements.txt || { read -p "Install failed. Press Enter to close"; exit 1; }
echo "Opening Clip Factory in your browser... (keep this window open while you use it)"
python -m streamlit run app.py --browser.gatherUsageStats false
