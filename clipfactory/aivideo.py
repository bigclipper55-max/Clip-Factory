"""Real AI video for story episodes, made with fal.ai (fal.ai).

For each scene of a story:
1. An image model draws the first frame, using your character pictures as
   references so Jordan / Penelope look the same in every scene.
2. A video model turns that frame into a moving clip (the characters act out the scene).
The clips are joined, then the narrator voice and captions go on top.

Costs (fal.ai prices, Dec 2026, can change): about $0.08 per scene picture and
$0.084 per second of video, so a 60-second episode is about $5.50.
"""
from __future__ import annotations

import base64
import math
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from .config import ENV_FILE, WORK_DIR, ffmpeg_exe

IMAGE_MODEL = "fal-ai/nano-banana-2/edit"
VIDEO_MODEL = "fal-ai/kling-video/o3/standard/image-to-video"
PRICE_IMAGE = 0.08
PRICE_VIDEO_SECOND = 0.084
QUEUE = "https://queue.fal.run/"


# ---------------- key ----------------
def fal_key() -> str:
    return (os.getenv("FAL_KEY") or "").strip()


def has_fal_key() -> bool:
    return bool(fal_key())


def save_fal_key(key: str):
    key = "".join(key.split()).strip('"').strip("'")
    lines = []
    if ENV_FILE.exists():
        lines = [l for l in ENV_FILE.read_text().splitlines() if not l.startswith("FAL_KEY")]
    if key:
        lines.append(f"FAL_KEY={key}")
    ENV_FILE.write_text("\n".join(lines) + "\n")
    if key:
        os.environ["FAL_KEY"] = key
    else:
        os.environ.pop("FAL_KEY", None)


def estimate_cost(seconds: float, scenes: int) -> float:
    return scenes * PRICE_IMAGE + seconds * PRICE_VIDEO_SECOND


# ---------------- fal queue ----------------
def _headers() -> dict:
    if not has_fal_key():
        raise RuntimeError("Add your fal.ai key on the AI story video tab first.")
    return {"Authorization": f"Key {fal_key()}", "Content-Type": "application/json"}


def _error_text(r) -> str:
    try:
        j = r.json()
        d = j.get("detail") or j.get("error") or j
        return str(d)[:400]
    except Exception:
        return r.text[:400]


def run_model(model: str, args: dict, timeout: int = 900) -> dict:
    """Send a job to fal.ai, wait for it, return the result."""
    import requests

    r = requests.post(QUEUE + model, json=args, headers=_headers(), timeout=120)
    if r.status_code == 401 or r.status_code == 403:
        raise RuntimeError("fal.ai didn't accept your key. Check it on the AI story video tab.")
    if r.status_code == 402 or "balance" in r.text.lower():
        raise RuntimeError("Your fal.ai account is out of credits. Add credits at fal.ai/dashboard/billing.")
    if r.status_code >= 400:
        raise RuntimeError(f"fal.ai said: {_error_text(r)}")
    job = r.json()
    status_url = job.get("status_url") or f"{QUEUE}{model}/requests/{job['request_id']}/status"
    result_url = job.get("response_url") or f"{QUEUE}{model}/requests/{job['request_id']}"
    start = time.time()
    while time.time() - start < timeout:
        s = requests.get(status_url, headers=_headers(), timeout=60)
        state = (s.json() or {}).get("status", "") if s.ok else ""
        if state == "COMPLETED":
            break
        if state in ("FAILED", "ERROR", "CANCELLED"):
            raise RuntimeError(f"fal.ai job failed: {_error_text(s)}")
        time.sleep(4)
    else:
        raise RuntimeError("fal.ai took too long (over 15 minutes) on one scene.")
    res = requests.get(result_url, headers=_headers(), timeout=120)
    if res.status_code >= 400:
        raise RuntimeError(f"fal.ai said: {_error_text(res)}")
    return res.json()


def _data_uri(picture: Path) -> str:
    """Shrink a character picture and turn it into text fal.ai accepts."""
    small = WORK_DIR / f"ref-{picture.stem}.jpg"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(picture),
                    "-vf", "scale='min(1024,iw)':-2", "-q:v", "3", str(small)], check=True)
    return "data:image/jpeg;base64," + base64.b64encode(small.read_bytes()).decode()


def _download(url: str, out: Path) -> Path:
    import requests

    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(out, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    return out


# ---------------- one scene ----------------
def make_scene(i: int, visual: str, characters: list[tuple[str, str, Path]], seconds: float,
               style: str, name: str, say: Callable[[str], None]) -> tuple[Path | None, Path | None]:
    """Returns (video clip, first-frame picture). Either can be None if that step failed."""
    refs = [c for c in characters if c[2] and Path(c[2]).exists()]
    who = "; ".join(f"{n} (reference image {k + 1}): {d}" for k, (n, d, _p) in enumerate(refs))
    still_prompt = (f"A vertical 9:16 cinematic film still. {visual} "
                    f"Style: {style or 'realistic, cinematic lighting'}. "
                    + (f"The characters must look exactly like their reference images: {who}. " if refs else "")
                    + "No text, captions or watermarks.")
    frame_path = None
    try:
        args = {"prompt": still_prompt, "aspect_ratio": "9:16", "resolution": "1K",
                "output_format": "jpeg", "num_images": 1}
        if refs:
            args["image_urls"] = [_data_uri(p) for _n, _d, p in refs[:4]]
        img = run_model(IMAGE_MODEL, args)
        frame_url = img["images"][0]["url"]
        frame_path = _download(frame_url, WORK_DIR / f"{name}-scene{i:02d}.jpg")
    except Exception as e:
        say(f"⚠️ Scene {i}: couldn't draw the picture ({e}).")
        return None, None

    dur = str(int(min(15, max(3, math.ceil(seconds)))))
    try:
        vid = run_model(VIDEO_MODEL, {
            "image_url": frame_url,
            "prompt": f"{visual} Natural, lively movement and expressions; the characters interact. "
                      "Smooth cinematic camera.",
            "duration": dur, "generate_audio": False})
        clip = _download(vid["video"]["url"], WORK_DIR / f"{name}-scene{i:02d}.mp4")
        say(f"🎬 Scene {i} is ready.")
        return clip, frame_path
    except Exception as e:
        say(f"⚠️ Scene {i}: couldn't animate it ({e}). Using the still picture instead.")
        return None, frame_path


def make_scenes(scenes: list[dict], style: str, name: str,
                say: Callable[[str], None]) -> list[tuple[Path | None, Path | None]]:
    """scenes: [{visual, seconds, characters: [(name, description, picture)]}].
    Runs 2 scenes at a time (fal.ai's starting limit)."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(make_scene, i, sc["visual"], sc["characters"], sc["seconds"], style, name, say)
                for i, sc in enumerate(scenes, 1)]
        return [j.result() for j in jobs]
