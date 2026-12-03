"""Posting queue + auto-posting to TikTok, Instagram Reels and YouTube Shorts
through Upload-Post (upload-post.com).

How it works:
- Approved videos go into the posting queue (with caption + hashtags).
- The app spreads them over the day (e.g. 4 posts a day between 11am and 10pm).
- When you click "Schedule" (or auto-approve is on), each video is sent to
  Upload-Post with its posting time. Upload-Post then posts it at that time,
  so your computer doesn't need to stay on.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from . import settings
from .config import DATA_DIR

QUEUE_FILE = DATA_DIR / "post_queue.json"
API = "https://api.upload-post.com/api/upload"
PLATFORMS = {"tiktok": "TikTok", "instagram": "Instagram Reels", "youtube": "YouTube Shorts"}


# ---------------- queue ----------------
def load() -> list[dict]:
    try:
        return json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(items: list[dict]):
    QUEUE_FILE.write_text(json.dumps(items, indent=2), encoding="utf-8")


def read_post_text(video: Path) -> tuple[str, str]:
    """(caption with hashtags, title) from the .txt file next to a video."""
    txt = video.with_suffix(".txt")
    if not txt.exists():
        return "", video.stem.replace("-", " ")
    body = txt.read_text(encoding="utf-8").split("\n---")[0].strip()
    hook = ""
    for line in txt.read_text(encoding="utf-8").splitlines():
        if line.lower().startswith(("on-screen hook:", "hook:", "title:")):
            hook = line.split(":", 1)[1].strip()
            break
    first_line = body.splitlines()[0] if body else video.stem
    return body, (hook or first_line)[:95]


def add(video: Path, ai_generated: bool = False) -> dict:
    items = load()
    if any(i["video"] == str(video) and i["status"] != "failed" for i in items):
        return next(i for i in items if i["video"] == str(video))
    caption, title = read_post_text(video)
    if ai_generated and "#aigenerated" not in caption.lower():
        caption = (caption + " #AIgenerated").strip()
    item = {"id": uuid.uuid4().hex[:8], "video": str(video), "caption": caption, "title": title,
            "ai_generated": ai_generated, "status": "waiting", "when": "", "job": "", "error": "",
            "added": datetime.now().isoformat(timespec="seconds")}
    items.append(item)
    _save(items)
    cfg = settings.load()
    if cfg.get("auto_approve") and cfg.get("uploadpost_key"):
        schedule([item["id"]])
    return item


def update(item_id: str, **changes):
    items = load()
    for i in items:
        if i["id"] == item_id:
            i.update(changes)
    _save(items)


def remove(item_id: str):
    _save([i for i in load() if i["id"] != item_id])


# ---------------- schedule ----------------
def _slots_for_day(day: datetime, per_day: int, start_h: int, end_h: int) -> list[datetime]:
    span = max(1, end_h - start_h) * 60
    step = span / per_day
    return [day.replace(hour=start_h, minute=0, second=0, microsecond=0) + timedelta(minutes=step * k + step / 2)
            for k in range(per_day)]


def next_free_slots(n: int) -> list[datetime]:
    cfg = settings.load()
    per_day = int(cfg.get("posts_per_day", 4))
    start_h, end_h = int(cfg.get("post_start_hour", 11)), int(cfg.get("post_end_hour", 22))
    taken = {i["when"] for i in load() if i["status"] in ("scheduled", "posted") and i["when"]}
    now = datetime.now() + timedelta(minutes=20)
    out: list[datetime] = []
    day = now
    for _ in range(60):
        for slot in _slots_for_day(day, per_day, start_h, end_h):
            iso = slot.isoformat(timespec="minutes")
            if slot > now and iso not in taken:
                out.append(slot)
                taken.add(iso)
                if len(out) >= n:
                    return out
        day = (day + timedelta(days=1)).replace(hour=0, minute=0)
    return out


# ---------------- Upload-Post ----------------
def _send(item: dict, when: datetime | None) -> str:
    import requests

    cfg = settings.load()
    key = (cfg.get("uploadpost_key") or "").strip()
    user = (cfg.get("uploadpost_user") or "").strip()
    plats = [p for p in cfg.get("post_platforms", list(PLATFORMS)) if p in PLATFORMS]
    if not key or not user:
        raise RuntimeError("Add your Upload-Post API key and profile name on the Posting tab first.")
    if not plats:
        raise RuntimeError("Pick at least one platform on the Posting tab.")
    data = [("user", user), ("title", item["title"] or "New video"), ("description", item["caption"]),
            ("async_upload", "true")]
    data += [("platform[]", p) for p in plats]
    if "tiktok" in plats:
        data += [("tiktok_title", item["caption"][:2000]), ("privacy_level", "PUBLIC_TO_EVERYONE")]
    if when is not None:
        data += [("scheduled_date", when.astimezone().isoformat(timespec="seconds"))]
    with open(item["video"], "rb") as f:
        r = requests.post(API, headers={"Authorization": f"Apikey {key}"}, data=data,
                          files={"video": (Path(item["video"]).name, f, "video/mp4")}, timeout=600)
    if r.status_code >= 400:
        try:
            msg = r.json().get("message") or r.json().get("error") or r.text
        except Exception:
            msg = r.text
        raise RuntimeError(f"Upload-Post said: {msg[:300]}")
    try:
        body = r.json()
    except Exception:
        body = {}
    return str(body.get("job_id") or body.get("request_id") or "ok")


def schedule(item_ids: list[str], now: bool = False) -> list[str]:
    """Send items to Upload-Post, each at the next free time slot (or right now)."""
    items = {i["id"]: i for i in load()}
    todo = [items[x] for x in item_ids if x in items and items[x]["status"] in ("waiting", "failed")]
    slots = [None] * len(todo) if now else next_free_slots(len(todo))
    errors = []
    for item, when in zip(todo, slots):
        try:
            job = _send(item, when)
            update(item["id"], status="posted" if when is None else "scheduled",
                   when=(when or datetime.now()).isoformat(timespec="minutes"), job=job, error="")
        except Exception as e:
            update(item["id"], status="failed", error=str(e))
            errors.append(str(e))
    return errors
