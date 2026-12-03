"""Builds TikTok-style captions (big bold words, current word highlighted) and the
on-screen hook as an .ass subtitle file that ffmpeg burns into the video."""
from __future__ import annotations

from pathlib import Path

from .config import WIDTH, HEIGHT
from .transcribe import Word

FONT = "Anton"

# ASS colours are &HAABBGGRR
WHITE = "&H00FFFFFF"
YELLOW = "&H0000E5FF"
GREEN = "&H0000FF7F"
BLACK = "&H00000000"

HIGHLIGHTS = {"yellow": YELLOW, "green": GREEN, "white": WHITE}


def _ts(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _clean(text: str) -> str:
    return text.replace("{", "(").replace("}", ")").replace("\\", "").replace("\n", " ").strip()


def _header(font_size: int, hook_size: int) -> str:
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{FONT},{font_size},{WHITE},{WHITE},{BLACK},&H80000000,0,0,0,0,100,100,2,0,1,9,4,5,60,60,0,1
Style: Hook,{FONT},{hook_size},{BLACK},{BLACK},{WHITE},{WHITE},0,0,0,0,100,100,1,0,3,18,0,8,90,90,0,1
Style: Tag,{FONT},44,{WHITE},{WHITE},{BLACK},&H80000000,0,0,0,0,100,100,1,0,1,5,2,2,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def group_words(words: list[Word], max_words: int = 3, max_chars: int = 18) -> list[list[Word]]:
    """Split words into short on-screen chunks (2-3 words each)."""
    groups: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        too_long = sum(len(x.text) + 1 for x in cur) + len(w.text) > max_chars
        gap = cur and w.start - cur[-1].end > 0.6
        ends_sentence = cur and cur[-1].text[-1:] in ".?!,"
        if cur and (len(cur) >= max_words or too_long or gap or ends_sentence):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


def build_ass(
    words: list[Word],
    out: Path,
    duration: float,
    hook: str = "",
    hook_seconds: float | None = None,
    caption_y: int = 1250,
    highlight: str = "yellow",
    font_size: int = 120,
    hook_y: int = 260,
    corner_tag: str = "",
    max_words: int = 3,
) -> Path:
    """Write an .ass file.
    - words: word timings relative to the clip start
    - hook: big text in a white box at the top
    - hook_seconds: how long to show the hook (None = whole video)
    - caption_y: vertical centre of the captions in a 1080x1920 frame
    - corner_tag: small text at the bottom (e.g. "Part 3" or "@yourname")"""
    hl = HIGHLIGHTS.get(highlight, YELLOW)
    lines = [_header(font_size, 96)]

    if hook:
        end = duration if hook_seconds is None else min(duration, hook_seconds)
        txt = _clean(hook).upper()
        # wrap long hooks into two lines
        parts = txt.split()
        if len(txt) > 22 and len(parts) > 2:
            mid = len(parts) // 2
            txt = " ".join(parts[:mid]) + "\\N" + " ".join(parts[mid:])
        lines.append(
            f"Dialogue: 2,{_ts(0)},{_ts(end)},Hook,,0,0,0,,"
            f"{{\\an8\\pos({WIDTH//2},{hook_y})\\fad(0,200)}}{txt}"
        )

    if corner_tag:
        lines.append(
            f"Dialogue: 1,{_ts(0)},{_ts(duration)},Tag,,0,0,0,,"
            f"{{\\an2\\pos({WIDTH//2},{HEIGHT-120})}}{_clean(corner_tag)}"
        )

    for group in group_words(words, max_words=max_words, max_chars=6 * max_words):
        g_start = group[0].start
        g_end = group[-1].end
        for i, w in enumerate(group):
            # each word gets its own event so the current word lights up
            seg_start = w.start if i else g_start
            seg_end = group[i + 1].start if i + 1 < len(group) else g_end + 0.15
            if seg_end <= seg_start:
                continue
            pieces = []
            for j, other in enumerate(group):
                t = _clean(other.text).upper()
                if j == i:
                    pieces.append(f"{{\\c{hl}\\fscx112\\fscy112}}{t}{{\\c{WHITE}\\fscx100\\fscy100}}")
                else:
                    pieces.append(t)
            pop = "\\t(0,80,\\fscx105\\fscy105)\\t(80,160,\\fscx100\\fscy100)" if i == 0 else ""
            lines.append(
                f"Dialogue: 0,{_ts(seg_start)},{_ts(seg_end)},Caption,,0,0,0,,"
                f"{{\\an5\\pos({WIDTH//2},{caption_y}){pop}}}" + " ".join(pieces)
            )

    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
