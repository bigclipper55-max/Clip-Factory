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

from . import captions, llm, render, settings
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
    characters: str = ""       # old free-text character list (still read)
    style: str = ""
    voice: str = "en-US-GuyNeural"
    image: str = ""            # old single-picture field (still read)
    parts: list[str] = field(default_factory=list)  # short memory of each part
    images: list[str] = field(default_factory=list)  # old picture list (still read)
    cast: list[dict] = field(default_factory=list)   # [{name, description, picture}]

    # ---- characters ----
    def get_character(self, name: str) -> dict | None:
        return next((c for c in self.cast if c["name"].lower() == name.strip().lower()), None)

    def set_character(self, name: str, description: str | None = None, picture: str | None = None,
                      new_name: str | None = None) -> dict:
        c = self.get_character(name)
        if c is None:
            c = {"name": name.strip(), "description": "", "picture": ""}
            self.cast.append(c)
        if description is not None:
            c["description"] = description.strip()
        if picture is not None:
            c["picture"] = picture
        if new_name:
            c["name"] = new_name.strip()
        return c

    def remove_character(self, name: str) -> bool:
        before = len(self.cast)
        self.cast = [c for c in self.cast if c["name"].lower() != name.strip().lower()]
        return len(self.cast) < before

    @property
    def characters_text(self) -> str:
        if self.cast:
            return "\n".join(f"{c['name']}: {c['description']}" for c in self.cast)
        return self.characters

    @property
    def pictures(self) -> list[Path]:
        if self.cast:
            paths = [c.get("picture", "") for c in self.cast]
        else:
            paths = self.images or ([self.image] if self.image else [])
        return [Path(p) for p in paths if p and Path(p).exists()]

    def picture_for(self, focus: str) -> list[Path]:
        """Pictures to show for one scene: the character it's about, or two of them."""
        f = (focus or "").lower()
        with_pics = [c for c in self.cast if c.get("picture") and Path(c["picture"]).exists()]
        if with_pics:
            named = [Path(c["picture"]) for c in with_pics if c["name"].lower() in f]
            if named:
                return named[:2]
            return [Path(c["picture"]) for c in with_pics][:2]
        return self.pictures[:2]

    @property
    def file(self) -> Path:
        return SERIES_DIR / (re.sub(r"[^A-Za-z0-9]+", "-", self.name).strip("-").lower() + ".json")

    def save(self):
        self.file.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


def list_series() -> list[Series]:
    out = []
    for f in sorted(SERIES_DIR.glob("*.json")):
        try:
            ser = Series(**json.loads(f.read_text(encoding="utf-8")))
            for c in ser.cast:  # pictures moved by an update: look next to the series file
                if c.get("picture") and not Path(c["picture"]).exists():
                    moved = SERIES_DIR / Path(c["picture"]).name
                    if moved.exists():
                        c["picture"] = str(moved)
            out.append(ser)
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


def scene_shots(series: Series, story: llm.Story, words: list[Word], dur: float):
    """Work out when each scene starts in the voice-over and which picture to show."""
    counts = [len(sc.narration.split()) for sc in story.scenes]
    total = sum(counts) + len(story.cliffhanger.split())
    shots, idx = [], 0
    starts = []
    for c in counts:
        # map word position in the script onto the spoken words (they can differ slightly)
        k = min(len(words) - 1, round(idx / max(1, total) * len(words))) if words else 0
        starts.append(words[k].start if words else dur * idx / max(1, total))
        idx += c
    starts[0] = 0.0
    for i, sc in enumerate(story.scenes):
        end = starts[i + 1] if i + 1 < len(starts) else dur + 0.3
        shots.append((starts[i], end, series.picture_for(sc.focus)))
    return shots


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
    sample: bool = False,
) -> tuple[Path, Path, llm.Story]:
    """Make the next part. sample=True makes a short test video that is NOT saved
    as a part of the series."""
    say = progress or (lambda _m: None)
    part = len(series.parts) + 1
    say(f"Claude is writing {'a sample' if sample else f'part {part}'} of '{series.name}'...")
    story = llm.write_story(series.name, series.characters_text, series.style, series.parts,
                            part, idea, target_seconds)

    narration = " ".join(s.narration.strip() for s in story.scenes) + " " + story.cliffhanger.strip()
    name = (f"{datetime.now():%Y%m%d-%H%M%S}-{re.sub(r'[^a-z0-9]+', '-', series.name.lower()).strip('-')}"
            + ("-sample" if sample else f"-part{part}"))
    mp3 = WORK_DIR / f"{name}.mp3"
    say("Recording the AI voice-over...")
    words = speak(narration, series.voice, mp3)
    dur, _ = render.probe(mp3)

    st = settings.load()
    ass = captions.build_ass(words, WORK_DIR / f"{name}.ass", dur, hook=story.hook, hook_seconds=3.5,
                             caption_y=1620 if series.pictures else 1000, highlight=highlight_color,
                             corner_tag=f"PART {part}" if not sample else "SAMPLE",
                             font_size=st["caption_size"], max_words=st["words_per_caption"])
    say("Rendering the video...")
    out_dir = OUTPUT_DIR / ("samples" if sample else "stories")
    shots = scene_shots(series, story, words, dur) if series.pictures else None
    video = render.render_story(mp3, out_dir / f"{name}.mp4", ass, background,
                                series.pictures, music, shots=shots, zoom=st["zoom"])
    tags = " ".join("#" + h.lstrip("#").replace(" ", "") for h in story.hashtags)
    post = out_dir / f"{name}.txt"
    post.write_text(
        f"{story.caption}\n\n{tags}\n\n---\nTitle: {story.title}\nHook: {story.hook}\n\nScript:\n{narration}\n",
        encoding="utf-8")

    if not sample:
        series.parts.append(f"{story.title}: {llm.summarize_part(story)}")
        series.save()
    say(f"Done! Saved {video.name}")
    return video, post, story
