"""Speech-to-text with word timings (runs on your own computer, free)."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, asdict
from functools import lru_cache
from pathlib import Path
from typing import Callable

from .config import WORK_DIR, ffmpeg_exe


@dataclass
class Word:
    start: float
    end: float
    text: str


@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list[Word]

    def to_dict(self):
        return asdict(self)


def _has(module: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _prepare_imports():
    """faster-whisper imports 'av' at startup, but we hand it raw audio so it never
    uses it. Some Macs can't install 'av', so stand in an empty module."""
    import sys
    import types

    if "av" not in sys.modules and not _has("av"):
        sys.modules["av"] = types.ModuleType("av")


def _load_wav(path: Path):
    import wave

    import numpy as np

    with wave.open(str(path)) as f:
        data = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


def _devices() -> list[str]:
    """Fastest first: Apple's GPU (newer ctranslate2), Nvidia GPU, then CPU."""
    import platform

    out = []
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        out.append("mps")
    out += ["auto", "cpu"]
    return out


@lru_cache(maxsize=4)
def _model(size: str, device: str):
    _prepare_imports()
    import os

    from faster_whisper import WhisperModel

    kw = {"cpu_threads": os.cpu_count() or 4} if device in ("cpu", "auto") else {}
    return WhisperModel(size, device=device, compute_type="int8" if device != "mps" else "default", **kw)


def extract_audio(video: Path, out: Path | None = None) -> Path:
    out = out or WORK_DIR / (video.stem + ".wav")
    subprocess.run(
        [ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(video),
         "-vn", "-ac", "1", "-ar", "16000", str(out)],
        check=True,
    )
    return out


def transcribe(
    media: Path,
    model_size: str = "base",
    progress: Callable[[str], None] | None = None,
) -> list[Segment]:
    """Transcribe a video or audio file. model_size: tiny / base / small / medium.
    Bigger = more accurate but slower. 'base' is a good start on a laptop."""
    say = progress or (lambda _m: None)
    import time

    def tell(msg: str):
        print(msg, flush=True)  # also show it in Terminal
        say(msg)

    tell(f"Loading speech model ({model_size}), first time downloads it...")
    audio = extract_audio(media)  # always 16 kHz mono wav
    wav = _load_wav(audio)
    total = len(wav) / 16000
    last_err: Exception | None = None
    for device in _devices():
        try:
            model = _model(model_size, device)
        except Exception as e:
            last_err = e
            continue
        tell(f"Transcribing {total / 60:.0f} min of speech"
             f"{' on the Mac GPU' if device == 'mps' else ''}... (long videos take a few minutes)")
        t0, shown = time.time(), -10
        try:
            # vad_filter skips silence; it needs the optional onnxruntime package
            segs_iter, info = model.transcribe(wav, word_timestamps=True,
                                               vad_filter=_has("onnxruntime"))
            segments: list[Segment] = []
            for s in segs_iter:
                words = [Word(w.start, w.end, w.word.strip()) for w in (s.words or []) if w.word.strip()]
                segments.append(Segment(s.start, s.end, s.text.strip(), words))
                pct = min(100, int(s.end / (info.duration or total or 1) * 100))
                if pct >= shown + 10:  # update every 10%
                    shown = pct
                    spent = time.time() - t0
                    left = spent / max(pct, 1) * (100 - pct)
                    tell(f"Transcribing speech... {pct}% (about {max(1, round(left / 60))} min left)")
            tell("Transcribing speech... 100%")
            return segments
        except Exception as e:
            last_err = e
            if device == "cpu":
                raise
            tell("That speed-up didn't work on this computer, trying the normal way...")
    raise RuntimeError(f"Couldn't load the speech model: {last_err}")


def words_between(segments: list[Segment], start: float, end: float) -> list[Word]:
    """All words inside [start, end], with times shifted so the clip starts at 0."""
    out = []
    for s in segments:
        for w in s.words:
            if w.end > start and w.start < end:
                out.append(Word(max(0.0, w.start - start), min(end, w.end) - start, w.text))
    return out


def transcript_text(segments: list[Segment]) -> str:
    """Timestamped transcript for Claude: '[123.4-127.9] text'."""
    return "\n".join(f"[{s.start:.1f}-{s.end:.1f}] {s.text}" for s in segments)
