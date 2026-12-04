"""Shared settings and folder locations."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

# Your stuff lives OUTSIDE the app folder so app updates never touch it:
# API key, series, characters, settings, backgrounds and finished videos.
DATA_DIR = Path(os.getenv("CLIPFACTORY_DATA") or (Path.home() / "ClipFactoryData"))
DATA_DIR.mkdir(exist_ok=True)

OUTPUT_DIR = DATA_DIR / "output"            # finished, ready-to-post videos land here
DOWNLOADS_DIR = DATA_DIR / "downloads"      # raw videos pulled from YouTube / Twitch
BACKGROUNDS_DIR = DATA_DIR / "backgrounds"  # gameplay loops for split-screen + stories
SERIES_DIR = DATA_DIR / "series"            # saved AI story series and character pictures
WORK_DIR = ROOT / ".work"                   # temp files (kept in the app folder for ffmpeg)
ENV_FILE = DATA_DIR / ".env"                # your Claude API key


def _migrate_old_layout():
    """Older versions kept everything inside the app folder. Copy it over once."""
    import shutil

    for name in ("series", "backgrounds", "output", "downloads"):
        old, new = ROOT / name, DATA_DIR / name
        if old.is_dir() and any(p.name != "README.txt" for p in old.iterdir()) and not new.exists():
            shutil.copytree(old, new)
    for name, new in ((".env", ENV_FILE), ("settings.json", DATA_DIR / "settings.json")):
        old = ROOT / name
        if old.exists() and not new.exists():
            shutil.copy2(old, new)


_migrate_old_layout()
load_dotenv(ROOT / ".env")  # older location, if present
load_dotenv(ENV_FILE, override=True)  # the key you pasted in the app always wins

# Only ever use the API key from console.anthropic.com. Other Claude sign-ins that
# might exist on this computer (Claude Code etc.) send a different kind of token
# that the app can't use, so ignore them.
for _var in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "ANTHROPIC_BASE_URL"):
    os.environ.pop(_var, None)

def ensure_dirs():
    """(Re)create the app's folders, e.g. if one was deleted while the app was open."""
    for d in (DATA_DIR, OUTPUT_DIR, DOWNLOADS_DIR, BACKGROUNDS_DIR, SERIES_DIR, WORK_DIR):
        d.mkdir(parents=True, exist_ok=True)


ensure_dirs()

# Claude model used for highlight picking, hooks, captions and story writing.
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")

# Final video size: vertical 9:16, 1080x1920 (what TikTok / Reels / Shorts want)
WIDTH, HEIGHT = 1080, 1920
FPS = 30


def claude_key() -> str:
    return (os.getenv("ANTHROPIC_API_KEY") or "").strip().strip('"').strip("'")


def has_claude_key() -> bool:
    return bool(claude_key())


def save_claude_key(key: str):
    key = "".join(key.split()).strip('"').strip("'")  # remove spaces / line breaks from pasting
    lines = []
    if ENV_FILE.exists():
        lines = [l for l in ENV_FILE.read_text().splitlines() if not l.startswith("ANTHROPIC_API_KEY")]
    lines.append(f"ANTHROPIC_API_KEY={key}")
    ENV_FILE.write_text("\n".join(lines) + "\n")
    os.environ["ANTHROPIC_API_KEY"] = key


def key_problem(key: str) -> str:
    """A friendly warning if the pasted text doesn't look like an API key."""
    key = "".join(key.split())
    if key.startswith("sk-ant-oat"):
        return ("That's a Claude Code sign-in token, not an API key. Get an API key at "
                "console.anthropic.com → API Keys (it starts with sk-ant-api).")
    if not key.startswith("sk-ant-"):
        return ("That doesn't look like a Claude API key. Get one at console.anthropic.com → "
                "API Keys; it starts with sk-ant-api.")
    return ""


def claude_client():
    import anthropic

    return anthropic.Anthropic(api_key=claude_key())


KEY_HELP = ("Your Claude API key didn't work. Make a new one at console.anthropic.com → API Keys "
            "(it starts with sk-ant-api), check you have credit under Billing, then click "
            "'Change API key' in the left sidebar and paste it.")


def ffmpeg_exe() -> str:
    """Return a working ffmpeg. Uses the copy bundled with imageio-ffmpeg so
    beginners don't have to install ffmpeg by hand."""
    import shutil

    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    exe = imageio_ffmpeg.get_ffmpeg_exe()
    _put_on_path(exe)
    return exe


def _put_on_path(exe: str):
    """yt-dlp looks for a program called exactly 'ffmpeg' on the PATH (for partial
    downloads). The bundled one has a long name, so link it as 'ffmpeg' in a
    private folder and add that folder to the PATH."""
    import shutil

    bindir = DATA_DIR / "bin"
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    link = bindir / name
    try:
        bindir.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() and os.path.realpath(link) != os.path.realpath(exe):
            link.unlink()  # old link from before a reinstall
        if not link.exists():
            try:
                link.symlink_to(exe)
            except OSError:
                shutil.copy2(exe, link)
                link.chmod(0o755)
        if str(bindir) not in os.environ.get("PATH", "").split(os.pathsep):
            os.environ["PATH"] = str(bindir) + os.pathsep + os.environ.get("PATH", "")
    except OSError:
        pass


try:  # make sure every tool (yt-dlp too) can find ffmpeg from the start
    ffmpeg_exe()
except Exception:
    pass


def list_backgrounds() -> list[Path]:
    exts = {".mp4", ".mov", ".mkv", ".webm"}
    BACKGROUNDS_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(p for p in BACKGROUNDS_DIR.iterdir() if p.suffix.lower() in exts)
