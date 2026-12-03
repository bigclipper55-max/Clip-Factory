#!/bin/bash
# Double-click this file to start Clip Factory on a Mac.
# It updates itself from GitHub every time it starts, so you never reinstall.
# (Everything is wrapped in { } so the file can safely update itself.)
{
cd "$(dirname "$0")"
APP_DIR="$(pwd)"
DATA_DIR="$HOME/ClipFactoryData"
REPO="bigclipper55-max/Clip-Factory"
mkdir -p "$DATA_DIR"

# ---------- 1. update the app ----------
update_app() {
  local auth=()
  if [ -s "$DATA_DIR/github_token.txt" ]; then
    auth=(-H "Authorization: Bearer $(tr -d ' \n\r' < "$DATA_DIR/github_token.txt")")
  fi
  local latest
  latest=$(curl -fsSL "${auth[@]}" -H "Accept: application/vnd.github.sha" \
           "https://api.github.com/repos/$REPO/commits/main" 2>/dev/null) || {
    echo "(Couldn't check for updates, starting the version you have.)"; return; }
  if [ "$latest" = "$(cat .version 2>/dev/null)" ]; then
    echo "Clip Factory is up to date."; return
  fi
  echo "Downloading the newest version of Clip Factory..."
  local tmp; tmp=$(mktemp -d)
  curl -fsSL "${auth[@]}" -o "$tmp/app.zip" "https://api.github.com/repos/$REPO/zipball/main" \
    && unzip -q "$tmp/app.zip" -d "$tmp/x" || { echo "(Update failed, starting the version you have.)"; rm -rf "$tmp"; return; }
  local src; src=$(find "$tmp/x" -mindepth 1 -maxdepth 1 -type d | head -1)
  # copy new files over the app (your data lives in ~/ClipFactoryData, so it's safe)
  rsync -a --exclude ".venv" --exclude ".work" "$src/" "$APP_DIR/" 2>/dev/null || cp -R "$src/." "$APP_DIR/"
  chmod +x "$APP_DIR"/*.command 2>/dev/null
  echo "$latest" > .version
  rm -rf "$tmp"
  echo "Updated! Restarting..."
  exec "$APP_DIR/start-mac.command"
}
update_app

# ---------- 2. already running? ----------
OLD_PID=$(lsof -ti tcp:8501 -sTCP:LISTEN 2>/dev/null | head -1)
if [ -n "$OLD_PID" ]; then
  if ps -o command= -p "$OLD_PID" | grep -qF "$APP_DIR" && curl -fs -o /dev/null http://localhost:8501/_stcore/health; then
    echo "Clip Factory is already running, opening it..."
    open "http://localhost:8501"; sleep 1; exit 0
  fi
  echo "Closing an old copy of Clip Factory that was still running..."
  kill "$OLD_PID" 2>/dev/null; sleep 2; kill -9 "$OLD_PID" 2>/dev/null
fi

# ---------- 3. make a "Clip Factory" app on your Desktop and in Applications ----------
make_mac_app() {
  # Builds a real little Mac app (AppleScript applet) that opens this launcher.
  local dest="$1/Clip Factory.app" stamp="v2 $APP_DIR"
  [ "$(cat "$dest/Contents/Resources/clipfactory.txt" 2>/dev/null)" = "$stamp" ] && return
  command -v osacompile >/dev/null 2>&1 || return
  rm -rf "$dest"
  local script="$APP_DIR/start-mac.command"
  osacompile -o "$dest" \
    -e 'tell application "Terminal"' \
    -e 'activate' \
    -e "do script quoted form of \"$script\"" \
    -e 'end tell' >/dev/null 2>&1 || { echo "(Couldn't create the Clip Factory app icon, that's OK.)"; return; }
  if [ -f "$APP_DIR/assets/icon.png" ]; then
    local set; set="$(mktemp -d)/icon.iconset"; mkdir -p "$set"
    for sz in 16 32 128 256 512; do
      sips -z $sz $sz "$APP_DIR/assets/icon.png" --out "$set/icon_${sz}x${sz}.png" >/dev/null 2>&1
      sips -z $((sz*2)) $((sz*2)) "$APP_DIR/assets/icon.png" --out "$set/icon_${sz}x${sz}@2x.png" >/dev/null 2>&1
    done
    iconutil -c icns "$set" -o "$dest/Contents/Resources/applet.icns" >/dev/null 2>&1
  fi
  echo "$stamp" > "$dest/Contents/Resources/clipfactory.txt"
  echo "Made the Clip Factory app in $1"
  codesign --force --deep --sign - "$dest" >/dev/null 2>&1
  touch "$dest"
}
if [ "$(uname)" = "Darwin" ]; then
  mkdir -p "$HOME/Applications"
  make_mac_app "$HOME/Applications"
  # copy it to the Desktop too (macOS may ask to let Terminal use the Desktop: click OK)
  if [ -d "$HOME/Applications/Clip Factory.app" ] && \
     [ "$(cat "$HOME/Desktop/Clip Factory.app/Contents/Resources/clipfactory.txt" 2>/dev/null)" != \
       "$(cat "$HOME/Applications/Clip Factory.app/Contents/Resources/clipfactory.txt")" ]; then
    rm -rf "$HOME/Desktop/Clip Factory.app" 2>/dev/null
    if cp -R "$HOME/Applications/Clip Factory.app" "$HOME/Desktop/" 2>/dev/null; then
      echo "Put the Clip Factory app on your Desktop."
    else
      echo "Couldn't put the app on your Desktop. It's in your Applications folder: $HOME/Applications"
    fi
  fi
fi

# ---------- 4. install / update Python packages (only when needed) ----------
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python is not installed. Get it from https://www.python.org/downloads/ then try again."
  read -p "Press Enter to close"; exit 1
fi
if [ ! -d ".venv" ]; then
  echo "First run: setting things up (takes a few minutes)..."
  python3 -m venv .venv || { read -p "Setup failed. Press Enter to close"; exit 1; }
fi
source .venv/bin/activate
echo "Using $(python --version) on $(uname -m), macOS $(sw_vers -productVersion)"
REQ_HASH=$(cat requirements.txt | shasum | cut -d' ' -f1)
if [ "$REQ_HASH" != "$(cat .venv/.req_hash 2>/dev/null)" ]; then
  echo "Installing what the app needs..."
  python -m pip install --quiet --upgrade pip
  python -m pip install --quiet --upgrade -r requirements.txt || { echo "Install failed. Send a screenshot of this window to Claude."; read -p "Press Enter to close"; exit 1; }
  python -m pip install --quiet --upgrade --no-deps faster-whisper
  # optional extras: fine if these fail on some Macs
  python -m pip install --quiet --upgrade av >/dev/null 2>&1 || echo "(optional package 'av' skipped, that's OK)"
  python -m pip install --quiet --upgrade onnxruntime >/dev/null 2>&1 || echo "(optional package 'onnxruntime' skipped, that's OK)"
  echo "$REQ_HASH" > .venv/.req_hash
else
  # keep the YouTube/Twitch downloader fresh (sites change often)
  python -m pip install --quiet --upgrade yt-dlp >/dev/null 2>&1
fi

# ---------- 5. start ----------
mkdir -p ~/.streamlit; [ -f ~/.streamlit/credentials.toml ] || printf '[general]\nemail = ""\n' > ~/.streamlit/credentials.toml
echo "Opening Clip Factory in your browser... (keep this window open while you use it)"
echo "Your videos, series and settings are in: $DATA_DIR"
python -m streamlit run app.py --browser.gatherUsageStats false
exit
}
