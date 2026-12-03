"""Shared settings and folder locations."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

# Your stuff lives OUTSIDE the app folder so app updates never touch it:
# API key, series, characters, settings, backgrounds and finished videos.
DATA_DIR = Path(os.getenv("CLIPFACTORY_DATA") or (Path.home() / "ClipFactoryData"))
DATA_DIR.mkdir(exist_ok=True)

OUTPUT_DIR = DATA_DIR / "output"            # finished, ready-to-post videos land here
DOWNLOADS_DIR = DATA_DIR / "downloads"      # raw videos pulled from YouTube / Twitch
BACKGROUNDS_DIR = DATA_DIR / "backgrounds"  # gameplay loops for split-screen + stories
SERIES_DIR = DATA_DIR / "series"            # saved AI story series and character pictures
WORK_DIR = ROOT / ".work"                   # temp files (kept in the app folder for ffmpeg)
ENV_FILE = DATA_DIR / ".env"                # your Claude API key


def _migrate_old_layout():
    """Older versions kept everything inside the app folder. Copy it over once."""
    import shutil

    for name in ("series", "backgrounds", "output", "downloads"):
        old, new = ROOT / name, DATA_DIR / name
        if old.is_dir() and any(p.name != "README.txt" for p in old.iterdir()) and not new.exists():
            shutil.copytree(old, new)
    for name, new in ((".env", ENV_FILE), ("settings.json", DATA_DIR / "settings.json")):
        old = ROOT / name
        if old.exists() and not new.exists():
            shutil.copy2(old, new)


_migrate_old_layout()
load_dotenv(ENV_FILE)
load_dotenv(ROOT / ".env")  # older location, if present

for _d in (OUTPUT_DIR, DOWNLOADS_DIR, BACKGROUNDS_DIR, SERIES_DIR, WORK_DIR):
    _d.mkdir(exist_ok=True)

# Claude model used for highlight picking, hooks, captions and story writing.
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")

# Final video size: vertical 9:16, 1080x1920 (what TikTok / Reels / Shorts want)
WIDTH, HEIGHT = 1080, 1920
FPS = 30


def has_claude_key() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def ffmpeg_exe() -> str:
    """Return a working ffmpeg. Uses the copy bundled with imageio-ffmpeg so
    beginners don't have to install ffmpeg by hand."""
    import shutil

    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def list_backgrounds() -> list[Path]:
    exts = {".mp4", ".mov", ".mkv", ".webm"}
    return sorted(p for p in BACKGROUNDS_DIR.iterdir() if p.suffix.lower() in exts)
