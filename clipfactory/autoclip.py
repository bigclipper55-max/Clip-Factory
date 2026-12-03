"""Auto-clipper: checks your watchlist of streamers / channels, finds their most
popular recent videos and clips, and turns the best moments into clips that wait
in a review queue for you to approve.

- YouTube channels: newest uploads and streams, ranked by views. Uses YouTube's
  "most replayed" graph to find the hottest moments, so it only downloads those
  few minutes instead of a whole 5-hour stream.
- Twitch channels: the channel's top clips of the week (already the best moments).

Run it from the app (Auto-clip tab) or double-click auto-clip-mac.command.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

import yt_dlp

from . import clipper, download, render, settings
from .config import OUTPUT_DIR, WORK_DIR, list_backgrounds

REVIEW_DIR = OUTPUT_DIR / "review"   # new auto clips wait here
READY_DIR = OUTPUT_DIR / "ready"     # clips you approved
SEEN_FILE = WORK_DIR / "autoclip_seen.json"


def _seen() -> set[str]:
    try:
        return set(json.loads(SEEN_FILE.read_text()))
    except Exception:
        return set()


def _mark_seen(key: str):
    s = _seen()
    s.add(key)
    SEEN_FILE.write_text(json.dumps(sorted(s)))


def _ydl(extra: dict | None = None):
    opts = {"quiet": True, "no_warnings": True, "skip_download": True}
    opts.update(extra or {})
    return yt_dlp.YoutubeDL(opts)


def source_kind(url: str) -> str:
    u = url.lower()
    if "twitch.tv" in u:
        return "twitch"
    if "youtube.com" in u or "youtu.be" in u:
        return "youtube"
    return "other"


def is_single_video(url: str) -> bool:
    """A link to one video (not a whole channel)."""
    u = url.lower()
    return any(k in u for k in ("watch?v=", "youtu.be/", "/shorts/", "/live/", "/clip/",
                                "clips.twitch.tv", "/videos/"))


def _twitch_user(url: str) -> str:
    return url.rstrip("/").split("twitch.tv/")[-1].split("/")[0].split("?")[0]


def find_candidates(source: dict, per_source: int, days: int, say: Callable[[str], None]) -> list[dict]:
    """Return the most popular recent videos/clips for one watchlist entry."""
    url = source["url"].strip()
    kind = source_kind(url)
    found: list[dict] = []
    if is_single_video(url):
        say(f"That's a single video link, clipping it directly.")
        with _ydl() as ydl:
            info = ydl.extract_info(url, download=False)
        found.append({"url": info.get("webpage_url") or url, "title": info.get("title") or "Video",
                      "views": info.get("view_count") or 0,
                      "kind": "twitch_clip" if "twitch" in url.lower() and (info.get("duration") or 0) <= 90
                      else ("youtube" if kind == "youtube" else "single"),
                      "duration": info.get("duration") or 0})
    elif kind == "twitch":
        user = _twitch_user(url)
        rng = "24hr" if days <= 1 else "7d" if days <= 7 else "30d"
        say(f"Looking at {user}'s top Twitch clips ({rng})...")
        with _ydl({"extract_flat": "in_playlist", "playlistend": 25}) as ydl:
            info = ydl.extract_info(f"https://www.twitch.tv/{user}/clips?filter=clips&range={rng}",
                                    download=False)
        for e in info.get("entries") or []:
            if not e:
                continue
            found.append({"url": e.get("url") or e.get("webpage_url"), "title": e.get("title") or "Twitch clip",
                          "views": e.get("view_count") or 0, "kind": "twitch_clip",
                          "duration": e.get("duration") or 0})
    elif kind == "youtube":
        base = url.split("?")[0].rstrip("/")
        for tab in ("/videos", "/streams"):
            if base.endswith(("/videos", "/streams", "/shorts")) and tab != "/videos":
                continue
            page = base if base.endswith(("/videos", "/streams")) else base + tab
            say(f"Looking at {page} ...")
            try:
                with _ydl({"extract_flat": "in_playlist", "playlistend": 15}) as ydl:
                    info = ydl.extract_info(page, download=False)
            except Exception:
                continue
            for e in info.get("entries") or []:
                if not e or not e.get("id"):
                    continue
                ts = e.get("timestamp") or e.get("release_timestamp")
                if ts and datetime.fromtimestamp(ts) < datetime.now() - timedelta(days=days):
                    continue
                found.append({"url": f"https://www.youtube.com/watch?v={e['id']}",
                              "title": e.get("title") or "YouTube video",
                              "views": e.get("view_count") or 0, "kind": "youtube",
                              "duration": e.get("duration") or 0})
    else:
        found.append({"url": url, "title": source.get("creator") or url, "views": 0,
                      "kind": "single", "duration": 0})

    seen = _seen()
    fresh = [c for c in found if c["url"] and c["url"] not in seen]
    fresh.sort(key=lambda c: c["views"], reverse=True)
    return fresh[:per_source]


def hot_moments(video_url: str, n: int = 2, window: int = 75) -> tuple[list[tuple[float, float]], dict]:
    """Use YouTube's 'most replayed' graph to find the hottest moments."""
    with _ydl() as ydl:
        info = ydl.extract_info(video_url, download=False)
    heat = info.get("heatmap") or []
    dur = info.get("duration") or 0
    picks: list[tuple[float, float]] = []
    for h in sorted(heat, key=lambda h: h.get("value", 0), reverse=True):
        mid = (h["start_time"] + h["end_time"]) / 2
        if mid < 30 or any(abs(mid - (a + b) / 2) < 90 for a, b in picks):
            continue  # skip intros and moments too close to one we already have
        start = max(0.0, mid - window * 0.55)
        picks.append((start, min(dur or start + window, start + window)))
        if len(picks) >= n:
            break
    return picks, info


def _layout() -> tuple[str, Path | None]:
    cfg = settings.load()
    layout = cfg.get("auto_layout", "blur")
    bgs = list_backgrounds()
    if layout == "split" and not bgs:
        layout = "blur"
    return layout, (bgs[0] if bgs and layout == "split" else None)


def run(say: Callable[[str], None] | None = None, whisper_size: str = "base") -> list[Path]:
    """One full auto-clip run over the whole watchlist. Returns the new clips."""
    say = say or print
    cfg = settings.load()
    watch = cfg.get("watchlist") or []
    if not watch:
        say("Your watchlist is empty. Add some streamers or channels first.")
        return []
    layout, bg = _layout()
    per_video = int(cfg.get("auto_clips_per_video", 5))
    made: list[Path] = []
    for src in watch:
        creator = src.get("creator") or src["url"]
        niche = src.get("niche") or "streamer clips"
        try:
            cands = find_candidates(src, int(cfg["auto_per_source"]), int(cfg["auto_days"]), say)
        except Exception as e:
            say(f"⚠️ Couldn't check {creator}: {e}")
            continue
        if not cands:
            say(f"No new popular videos from {creator}.")
        for c in cands:
            try:
                say(f"🎯 {creator}: {c['title']} ({c['views']:,} views)")
                out_dir = REVIEW_DIR / f"{datetime.now():%Y%m%d-%H%M}-{clipper.slug(creator, 20)}"
                if c["kind"] == "twitch_clip":
                    path = download.download(c["url"], progress=say)
                    dur, _ = render.probe(path)
                    results = clipper.make_clips(path, f"{creator}: {c['title']}", manual=[(0.0, dur)],
                                                 layout=layout, background=bg, niche=niche,
                                                 whisper_size=whisper_size, highlight_color=cfg["highlight"],
                                                 watermark=cfg["handle"], out_dir=out_dir, progress=say)
                    made += [r.video for r in results]
                else:
                    moments, info = hot_moments(c["url"], n=per_video) if c["kind"] == "youtube" else ([], {})
                    whole = not moments
                    if whole:
                        if c.get("duration") and c["duration"] > 40 * 60:
                            say("  No 'most replayed' data and it's too long to scan, skipping.")
                            _mark_seen(c["url"])
                            continue
                        moments = [(0.0, 0.0)]  # whole (short) video
                    say(f"  Cutting {per_video if whole else len(moments)} clip(s) from this video...")
                    for start, end in moments:
                        s_txt = "" if end == 0 else str(int(start))
                        e_txt = "" if end == 0 else str(int(end))
                        path = download.download(c["url"], s_txt, e_txt, say)
                        results = clipper.make_clips(
                            path, f"{creator}: {c['title']}", n_clips=per_video if whole else 1,
                            min_len=20, max_len=60,
                            layout=layout, background=bg, niche=niche, whisper_size=whisper_size,
                            highlight_color=cfg["highlight"], watermark=cfg["handle"],
                            out_dir=out_dir, progress=say)
                        made += [r.video for r in results]
                _mark_seen(c["url"])
            except Exception as e:
                say(f"⚠️ Skipped '{c['title']}': {e}")
    say(f"✅ Auto-clip finished: {len(made)} new clip(s) waiting for review.")
    return made


# ---------------- background run (keeps going if you click around the app) ----------------
JOB: dict = {"running": False, "log": [], "made": 0, "error": "", "finished": ""}


def start_background(whisper_size: str = "base") -> bool:
    """Start a run in the background. Returns False if one is already running."""
    import threading

    if JOB["running"]:
        return False
    JOB.update(running=True, log=[], made=0, error="", finished="")

    def work():
        try:
            JOB["made"] = len(run(lambda m: JOB["log"].append(m), whisper_size))
        except Exception as e:
            JOB["error"] = str(e)
        finally:
            JOB["running"] = False
            JOB["finished"] = datetime.now().strftime("%I:%M %p").lstrip("0")

    threading.Thread(target=work, daemon=True).start()
    return True


def review_queue() -> list[Path]:
    if not REVIEW_DIR.exists():
        return []
    return sorted(REVIEW_DIR.rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)


def approve(video: Path) -> Path:
    READY_DIR.mkdir(parents=True, exist_ok=True)
    dest = READY_DIR / f"{video.parent.name}-{video.name}"
    shutil.move(str(video), dest)
    txt = video.with_suffix(".txt")
    if txt.exists():
        shutil.move(str(txt), dest.with_suffix(".txt"))
    return dest


def reject(video: Path):
    video.unlink(missing_ok=True)
    video.with_suffix(".txt").unlink(missing_ok=True)


if __name__ == "__main__":
    run()
