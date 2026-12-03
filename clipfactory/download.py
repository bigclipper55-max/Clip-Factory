"""Download videos from YouTube, Twitch (VODs and clips), Kick, and most other
sites that yt-dlp supports."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import yt_dlp

from .config import DOWNLOADS_DIR, ffmpeg_exe


def _hms_to_seconds(text: str) -> float:
    """'1:02:03' -> 3723, '5:30' -> 330, '90' -> 90."""
    text = (text or "").strip()
    if not text:
        return 0.0
    total = 0.0
    for part in text.split(":"):
        total = total * 60 + float(part)
    return total


def download(
    url: str,
    start: str = "",
    end: str = "",
    progress: Callable[[str], None] | None = None,
) -> Path:
    """Download a video (optionally only the part between start and end, e.g.
    '1:20:00' to '1:35:00', which is MUCH faster for long Twitch VODs).

    Returns the path of the downloaded .mp4 file."""
    say = progress or (lambda _m: None)

    def hook(d):
        if d.get("status") == "downloading":
            pct = d.get("_percent_str", "").strip()
            say(f"Downloading... {pct}")
        elif d.get("status") == "finished":
            say("Download finished, preparing file...")

    opts = {
        "outtmpl": str(DOWNLOADS_DIR / "%(title).80B [%(id)s].%(ext)s"),
        # Best quality up to 1080p, merged to mp4
        "format": "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
        "merge_output_format": "mp4",
        "ffmpeg_location": ffmpeg_exe(),
        "noplaylist": True,
        "progress_hooks": [hook],
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": True,
    }

    if start or end:
        s = _hms_to_seconds(start)
        e = _hms_to_seconds(end) if end else float("inf")
        opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(s, e)])
        opts["force_keyframes_at_cuts"] = True
        opts["outtmpl"] = str(
            DOWNLOADS_DIR / f"%(title).70B [%(id)s] {int(s)}-{'end' if e == float('inf') else int(e)}.%(ext)s"
        )

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = Path(ydl.prepare_filename(info))

    # merged output is always .mp4
    mp4 = path.with_suffix(".mp4")
    if mp4.exists():
        return mp4
    if path.exists():
        return path
    # fall back: newest file in downloads
    newest = max(DOWNLOADS_DIR.glob("*"), key=lambda p: p.stat().st_mtime)
    return newest
