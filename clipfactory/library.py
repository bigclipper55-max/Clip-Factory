"""My videos: mark clips as uploaded (moves them into output/uploaded) or back."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .config import OUTPUT_DIR

UPLOADED_DIR = OUTPUT_DIR / "uploaded"
_ORIGINS = UPLOADED_DIR / ".moved_from.json"


def _origins() -> dict:
    try:
        return json.loads(_ORIGINS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def is_uploaded(video: Path) -> bool:
    return UPLOADED_DIR in video.parents


def _move_pair(video: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    n = 2
    base = dest
    while dest.exists():
        dest = base.with_name(f"{base.stem}-{n}{base.suffix}")
        n += 1
    shutil.move(str(video), dest)
    txt = video.with_suffix(".txt")
    if txt.exists():
        shutil.move(str(txt), dest.with_suffix(".txt"))
    return dest


def mark_uploaded(video: Path) -> Path:
    name = video.name if video.parent == OUTPUT_DIR else f"{video.parent.name}-{video.name}"
    dest = _move_pair(video, UPLOADED_DIR / name)
    o = _origins()
    o[dest.name] = str(video)
    _ORIGINS.write_text(json.dumps(o, indent=2), encoding="utf-8")
    return dest


def unmark_uploaded(video: Path) -> Path:
    o = _origins()
    back = Path(o.pop(video.name, "") or OUTPUT_DIR / "ready" / video.name)
    dest = _move_pair(video, back)
    _ORIGINS.write_text(json.dumps(o, indent=2), encoding="utf-8")
    return dest
