"""Shared settings and folder locations."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

OUTPUT_DIR = ROOT / "output"          # finished, ready-to-post videos land here
DOWNLOADS_DIR = ROOT / "downloads"    # raw videos pulled from YouTube / Twitch
BACKGROUNDS_DIR = ROOT / "backgrounds"  # gameplay loops for split-screen + stories
SERIES_DIR = ROOT / "series"          # saved AI story characters / series
WORK_DIR = ROOT / ".work"             # temp files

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
