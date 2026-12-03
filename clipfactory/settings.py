"""App-wide settings (caption style, your @handle...), saved in settings.json so
both the sidebar and the AI assistant can change them."""
from __future__ import annotations

import json

from .config import DATA_DIR

FILE = DATA_DIR / "settings.json"

DEFAULTS = {
    "handle": "",              # shown small at the bottom of clips
    "highlight": "yellow",     # colour of the word being spoken: yellow / green / white
    "caption_size": 120,       # caption font size (80-160)
    "words_per_caption": 3,    # words on screen at once (1-5)
    "zoom": True,              # slow zoom on character pictures in stories
    "story_seconds": 65,       # default story length
    "sheet_link": "",          # Google Sheets tracker for the Analytics page
    "watchlist": [],           # auto-clipper sources: [{"url", "niche", "creator"}]
    "auto_per_source": 3,      # how many popular videos/clips to take per source each run
    "auto_clips_per_video": 5,  # how many clips to cut from each long video
    "auto_days": 7,            # only look at videos from the last N days
    "auto_layout": "blur",     # layout for auto clips: split / stream / blur / fill
}

LIMITS = {"caption_size": (70, 170), "words_per_caption": (1, 5), "story_seconds": (20, 180),
          "auto_per_source": (1, 10), "auto_clips_per_video": (1, 10), "auto_days": (1, 60)}
COLORS = ("yellow", "green", "white")


def load() -> dict:
    data = dict(DEFAULTS)
    try:
        data.update(json.loads(FILE.read_text(encoding="utf-8")))
    except Exception:
        pass
    return data


def save(**changes) -> dict:
    data = load()
    for k, v in changes.items():
        if k not in DEFAULTS or v is None:
            continue
        if k in LIMITS:
            lo, hi = LIMITS[k]
            v = max(lo, min(hi, int(v)))
        if k == "highlight" and v not in COLORS:
            continue
        data[k] = v
    FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data
