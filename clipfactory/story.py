"""AI story videos: Claude writes a story part for a recurring series, a free
AI voice reads it, and it's laid over gameplay with big captions."""
from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Callable

import edge_tts

from . import captions, llm, render
from .config import OUTPUT_DIR, SERIES_DIR, WORK_DIR
from .transcribe import Word

# Good free narrator voices (Microsoft Edge voices)
VOICES = {
    "Guy (US, deep male)": "en-US-GuyNeural",
    "Christopher (US, calm male)": "en-US-ChristopherNeural",
    "Andrew (US, warm male)": "en-US-AndrewNeural",
    "Aria (US, female)": "en-US-AriaNeural",
    "Jenny (US, friendly female)": "en-US-JennyNeural",
    "Ryan (UK male)": "en-GB-RyanNeural",
    "Sonia (UK female)": "en-GB-SoniaNeural",
}


@dataclass
class Series:
    name: str
    characters: str
    style: str
    voice: str = "en-US-GuyNeural"
    image: str = ""            # old single-picture field (still read)
    parts: list[str] = field(default_factory=list)  # short memory of each part
    images: list[str] = field(default_factory=list)  # up to 2 character pictures

    @property
    def pictures(self) -> list[Path]:
        paths = self.images or ([self.image] if self.image else [])
        return [Path(p) for p in paths if p and Path(p).exists()][:2]

    @property
    def file(self) -> Path:
        return SERIES_DIR / (re.sub(r"[^A-Za-z0-9]+", "-", self.name).strip("-").lower() + ".json")

    def save(self):
        self.file.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


def list_series() -> list[Series]:
    out = []
    for f in sorted(SERIES_DIR.glob("*.json")):
        try:
            out.append(Series(**json.loads(f.read_text(encoding="utf-8"))))
        except Exception:
            pass
    return out


async def _tts(text: str, voice: str, mp3: Path, rate: str) -> list[Word]:
    proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary", proxy=proxy)
    words: list[Word] = []
    with open(mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                words.append(Word(start, start + chunk["duration"] / 1e7, chunk["text"]))
    return words


def speak(text: str, voice: str, mp3: Path, rate: str = "+8%") -> list[Word]:
    """Text to speech. Returns word timings for the captions."""
    return asyncio.run(_tts(text, voice, mp3, rate))


def make_story_video(
    series: Series,
    idea: str = "",
    target_seconds: int = 60,
    background: Path | None = None,
    music: Path | None = None,
    highlight_color: str = "yellow",
    progress: Callable[[str], None] | None = None,
) -> tuple[Path, Path, llm.Story]:
    say = progress or (lambda _m: None)
    part = len(series.parts) + 1
    say(f"Claude is writing part {part} of '{series.name}'...")
    story = llm.write_story(series.name, series.characters, series.style, series.parts,
                            part, idea, target_seconds)

    narration = " ".join(s.narration.strip() for s in story.scenes) + " " + story.cliffhanger.strip()
    name = f"{datetime.now():%Y%m%d-%H%M}-{re.sub(r'[^a-z0-9]+', '-', series.name.lower()).strip('-')}-part{part}"
    mp3 = WORK_DIR / f"{name}.mp3"
    say("Recording the AI voice-over...")
    words = speak(narration, series.voice, mp3)
    dur, _ = render.probe(mp3)

    ass = captions.build_ass(words, WORK_DIR / f"{name}.ass", dur, hook=story.hook, hook_seconds=3.5,
                             caption_y=1300 if series.pictures else 1000, highlight=highlight_color,
                             corner_tag=f"PART {part}")
    say("Rendering the video...")
    out_dir = OUTPUT_DIR / "stories"
    video = render.render_story(mp3, out_dir / f"{name}.mp4", ass, background,
                                series.pictures, music)
    tags = " ".join("#" + h.lstrip("#").replace(" ", "") for h in story.hashtags)
    post = out_dir / f"{name}.txt"
    post.write_text(
        f"{story.caption}\n\n{tags}\n\n---\nTitle: {story.title}\nHook: {story.hook}\n\nScript:\n{narration}\n",
        encoding="utf-8")

    series.parts.append(f"{story.title}: {llm.summarize_part(story)}")
    series.save()
    say(f"Done! Saved {video.name}")
    return video, post, story
