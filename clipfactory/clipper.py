"""The clip pipeline: video -> transcript -> best moments -> vertical clips + post text."""
from __future__ import annotations

import json
import re
import wave
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np

from . import captions, llm, render, settings, transcribe
from .config import OUTPUT_DIR, WORK_DIR, has_claude_key


@dataclass
class ClipResult:
    video: Path
    post_file: Path
    hook: str
    caption: str
    hashtags: list[str]
    start: float
    end: float
    why: str = ""


def slug(text: str, n: int = 40) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return s[:n] or "clip"


def loud_moments(video: Path, n: int, length: int) -> list[tuple[float, float]]:
    """Backup highlight finder when there's no Claude key: the loudest moments
    (screams, hype, laughing) usually are the best ones."""
    wav = transcribe.extract_audio(video, WORK_DIR / "loud.wav")
    with wave.open(str(wav)) as f:
        rate = f.getframerate()
        data = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32)
    if data.size == 0:
        return [(0, length)]
    per_sec = data[: len(data) // rate * rate].reshape(-1, rate)
    rms = np.sqrt((per_sec ** 2).mean(axis=1))
    window = np.convolve(rms, np.ones(5) / 5, mode="same")
    taken = np.zeros_like(window, dtype=bool)
    picks = []
    for idx in np.argsort(window)[::-1]:
        if len(picks) >= n:
            break
        start = max(0, int(idx) - int(length * 0.6))  # build-up before, payoff after
        end = min(len(window), start + length)
        if taken[start:end].any():
            continue
        taken[start:end] = True
        picks.append((float(start), float(end)))
    return sorted(picks)


def _post_text(hook: str, caption: str, hashtags: list[str]) -> str:
    tags = " ".join("#" + h.lstrip("#").replace(" ", "") for h in hashtags)
    return f"{caption}\n\n{tags}\n\n---\nOn-screen hook: {hook}\n"


def make_clips(
    source: Path,
    title: str,
    n_clips: int = 3,
    min_len: int = 20,
    max_len: int = 60,
    layout: str = "blur",
    background: Path | None = None,
    niche: str = "streamer clips",
    whisper_size: str = "base",
    highlight_color: str = "yellow",
    watermark: str = "",
    cam_corner: str = "top-left",
    cam_size: float = 0.3,
    manual: list[tuple[float, float]] | None = None,
    out_dir: Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> list[ClipResult]:
    """Turn one long video into several ready-to-post vertical clips.
    manual: optional list of (start, end) seconds if you want to choose the moments yourself."""
    say = progress or (lambda _m: None)
    segments = transcribe.transcribe(source, whisper_size, say)
    full = transcribe.transcript_text(segments)

    # 1. choose moments
    plans: list[llm.Highlight] = []
    if manual:
        for s, e in manual:
            words = transcribe.words_between(segments, s, e)
            text = " ".join(w.text for w in words)
            if has_claude_key() and text:
                say("Claude is writing the hook and caption...")
                h = llm.write_post_for_clip(text, title, niche)
                h.start, h.end = s, e
            else:
                h = llm.Highlight(start=s, end=e, hook="WAIT FOR IT", title=title, caption=title,
                                  hashtags=["fyp", "viral", "clips"], why="Chosen by you", score=0)
            plans.append(h)
    elif has_claude_key() and segments:
        say("Claude is watching the transcript for the best moments...")
        plans = llm.pick_highlights(full, title, n_clips, min_len, max_len, niche)
    else:
        say("No Claude key (or no speech found): picking the loudest moments instead...")
        for s, e in loud_moments(source, n_clips, max(min_len, min(max_len, 30))):
            plans.append(llm.Highlight(start=s, end=e, hook="WAIT FOR IT...", title=title,
                                       caption=f"{title} 😳", hashtags=["fyp", "viral", "clips", "funny"],
                                       why="Loudest moment", score=0))

    # 2. render each clip
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out_dir = out_dir or OUTPUT_DIR / f"{stamp}-{slug(title, 30)}"
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for i, h in enumerate(plans, 1):
        say(f"Rendering clip {i} of {len(plans)}...")
        start, end = max(0.0, h.start), max(h.start + 1, h.end)
        words = transcribe.words_between(segments, start, end)
        name = f"{i:02d}-{slug(h.hook or h.title)}"
        n = 2
        while (out_dir / f"{name}.mp4").exists():
            name = f"{i:02d}-{slug(h.hook or h.title)}-{n}"
            n += 1
        ass = captions.build_ass(
            words, WORK_DIR / f"{name}.ass", end - start, hook=h.hook,
            caption_y=render.CAPTION_Y.get(layout, 1300), highlight=highlight_color,
            hook_y=120 if layout in ("split", "stream") else 260,
            corner_tag=watermark,
            font_size=settings.load()["caption_size"],
            max_words=settings.load()["words_per_caption"],
        )
        video = render.render_clip(source, start, end, out_dir / f"{name}.mp4", ass, layout,
                                   background, cam_corner, cam_size)
        post = out_dir / f"{name}.txt"
        post.write_text(_post_text(h.hook, h.caption, h.hashtags), encoding="utf-8")
        results.append(ClipResult(video, post, h.hook, h.caption, h.hashtags, start, end, h.why))

    (out_dir / "clips.json").write_text(json.dumps(
        [{"video": r.video.name, "hook": r.hook, "caption": r.caption, "hashtags": r.hashtags,
          "start": r.start, "end": r.end, "why": r.why} for r in results], indent=2), encoding="utf-8")
    say(f"Done! {len(results)} clips saved in {out_dir}")
    return results
