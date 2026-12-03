"""Clip Factory: the point-and-click screen.

Run it with:  streamlit run app.py   (or double-click the start file for your computer)
"""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from clipfactory import clipper, config, download, render, story

st.set_page_config(page_title="Clip Factory", page_icon="🎬", layout="wide")


def save_upload(upload, folder: Path) -> Path:
    path = folder / upload.name
    path.write_bytes(upload.getbuffer())
    return path


def parse_time(text: str) -> float:
    return download._hms_to_seconds(text)


def show_result(video: Path, post_file: Path):
    c1, c2 = st.columns([1, 1.3])
    with c1:
        st.video(str(video))
    with c2:
        st.text_area("Caption + hashtags (copy this into TikTok / Instagram)",
                     post_file.read_text(encoding="utf-8"), height=220, key=f"txt-{video}")
        st.download_button("⬇️ Download video", video.read_bytes(), file_name=video.name,
                           mime="video/mp4", key=f"dl-{video}")
        st.caption(f"Saved to: {video}")


# ---------------- sidebar ----------------
with st.sidebar:
    st.title("🎬 Clip Factory")
    if config.has_claude_key():
        st.success("Claude is connected ✅")
    else:
        st.warning("No Claude API key yet. Clips will still work, but picks the loudest "
                   "moments instead of the smartest ones, and AI stories need the key.")
        key = st.text_input("Paste your Anthropic API key", type="password")
        if key and st.button("Save key"):
            env = config.ROOT / ".env"
            lines = [l for l in env.read_text().splitlines() if not l.startswith("ANTHROPIC_API_KEY")] if env.exists() else []
            lines.append(f"ANTHROPIC_API_KEY={key.strip()}")
            env.write_text("\n".join(lines) + "\n")
            os.environ["ANTHROPIC_API_KEY"] = key.strip()
            st.rerun()

    st.divider()
    st.subheader("Gameplay backgrounds")
    bgs = config.list_backgrounds()
    st.caption(f"{len(bgs)} video(s) in the backgrounds folder. Used for split-screen clips "
               "and story videos (Minecraft parkour, Subway Surfers, GTA driving...).")
    up_bg = st.file_uploader("Add a gameplay video", type=["mp4", "mov", "mkv", "webm"], key="bgup")
    if up_bg and st.button("Add to backgrounds"):
        save_upload(up_bg, config.BACKGROUNDS_DIR)
        st.rerun()
    watermark = st.text_input("Your @handle (shown small at the bottom)", value="")
    highlight = st.selectbox("Caption highlight colour", ["yellow", "green", "white"])

tab_clip, tab_story, tab_library, tab_help = st.tabs(
    ["✂️ Clip a video", "🤖 AI story video", "📁 My videos", "❓ Help"])

# ---------------- clipping ----------------
with tab_clip:
    st.header("Turn a long video into viral vertical clips")
    src_kind = st.radio("Where's the video?", ["YouTube / Twitch link", "File on my computer"], horizontal=True)
    url, upload = "", None
    if src_kind.startswith("YouTube"):
        url = st.text_input("Paste the link (YouTube video, Twitch VOD, Twitch clip, Kick...)")
        c1, c2 = st.columns(2)
        dl_start = c1.text_input("Only from (optional, e.g. 1:20:00)", help="For long streams, grab just the part you want. Much faster.")
        dl_end = c2.text_input("Only to (optional, e.g. 1:35:00)")
    else:
        upload = st.file_uploader("Choose a video", type=["mp4", "mov", "mkv", "webm"])

    title = st.text_input("What is this video? (helps Claude write hooks)",
                          placeholder="e.g. Kai Cenat reacts to GTA 6 trailer 2")
    niche = st.selectbox("Niche", ["streamer clips", "podcast / money clips", "gaming", "sports",
                                   "comedy", "motivation", "other"])

    c1, c2, c3 = st.columns(3)
    n_clips = c1.slider("How many clips", 1, 10, 3)
    min_len = c2.slider("Shortest clip (seconds)", 10, 60, 20)
    max_len = c3.slider("Longest clip (seconds)", 20, 180, 60,
                        help="TikTok's Creator Rewards only pays on videos over 1 minute.")

    layout = st.radio("Layout", list(render.LAYOUTS), format_func=lambda k: render.LAYOUTS[k])
    cam_corner, cam_size, bg_choice = "top-left", 0.3, None
    if layout == "stream":
        c1, c2 = st.columns(2)
        cam_corner = c1.selectbox("Where is the streamer's facecam?", list(render.CAM_CORNERS))
        cam_size = c2.slider("Facecam size (share of the screen width)", 0.15, 0.5, 0.3, 0.01)
    if layout == "split":
        bgs = config.list_backgrounds()
        if not bgs:
            st.info("Add a gameplay video in the left sidebar first (otherwise it uses the blurred layout).")
        else:
            bg_choice = st.selectbox("Bottom gameplay video", bgs, format_func=lambda p: p.name)

    with st.expander("Pick the moments myself (optional)"):
        manual_text = st.text_area("One clip per line as start - end, e.g. `12:05 - 12:48`. "
                                   "Leave empty to let Claude choose.", height=80)
    whisper_size = st.select_slider("Caption accuracy (bigger = slower)",
                                    ["tiny", "base", "small", "medium"], value="base")

    if st.button("🚀 Make my clips", type="primary"):
        status = st.status("Working...", expanded=True)
        say = lambda m: status.write(m)
        try:
            if upload:
                source = save_upload(upload, config.DOWNLOADS_DIR)
            elif url:
                source = download.download(url, dl_start, dl_end, say)
            else:
                st.error("Paste a link or choose a file first.")
                st.stop()
            manual = []
            for line in manual_text.splitlines():
                if "-" in line:
                    a, b = line.split("-", 1)
                    manual.append((parse_time(a), parse_time(b)))
            results = clipper.make_clips(
                source, title or source.stem, n_clips, min_len, max_len, layout, bg_choice,
                niche, whisper_size, highlight, watermark, cam_corner, cam_size,
                manual or None, say)
            status.update(label=f"Done! {len(results)} clips ready", state="complete")
            for r in results:
                st.subheader(r.hook)
                if r.why:
                    st.caption(f"Why: {r.why}  ·  {r.start:.0f}s to {r.end:.0f}s")
                show_result(r.video, r.post_file)
                st.divider()
        except Exception as e:  # show beginners a readable error
            status.update(label="Something went wrong", state="error")
            st.error(str(e))

# ---------------- AI stories ----------------
with tab_story:
    st.header("Make an AI story video (a series with the same characters)")
    all_series = story.list_series()
    names = ["➕ New series"] + [s.name for s in all_series]
    # after creating a series, jump straight to it
    if st.session_state.get("select_series") in names:
        st.session_state["series_pick"] = st.session_state.pop("select_series")
    if st.session_state.get("flash"):
        st.success(st.session_state.pop("flash"))
    pick = st.selectbox("Series", names, key="series_pick")

    if pick == "➕ New series":
        s_name = st.text_input("Series name", placeholder="e.g. My Weird Neighbor Gary")
        s_chars = st.text_area("Main characters (who they are, how they act)",
                               placeholder="Gary: 50, quiet, digs holes at night, secretly kind.\n"
                                           "Me (narrator): 24, nosy, lives next door.")
        s_style = st.text_input("Genre / vibe", placeholder="funny mystery with a twist every part")
        s_voice_label = st.selectbox("Narrator voice", list(story.VOICES))
        s_imgs = st.file_uploader("Character pictures (optional, up to 2, shown side by side "
                                  "every part)", type=["png", "jpg", "jpeg", "webp"],
                                  accept_multiple_files=True)
        if st.button("Create series"):
            if not (s_name and s_chars):
                st.error("Give the series a name and at least one character.")
            else:
                paths = [str(save_upload(f, config.SERIES_DIR)) for f in (s_imgs or [])[:2]]
                story.Series(s_name.strip(), s_chars, s_style or "suspenseful story",
                             story.VOICES[s_voice_label], images=paths).save()
                st.session_state["select_series"] = s_name.strip()
                st.session_state["flash"] = f"Series '{s_name.strip()}' created! Now make part 1 below."
                st.rerun()
    else:
        series = next(s for s in all_series if s.name == pick)
        st.caption(f"{len(series.parts)} part(s) made so far. Next is part {len(series.parts) + 1}.")
        with st.expander("Characters, pictures and story so far"):
            st.write(series.characters)
            if series.pictures:
                st.image([str(p) for p in series.pictures], width=180)
            new_imgs = st.file_uploader("Replace character pictures (up to 2)",
                                        type=["png", "jpg", "jpeg", "webp"],
                                        accept_multiple_files=True, key=f"imgs-{series.name}")
            if new_imgs and st.button("Save pictures"):
                series.images = [str(save_upload(f, config.SERIES_DIR)) for f in new_imgs[:2]]
                series.image = ""
                series.save()
                st.rerun()
            for i, p in enumerate(series.parts, 1):
                st.markdown(f"**Part {i}:** {p[:250]}...")
        idea = st.text_input("Idea for this part (optional)", placeholder="Gary finds out I've been watching")
        seconds = st.slider("Length (seconds)", 30, 150, 65,
                            help="Over 60 seconds counts for TikTok Creator Rewards.")
        bgs = config.list_backgrounds()
        bg = st.selectbox("Background", [None] + bgs,
                          format_func=lambda p: "Moving colour background" if p is None else p.name)
        music_up = st.file_uploader("Background music (optional, quiet under the voice)", type=["mp3", "wav", "m4a"])
        if st.button("🎙️ Make the next part", type="primary"):
            if not config.has_claude_key():
                st.error("AI stories need your Claude API key. Add it in the left sidebar.")
                st.stop()
            status = st.status("Working...", expanded=True)
            try:
                music = save_upload(music_up, config.WORK_DIR) if music_up else None
                video, post, s = story.make_story_video(series, idea, seconds, bg, music, highlight,
                                                        lambda m: status.write(m))
                status.update(label="Done!", state="complete")
                st.subheader(s.title)
                show_result(video, post)
            except Exception as e:
                status.update(label="Something went wrong", state="error")
                st.error(str(e))

# ---------------- library ----------------
with tab_library:
    st.header("Your finished videos")
    vids = sorted(config.OUTPUT_DIR.rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not vids:
        st.info("Nothing yet. Make some clips first!")
    st.caption(f"All videos are in: {config.OUTPUT_DIR}")
    for v in vids[:30]:
        txt = v.with_suffix(".txt")
        with st.expander(f"{v.parent.name} / {v.name}"):
            if txt.exists():
                show_result(v, txt)
            else:
                st.video(str(v))

# ---------------- help ----------------
with tab_help:
    st.markdown((config.ROOT / "POSTING_TIPS.md").read_text(encoding="utf-8")
                if (config.ROOT / "POSTING_TIPS.md").exists() else "See README.md")
