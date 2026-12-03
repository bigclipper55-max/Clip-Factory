"""Cuts and renders vertical 9:16 videos with ffmpeg."""
from __future__ import annotations

import random
import re
import subprocess
from pathlib import Path

from .config import FPS, HEIGHT, ROOT, WIDTH, ffmpeg_exe

LAYOUTS = {
    "split": "Split-screen: clip on top, gameplay video on the bottom",
    "stream": "Streamer: facecam on top, game on the bottom (from the same video)",
    "blur": "Full clip in the middle with a blurred background",
    "fill": "Zoomed in to fill the whole screen (cuts off the sides)",
}

# where captions sit for each layout (y centre in a 1080x1920 frame)
CAPTION_Y = {"split": 960, "stream": 700, "blur": 1450, "fill": 1300}

CAM_CORNERS = {
    "top-left": ("0", "0"),
    "top-right": ("iw-{w}", "0"),
    "bottom-left": ("0", "ih-{h}"),
    "bottom-right": ("iw-{w}", "ih-{h}"),
}


def probe(path: Path) -> tuple[float, bool]:
    """Return (duration_seconds, has_audio)."""
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path)],
                       capture_output=True, text=True, errors="ignore")
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.?\d*)", r.stderr)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    return dur, "Audio:" in r.stderr


def _rel(p: Path) -> str:
    """Path relative to the app folder, with forward slashes. ffmpeg's subtitle
    filter chokes on Windows drive letters, so we run ffmpeg from ROOT."""
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return p.resolve().as_posix()


def _cover(label_in: str, w: int, h: int, label_out: str) -> str:
    return (f"[{label_in}]scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},setsar=1[{label_out}]")


def _run(cmd: list[str]):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, errors="ignore")
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + r.stderr[-2500:])


def render_clip(
    source: Path,
    start: float,
    end: float,
    out: Path,
    ass: Path | None = None,
    layout: str = "blur",
    background: Path | None = None,
    cam_corner: str = "top-left",
    cam_size: float = 0.3,
) -> Path:
    """Cut source[start:end] into a 1080x1920 vertical video with burned-in captions."""
    dur = max(0.5, end - start)
    _, has_audio = probe(source)
    W, H = WIDTH, HEIGHT

    cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
           "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", _rel(source)]

    if layout == "split" and background is None:
        layout = "blur"  # no gameplay video available, fall back

    if layout == "split":
        bg_dur, _ = probe(background)
        bg_start = random.uniform(0, max(0.0, bg_dur - dur - 1)) if bg_dur > dur + 1 else 0
        cmd += ["-stream_loop", "-1", "-ss", f"{bg_start:.3f}", "-i", _rel(background)]
        half = H // 2
        graph = ";".join([
            _cover("0:v", W, half, "top"),
            _cover("1:v", W, half, "bot"),
            "[top][bot]vstack=inputs=2[base]",
        ])
    elif layout == "stream":
        w_expr = f"iw*{cam_size:.3f}"
        h_expr = f"ih*{cam_size:.3f}"
        x, y = CAM_CORNERS.get(cam_corner, CAM_CORNERS["top-left"])
        x, y = x.format(w=w_expr, h=h_expr), y.format(w=w_expr, h=h_expr)
        cam_h = 700
        graph = ";".join([
            "[0:v]split=2[a][b]",
            f"[a]crop={w_expr}:{h_expr}:{x}:{y}[cam0]",
            _cover("cam0", W, cam_h, "cam"),
            _cover("b", W, H - cam_h, "game"),
            "[cam][game]vstack=inputs=2[base]",
        ])
    elif layout == "fill":
        graph = _cover("0:v", W, H, "base")
    else:  # blur
        graph = ";".join([
            "[0:v]split=2[a][b]",
            f"[a]scale={W//4}:{H//4}:force_original_aspect_ratio=increase,crop={W//4}:{H//4},"
            f"boxblur=10:2,scale={W}:{H},setsar=1,eq=brightness=-0.08[bg]",
            f"[b]scale={W}:-2,setsar=1[fg]",
            "[bg][fg]overlay=(W-w)/2:(H-h)/2[base]",
        ])

    last = "base"
    if ass is not None:
        graph += f";[{last}]subtitles=filename='{_rel(ass)}':fontsdir='fonts'[subbed]"
        last = "subbed"
    graph += f";[{last}]fps={FPS},format=yuv420p[v]"

    if has_audio:
        audio_map = "0:a:0"
    else:
        cmd += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
        audio_map = f"{cmd.count('-i') - 1}:a"  # the silent input is the last one
    cmd += ["-filter_complex", graph, "-map", "[v]", "-map", audio_map]
    cmd += ["-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart", _rel(out)]
    out.parent.mkdir(parents=True, exist_ok=True)
    _run(cmd)
    return out


def render_story(
    audio: Path,
    out: Path,
    ass: Path,
    background: Path | None = None,
    images: list[Path] | None = None,
    music: Path | None = None,
) -> Path:
    """Story video: gameplay (or a moving colour background) + optional character
    picture + narration + captions."""
    dur, _ = probe(audio)
    W, H = WIDTH, HEIGHT
    cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error"]
    idx = 0
    if background is not None:
        bg_dur, _ = probe(background)
        bg_start = random.uniform(0, max(0.0, bg_dur - dur - 1)) if bg_dur > dur + 1 else 0
        cmd += ["-stream_loop", "-1", "-ss", f"{bg_start:.3f}", "-i", _rel(background)]
        graph = _cover("0:v", W, H, "base")
    else:
        cmd += ["-f", "lavfi", "-i",
                f"gradients=s={W}x{H}:c0=0x1d1b4f:c1=0x6a1b4d:x0=0:y0=0:x1={W}:y1={H}:speed=0.02:r={FPS}"]
        graph = "[0:v]setsar=1[base]"
    idx += 1
    v_inputs = idx

    images = images or []
    base = "base"
    if len(images) == 1:
        cmd += ["-loop", "1", "-i", _rel(images[0])]
        graph += (f";[{idx}:v]scale=820:820:force_original_aspect_ratio=decrease,"
                  f"format=rgba[pic];[base][pic]overlay=(W-w)/2:500[base2]")
        base = "base2"
        idx += 1
    elif len(images) >= 2:
        # two characters side by side
        cmd += ["-loop", "1", "-i", _rel(images[0]), "-loop", "1", "-i", _rel(images[1])]
        graph += (f";[{idx}:v]scale=500:720:force_original_aspect_ratio=decrease,format=rgba[p1]"
                  f";[{idx + 1}:v]scale=500:720:force_original_aspect_ratio=decrease,format=rgba[p2]"
                  f";[base][p1]overlay=30:500[b1];[b1][p2]overlay=W-w-30:500[base2]")
        base = "base2"
        idx += 2

    cmd += ["-i", _rel(audio)]
    voice_idx = idx
    idx += 1
    graph += f";[{base}]subtitles=filename='{_rel(ass)}':fontsdir='fonts',fps={FPS},format=yuv420p[v]"

    if music is not None:
        cmd += ["-stream_loop", "-1", "-i", _rel(music)]
        graph += (f";[{idx}:a]volume=0.12[m];[{voice_idx}:a][m]"
                  f"amix=inputs=2:duration=first:dropout_transition=0[a]")
        amap = "[a]"
    else:
        amap = f"{voice_idx}:a"
    _ = v_inputs
    cmd += ["-filter_complex", graph, "-map", "[v]", "-map", amap, "-t", f"{dur + 0.3:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart", _rel(out)]
    out.parent.mkdir(parents=True, exist_ok=True)
    _run(cmd)
    return out
