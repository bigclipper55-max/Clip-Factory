"""Everything that talks to Claude: picking viral moments, writing hooks,
captions, hashtags, and AI story scripts."""
from __future__ import annotations

from typing import TypeVar

import anthropic
from pydantic import BaseModel, Field

from .config import CLAUDE_MODEL, claude_client

T = TypeVar("T", bound=BaseModel)


# ---------- data shapes Claude fills in ----------

class Highlight(BaseModel):
    start: float = Field(description="Clip start in seconds (start right before the action, no slow intro)")
    end: float = Field(description="Clip end in seconds")
    hook: str = Field(description="On-screen hook text, ALL CAPS, max 8 words, shown in the first seconds")
    title: str = Field(description="Short internal name for the clip")
    caption: str = Field(description="Post caption for TikTok/Instagram, 1-2 short lines, curiosity-driven")
    hashtags: list[str] = Field(description="4-6 hashtags without the # sign, mix of broad and niche")
    why: str = Field(description="One sentence on why this moment should perform")
    score: int = Field(description="Viral potential 1-10")


class HighlightList(BaseModel):
    clips: list[Highlight]


class StoryScene(BaseModel):
    narration: str = Field(description="What the narrator says in this beat (1-3 sentences)")
    focus: str = Field(description="Who this beat is mostly about: one character's name exactly "
                                   "as in the character list, or 'both', or 'none'")


class Story(BaseModel):
    title: str
    hook: str = Field(description="On-screen hook text, ALL CAPS, max 8 words")
    scenes: list[StoryScene]
    cliffhanger: str = Field(description="Last line that makes people want the next part")
    caption: str
    hashtags: list[str]


# ---------- Claude call ----------

def _ask(prompt: str, schema: type[T], system: str, effort: str = "high") -> T:
    client = claude_client()
    resp = client.beta.messages.parse(
        model=CLAUDE_MODEL,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_format=schema,
        output_config={"effort": effort},
        # If Claude's safety filter declines, retry automatically on a fallback model
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request. Try a different video or prompt.")
    if resp.parsed_output is None:
        raise RuntimeError("Claude returned an empty answer. Please try again.")
    return resp.parsed_output


CLIP_SYSTEM = """You are an expert short-form video editor who runs a top streamer-clips
account on TikTok, Instagram Reels and YouTube Shorts. You know what goes viral:
- Start MID-ACTION or mid-reaction. Never start with setup, greetings or silence.
- The payoff (the funny line, the scream, the rage, the shocking moment) must land fast.
- Clips should be self-contained: a stranger scrolling must understand it.
- Hook text is big, ALL CAPS, creates curiosity, max 8 words (e.g. "HE DID NOT EXPECT THIS", "CHAT WENT CRAZY").
- Captions are short and make people comment or watch again. No emojis spam, at most 1-2.
"""


def pick_highlights(
    transcript: str,
    video_title: str,
    n_clips: int = 5,
    min_len: int = 15,
    max_len: int = 60,
    niche: str = "streamer clips",
) -> list[Highlight]:
    prompt = f"""Video title: {video_title}
Niche: {niche}

Here is the timestamped transcript (seconds):
<transcript>
{transcript}
</transcript>

Pick the {n_clips} best moments to turn into vertical short clips.
Each clip must be between {min_len} and {max_len} seconds long and must not overlap
with another. Use the timestamps from the transcript (seconds from the start of the video).
Always return {n_clips} clips: if nothing is amazing, still pick the most interesting moments.
Only return fewer if the whole video is too short. Rank best first."""
    result = _ask(prompt, HighlightList, CLIP_SYSTEM)
    return result.clips[:n_clips]


def write_post_for_clip(transcript: str, video_title: str, niche: str) -> Highlight:
    """For a clip whose times the user chose by hand: just write hook/caption/hashtags."""
    prompt = f"""Video title: {video_title}
Niche: {niche}
Transcript of the clip:
<transcript>
{transcript}
</transcript>
Write the hook, caption and hashtags for this clip. Use start=0 and end=0."""
    return _ask(prompt, HighlightList, CLIP_SYSTEM, effort="medium").clips[0]


STORY_SYSTEM = """You write short narrated story videos for TikTok and Instagram Reels
that keep viewers to the very end. Rules:
- The first sentence is a hook that creates instant curiosity.
- Simple spoken English, short sentences, no stage directions, no emojis.
- Every few sentences add a twist or a new question.
- End on a cliffhanger so viewers follow for the next part.
- Stay consistent with the recurring characters and what happened in earlier parts.
- Keep it platform-safe: no graphic violence, sexual content or hate.
"""


def write_story(
    series_name: str,
    characters: str,
    style: str,
    previous_parts: list[str],
    part_number: int,
    idea: str,
    target_seconds: int = 60,
) -> Story:
    words = int(target_seconds * 2.6)  # about 2.6 spoken words per second
    history = "\n".join(f"Part {i+1}: {p}" for i, p in enumerate(previous_parts)) or "(this is the first part)"
    prompt = f"""Series: {series_name}
Recurring characters: {characters}
Style / genre: {style}
What happened so far:
{history}

Write PART {part_number}. {('Idea for this part: ' + idea) if idea else ''}
Total narration (all scenes + cliffhanger) should be about {words} words,
so the video is about {target_seconds} seconds. Use 5-10 scenes."""
    return _ask(prompt, Story, STORY_SYSTEM)


def summarize_part(story: Story) -> str:
    """Cheap one-line memory of a part, so the next part stays consistent."""
    text = " ".join(s.narration for s in story.scenes) + " " + story.cliffhanger
    return text[:600]
