"""The in-app AI helper. You chat with Claude and it can change your settings,
series and characters, and make sample videos for you."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable

import anthropic

from . import captions, render, settings, story
from .config import CLAUDE_MODEL, claude_client, OUTPUT_DIR, WORK_DIR, list_backgrounds

SYSTEM = """You are the built-in assistant of Clip Factory, an app that makes TikTok / Instagram
Reels videos: clips from YouTube/Twitch videos, and AI story series with recurring characters.
The user is a beginner creator growing a clips + AI stories account to make money.

You can clip a video from a link, run the auto-clipper on their watchlist of streamers, add
streamers to that watchlist, and change the app using your tools: settings (caption style, @handle, zoom,
story length), story series (create, rename, vibe, voice), the characters in a series
(add, edit, delete), and you can make sample videos so they can see changes.
Look at the current state with get_overview before changing things.

Rules:
- Do what they ask, then say in one or two plain sentences what you changed.
- Making a story part or a sample costs a few cents of Claude usage; a caption preview is free.
  Make a sample when they ask to see something, not on every change.
- Character pictures are uploaded on the "AI story video" tab; you can't upload them. Tell them
  where to do it if they ask.
- You can't browse YouTube to discover videos yourself. To find popular videos, add streamers
  to the watchlist and run the auto-clipper, or ask the user for a link.
- You can't change the app's code. If they want a new feature, say so and suggest they ask
  Claude in their project chat.
- Give short, practical growth advice when asked (hooks, posting 3-5x a day, videos over
  60 seconds for TikTok Creator Rewards, recurring characters, cliffhangers).
"""


def _tool(name: str, description: str, props: dict, required: list[str] | None = None) -> dict:
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": props, "required": required or [],
                             "additionalProperties": False}}


S = {"type": "string"}
VOICE_HELP = "Narrator voice, one of: " + ", ".join(story.VOICES)

TOOLS = [
    _tool("get_overview", "Current settings, all series with their characters, and how many parts exist.", {}),
    _tool("update_settings", "Change app settings. Only pass what should change.", {
        "handle": {**S, "description": "@handle shown small at the bottom of clips ('' to hide)"},
        "highlight": {"type": "string", "enum": list(settings.COLORS),
                      "description": "colour of the word being spoken"},
        "caption_size": {"type": "integer", "description": "caption font size, 70-170 (default 120)"},
        "words_per_caption": {"type": "integer", "description": "words on screen at once, 1-5"},
        "zoom": {"type": "boolean", "description": "slow zoom on character pictures"},
        "story_seconds": {"type": "integer", "description": "default story length in seconds, 20-180"},
    }),
    _tool("create_series", "Create a new story series (add characters with set_character after).", {
        "name": S, "vibe": {**S, "description": "genre / vibe"},
        "voice": {**S, "description": VOICE_HELP}}, ["name", "vibe"]),
    _tool("update_series", "Rename a series or change its vibe or narrator voice.", {
        "series": S, "new_name": S, "vibe": S, "voice": {**S, "description": VOICE_HELP}}, ["series"]),
    _tool("set_character", "Add a character to a series, or edit an existing one's description or name.", {
        "series": S, "name": S, "description": {**S, "description": "who they are, looks, how they act"},
        "new_name": S}, ["series", "name"]),
    _tool("remove_character", "Delete a character from a series.", {"series": S, "name": S},
          ["series", "name"]),
    _tool("remove_last_part", "Forget the most recent part of a series (so it can be remade).",
          {"series": S}, ["series"]),
    _tool("preview_captions", "Free: make a 5-second video showing the current caption style "
          "with some sample text read aloud.", {"text": S}, ["text"]),
    _tool("make_sample_story", "Make a short sample story video (not saved as a part) to "
          "preview a series' style, voice and pictures.", {
              "series": S, "idea": S, "seconds": {"type": "integer", "description": "15-40"}},
          ["series"]),
    _tool("clip_video", "Download a YouTube/Twitch video by link and cut its best moments into "
          "vertical clips (takes a few minutes; costs a few cents).", {
              "url": S, "what_is_it": {**S, "description": "short description, e.g. 'Kai Cenat GTA 6 reaction'"},
              "clips": {"type": "integer", "description": "how many clips, 1-10 (default 5)"},
              "start": {**S, "description": "optional, only from this time, e.g. 1:20:00"},
              "end": {**S, "description": "optional, only to this time"}}, ["url"]),
    _tool("run_auto_clip", "Run the auto-clipper over the watchlist: finds the most popular recent "
          "videos/clips of the saved streamers and clips them into the review queue.", {}),
    _tool("add_to_watchlist", "Add a streamer/channel to the auto-clip watchlist.", {
        "creator": S, "url": {**S, "description": "YouTube channel or Twitch channel link"},
        "niche": S}, ["creator", "url"]),
    _tool("make_next_part", "Make the real next part of a series (saved in the series' story).", {
        "series": S, "idea": S, "seconds": {"type": "integer"}}, ["series"]),
]


def _find(name: str) -> story.Series:
    for s in story.list_series():
        if s.name.lower() == (name or "").strip().lower():
            return s
    raise ValueError(f"No series called '{name}'. Existing: {[s.name for s in story.list_series()]}")


def _voice(v: str | None) -> str | None:
    if not v:
        return None
    for label, vid in story.VOICES.items():
        if v.lower() in (label.lower(), vid.lower()) or label.lower().startswith(v.lower()):
            return vid
    return None


def _overview() -> dict:
    return {
        "settings": settings.load(),
        "backgrounds": [p.name for p in list_backgrounds()],
        "series": [{
            "name": s.name, "vibe": s.style,
            "voice": next((k for k, v in story.VOICES.items() if v == s.voice), s.voice),
            "characters": [{"name": c["name"], "description": c["description"],
                            "has_picture": bool(c.get("picture"))} for c in s.cast]
            or s.characters,
            "parts_made": len(s.parts),
            "last_part": s.parts[-1][:300] if s.parts else None,
        } for s in story.list_series()],
    }


def run_tool(name: str, args: dict, videos: list[Path], say: Callable[[str], None]) -> str:
    st = settings.load()
    if name == "get_overview":
        return json.dumps(_overview())
    if name == "update_settings":
        return "Saved: " + json.dumps(settings.save(**args))
    if name == "create_series":
        s = story.Series(args["name"].strip(), style=args.get("vibe", ""),
                         voice=_voice(args.get("voice")) or "en-US-GuyNeural")
        s.save()
        return f"Created series '{s.name}'."
    if name == "update_series":
        s = _find(args["series"])
        old_file = s.file
        if args.get("vibe"):
            s.style = args["vibe"]
        if args.get("voice"):
            s.voice = _voice(args["voice"]) or s.voice
        if args.get("new_name"):
            s.name = args["new_name"].strip()
            old_file.unlink(missing_ok=True)
        s.save()
        return "Updated: " + json.dumps({"name": s.name, "vibe": s.style, "voice": s.voice})
    if name == "set_character":
        s = _find(args["series"])
        c = s.set_character(args["name"], args.get("description"), None, args.get("new_name"))
        s.save()
        return f"Saved character {c['name']}: {c['description']}"
    if name == "remove_character":
        s = _find(args["series"])
        ok = s.remove_character(args["name"])
        s.save()
        return "Removed." if ok else "No character with that name."
    if name == "remove_last_part":
        s = _find(args["series"])
        if s.parts:
            s.parts.pop()
            s.save()
            return f"Removed the last part. {len(s.parts)} part(s) left."
        return "That series has no parts yet."
    if name == "preview_captions":
        say("Making a caption preview...")
        stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
        mp3 = WORK_DIR / f"preview-{stamp}.mp3"
        words = story.speak(args["text"][:300], "en-US-GuyNeural", mp3)
        dur, _ = render.probe(mp3)
        ass = captions.build_ass(words, WORK_DIR / f"preview-{stamp}.ass", dur, hook="CAPTION PREVIEW",
                                 caption_y=1000, highlight=st["highlight"], corner_tag=st["handle"],
                                 font_size=st["caption_size"], max_words=st["words_per_caption"])
        bgs = list_backgrounds()
        v = render.render_story(mp3, OUTPUT_DIR / "samples" / f"preview-{stamp}.mp4", ass,
                                bgs[0] if bgs else None)
        videos.append(v)
        return f"Made preview video {v.name} (shown to the user)."
    if name == "clip_video":
        from . import clipper, download

        path = download.download(args["url"], args.get("start", ""), args.get("end", ""), say)
        layout = st.get("auto_layout", "blur")
        bgs = list_backgrounds()
        res = clipper.make_clips(path, args.get("what_is_it") or path.stem,
                                 n_clips=max(1, min(10, int(args.get("clips") or 5))),
                                 layout=layout if (layout != "split" or bgs) else "blur",
                                 background=bgs[0] if bgs else None, highlight_color=st["highlight"],
                                 watermark=st["handle"], progress=say)
        videos.extend(r.video for r in res)
        return "Made clips: " + json.dumps([{"file": r.video.name, "hook": r.hook} for r in res])
    if name == "run_auto_clip":
        from . import autoclip

        made = autoclip.run(say)
        videos.extend(made[:6])
        return f"Auto-clip made {len(made)} clip(s); they're in the review queue on the Auto-clip tab."
    if name == "add_to_watchlist":
        from . import autoclip

        if autoclip.source_kind(args["url"]) == "other":
            return "Error: that isn't a YouTube or Twitch channel link."
        w = list(st.get("watchlist") or [])
        w.append({"creator": args["creator"], "url": args["url"], "niche": args.get("niche") or "streamer clips"})
        settings.save(watchlist=w)
        return f"Added {args['creator']} to the watchlist."
    if name in ("make_sample_story", "make_next_part"):
        s = _find(args["series"])
        sample = name == "make_sample_story"
        secs = args.get("seconds") or (25 if sample else st["story_seconds"])
        bgs = list_backgrounds()
        v, _post, story_obj = story.make_story_video(
            s, args.get("idea", ""), int(secs), bgs[0] if bgs else None, None, st["highlight"],
            say, sample=sample)
        videos.append(v)
        return f"Made {v.name}: '{story_obj.title}', hook '{story_obj.hook}' (shown to the user)."
    return f"Unknown tool {name}"


def chat(history: list, user_text: str, say: Callable[[str], None] | None = None) -> tuple[str, list[Path]]:
    """Send one message. `history` (API-format messages) is updated in place.
    Returns (reply text, videos made)."""
    say = say or (lambda _m: None)
    client = claude_client()
    history.append({"role": "user", "content": user_text})
    videos: list[Path] = []
    for _ in range(12):
        resp = client.beta.messages.create(
            model=CLAUDE_MODEL, max_tokens=8000, system=SYSTEM, tools=TOOLS,
            messages=history, output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        history.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason == "refusal":
            return "Sorry, I can't help with that one.", videos
        if resp.stop_reason != "tool_use":
            text = "".join(b.text for b in resp.content if b.type == "text").strip()
            return text or "Done.", videos
        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            say(f"Working: {block.name.replace('_', ' ')}...")
            try:
                out = run_tool(block.name, dict(block.input or {}), videos, say)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": out})
            except Exception as e:  # tell Claude what went wrong so it can explain
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": f"Error: {e}", "is_error": True})
        history.append({"role": "user", "content": results})
    return "I stopped after a lot of steps. Tell me what to do next.", videos
