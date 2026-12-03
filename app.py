"""Clip Factory: the point-and-click screen.

Run it with:  streamlit run app.py   (or double-click the start file for your computer)
"""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from clipfactory import analytics, assistant, autoclip, poster, clipper, config, download, render, settings, story

st.set_page_config(page_title="Clip Factory", page_icon="🎬", layout="wide")


def save_upload(upload, folder: Path, name: str | None = None) -> Path:
    path = folder / (name or upload.name)
    path.write_bytes(upload.getbuffer())
    return path


def friendly(e: Exception) -> str:
    """Turn errors into plain-English messages."""
    text = str(e)
    if "authentication_error" in text or "invalid x-api-key" in text.lower() or "401" in text[:20]:
        return config.KEY_HELP
    if "credit balance is too low" in text.lower():
        return "Your Claude account is out of credit. Add some at console.anthropic.com → Billing."
    return text


def parse_time(text: str) -> float:
    return download._hms_to_seconds(text)


def show_result(video: Path, post_file: Path):
    c1, c2 = st.columns([1, 1.3])
    with c1:
        st.video(str(video))
    with c2:
        st.text_area("Caption + hashtags (copy this into TikTok / Instagram)",
                     post_file.read_text(encoding="utf-8"), height=220, key=f"txt-{video}")
        b1, b2 = st.columns(2)
        b1.download_button("⬇️ Download video", video.read_bytes(), file_name=video.name,
                           mime="video/mp4", key=f"dl-{video}")
        queued = any(i["video"] == str(video) for i in poster.load())
        if b2.button("✅ In posting queue" if queued else "📤 Add to posting queue",
                     key=f"pq-{video}", disabled=queued):
            poster.add(video, ai_generated="stories" in video.parts or "samples" in video.parts)
            st.rerun()
        st.caption(f"Saved to: {video}")


# ---------------- sidebar ----------------
with st.sidebar:
    st.title("🎬 Clip Factory")
    bad_key = config.key_problem(config.claude_key()) if config.has_claude_key() else ""
    if bad_key:
        st.error(bad_key)
        st.session_state["change_key"] = True
    if config.has_claude_key() and not st.session_state.get("change_key"):
        st.success("Claude is connected ✅")
        if st.button("Change API key"):
            st.session_state["change_key"] = True
            st.rerun()
    else:
        if not config.has_claude_key():
            st.warning("No Claude API key yet. Clips will still work, but picks the loudest "
                       "moments instead of the smartest ones, and AI stories need the key.")
        key = st.text_input("Paste your Anthropic API key (from console.anthropic.com)", type="password")
        if key and st.button("Save key"):
            problem = config.key_problem(key)
            if problem:
                st.error(problem)
            else:
                config.save_claude_key(key)
                st.session_state["change_key"] = False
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
    st.divider()
    st.subheader("Caption style")
    cfg = settings.load()
    watermark = st.text_input("Your @handle (shown small at the bottom)", value=cfg["handle"])
    highlight = st.selectbox("Highlight colour", list(settings.COLORS),
                             index=list(settings.COLORS).index(cfg["highlight"]))
    cap_size = st.slider("Caption size", 70, 170, int(cfg["caption_size"]))
    wpc = st.slider("Words on screen at once", 1, 5, int(cfg["words_per_caption"]))
    zoom = st.checkbox("Slow zoom on story pictures", value=bool(cfg["zoom"]))
    new = {"handle": watermark, "highlight": highlight, "caption_size": cap_size,
           "words_per_caption": wpc, "zoom": zoom}
    if any(cfg[k] != v for k, v in new.items()):
        settings.save(**new)

tab_clip, tab_auto, tab_story, tab_post, tab_ai, tab_stats, tab_library, tab_help = st.tabs(
    ["✂️ Clip a video", "⚡ Auto-clip", "📖 AI story video", "📤 Posting", "🤖 AI assistant",
     "📊 Analytics", "📁 My videos", "❓ Help"])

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
                manual or None, progress=say, source_url=url if (url and not (dl_start or dl_end)) else "")
            status.update(label=f"Done! {len(results)} clips ready", state="complete")
            for r in results:
                st.subheader(r.hook)
                if r.why:
                    st.caption(f"Why: {r.why}  ·  {r.start:.0f}s to {r.end:.0f}s")
                show_result(r.video, r.post_file)
                st.divider()
        except Exception as e:  # show beginners a readable error
            status.update(label="Something went wrong", state="error")
            st.error(friendly(e))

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
        s_name = st.text_input("Series name", placeholder="e.g. Jordan & Penelope")
        s_style = st.text_input("Genre / vibe", placeholder="romantic drama with a twist every part")
        s_voice_label = st.selectbox("Narrator voice", list(story.VOICES))
        st.caption("You'll add the characters (with pictures) on the next screen.")
        if st.button("Create series", type="primary"):
            if not s_name.strip():
                st.error("Give the series a name.")
            elif any(x.name.lower() == s_name.strip().lower() for x in all_series):
                st.error("You already have a series with that name.")
            else:
                story.Series(s_name.strip(), style=s_style or "suspenseful story",
                             voice=story.VOICES[s_voice_label]).save()
                st.session_state["select_series"] = s_name.strip()
                st.session_state["flash"] = f"Series '{s_name.strip()}' created! Now add your characters."
                st.rerun()
    else:
        series = next(x for x in all_series if x.name == pick)
        st.caption(f"Vibe: {series.style}  ·  {len(series.parts)} part(s) made so far. "
                   f"Next is part {len(series.parts) + 1}.")

        # ---- characters ----
        st.subheader("Characters")
        if not series.cast and series.characters:
            st.info("This series still uses the old character text box:\n\n" + series.characters +
                    "\n\nAdd each character below to give them their own picture.")
        st.caption("A character's picture shows on screen whenever the story is about them.")
        for i, c in enumerate(list(series.cast)):
            with st.container(border=True):
                col_pic, col_txt = st.columns([1, 3])
                with col_pic:
                    if c.get("picture") and Path(c["picture"]).exists():
                        st.image(c["picture"], width=140)
                    else:
                        st.caption("No picture")
                    pic_up = st.file_uploader("Picture", type=["png", "jpg", "jpeg", "webp"],
                                              key=f"pic-{series.name}-{i}", label_visibility="collapsed")
                with col_txt:
                    c_name = st.text_input("Name", c["name"], key=f"cn-{series.name}-{i}")
                    c_desc = st.text_area("Description (who they are, looks, how they act)",
                                          c["description"], key=f"cd-{series.name}-{i}", height=90)
                    b1, b2 = st.columns(2)
                    if b1.button("💾 Save", key=f"cs-{series.name}-{i}"):
                        pic = None
                        if pic_up:
                            pic = str(save_upload(pic_up, config.SERIES_DIR,
                                                  f"{series.file.stem}-{i}-{Path(pic_up.name).name}"))
                        series.set_character(c["name"], c_desc, pic,
                                             c_name if c_name.strip() != c["name"] else None)
                        series.save()
                        st.rerun()
                    if b2.button("🗑️ Delete", key=f"cdel-{series.name}-{i}"):
                        series.remove_character(c["name"])
                        series.save()
                        st.rerun()
        with st.expander("➕ Add a character", expanded=not series.cast):
            n_name = st.text_input("Name", key=f"nn-{series.name}-{len(series.cast)}")
            n_desc = st.text_area("Description", key=f"nd-{series.name}-{len(series.cast)}",
                                  placeholder="Kind, thoughtful, very in love with Penelope. Curly dark hair.")
            n_pic = st.file_uploader("Picture (optional)", type=["png", "jpg", "jpeg", "webp"],
                                     key=f"np-{series.name}-{len(series.cast)}")
            if st.button("Add character", key=f"na-{series.name}-{len(series.cast)}"):
                if not n_name.strip():
                    st.error("Give the character a name.")
                elif series.get_character(n_name):
                    st.error("There's already a character with that name.")
                else:
                    pic = ""
                    if n_pic:
                        pic = str(save_upload(n_pic, config.SERIES_DIR,
                                              f"{series.file.stem}-{len(series.cast)}-{Path(n_pic.name).name}"))
                    series.set_character(n_name, n_desc, pic)
                    series.save()
                    st.rerun()

        if series.parts:
            with st.expander("Story so far"):
                for i, p in enumerate(series.parts, 1):
                    st.markdown(f"**Part {i}:** {p[:250]}...")

        st.subheader("Make a video")
        idea = st.text_input("Idea for this part (optional)", placeholder="e.g. Jordan finds a text he wasn't supposed to see")
        seconds = st.slider("Length (seconds)", 30, 150, int(settings.load()["story_seconds"]),
                            help="Over 60 seconds counts for TikTok Creator Rewards.")
        bgs = config.list_backgrounds()
        bg = st.selectbox("Background", [None] + bgs,
                          format_func=lambda p: "Moving colour background" if p is None else p.name)
        music_up = st.file_uploader("Background music (optional, quiet under the voice)", type=["mp3", "wav", "m4a"])
        c_go, c_sample = st.columns(2)
        go = c_go.button("🎙️ Make the next part", type="primary")
        sample = c_sample.button("👀 Quick 25-second sample (not saved as a part)")
        if go or sample:
            if not config.has_claude_key():
                st.error("AI stories need your Claude API key. Add it in the left sidebar.")
                st.stop()
            status = st.status("Working...", expanded=True)
            try:
                music = save_upload(music_up, config.WORK_DIR) if music_up else None
                video, post, s = story.make_story_video(series, idea, 25 if sample else seconds, bg,
                                                        music, highlight, lambda m: status.write(m),
                                                        sample=sample)
                status.update(label="Done!", state="complete")
                st.subheader(s.title)
                show_result(video, post)
            except Exception as e:
                status.update(label="Something went wrong", state="error")
                st.error(friendly(e))

# ---------------- auto-clip ----------------
with tab_auto:
    st.header("⚡ Auto-clip: let the app find and clip popular videos")
    st.caption("Add streamers or channels you clip. Each run looks at their most popular recent "
               "videos (YouTube) or top clips of the week (Twitch), cuts the best moments, and puts "
               "the clips in a review queue below. Nothing is posted for you.")
    cfg = settings.load()
    watch = list(cfg.get("watchlist") or [])

    st.subheader("Watchlist")
    for i, w in enumerate(watch):
        c1, c2, c3, c4 = st.columns([2, 3, 2, 1])
        c1.write(f"**{w.get('creator') or '?'}**")
        c2.caption(w["url"])
        c3.caption(w.get("niche", ""))
        if c4.button("🗑️", key=f"wdel-{i}", help="Remove"):
            watch.pop(i)
            settings.save(watchlist=watch)
            st.rerun()
    with st.expander("➕ Add a streamer or channel", expanded=not watch):
        w_creator = st.text_input("Name", placeholder="Kai Cenat", key=f"wc-{len(watch)}")
        w_url = st.text_input("Their YouTube channel or Twitch link",
                              placeholder="https://www.twitch.tv/kaicenat  or  https://www.youtube.com/@KaiCenat",
                              key=f"wu-{len(watch)}")
        w_niche = st.selectbox("Niche", ["streamer clips", "podcast / money clips", "gaming", "sports",
                                         "comedy", "motivation", "other"], key=f"wn-{len(watch)}")
        if st.button("Add to watchlist"):
            if autoclip.source_kind(w_url) == "other":
                st.error("Paste a YouTube channel link or a Twitch channel link.")
            else:
                watch.append({"creator": w_creator.strip() or w_url, "url": w_url.strip(), "niche": w_niche})
                settings.save(watchlist=watch)
                st.rerun()

    c1, c2, c3 = st.columns(3)
    per = c1.slider("Videos/clips per streamer each run", 1, 5, int(cfg["auto_per_source"]))
    days = c2.slider("Only from the last ... days", 1, 30, int(cfg["auto_days"]))
    lay = c3.selectbox("Layout", list(render.LAYOUTS), index=list(render.LAYOUTS).index(cfg["auto_layout"]),
                       format_func=lambda k: render.LAYOUTS[k].split(":")[0])
    if (per, days, lay) != (cfg["auto_per_source"], cfg["auto_days"], cfg["auto_layout"]):
        settings.save(auto_per_source=per, auto_days=days, auto_layout=lay)
    if st.button("⚡ Find and clip now", type="primary", disabled=not watch):
        status = st.status("Auto-clipping... this can take a while", expanded=True)
        try:
            new = autoclip.run(lambda m: status.write(m))
            status.update(label=f"Done: {len(new)} new clip(s) to review", state="complete")
        except Exception as e:
            status.update(label="Something went wrong", state="error")
            st.error(friendly(e))
    st.caption("Already-clipped videos are remembered, so running it again only grabs new ones.")

    st.subheader("Review queue")
    queue = autoclip.review_queue()
    if not queue:
        st.info("No clips waiting. Run the auto-clipper above.")
    for v in queue[:20]:
        with st.container(border=True):
            txt = v.with_suffix(".txt")
            if txt.exists():
                show_result(v, txt)
            else:
                st.video(str(v))
            b1, b2 = st.columns(2)
            if b1.button("✅ Keep (adds it to the posting queue)", key=f"ok-{v}"):
                autoclip.approve(v)
                st.rerun()
            if b2.button("❌ Delete", key=f"no-{v}"):
                autoclip.reject(v)
                st.rerun()

# ---------------- posting ----------------
with tab_post:
    st.header("📤 Auto-post to TikTok, Instagram and YouTube Shorts")
    cfg = settings.load()
    with st.expander("⚙️ Posting setup", expanded=not cfg.get("uploadpost_key")):
        st.markdown(
            "1. Sign up at **[upload-post.com](https://www.upload-post.com)** (free plan: 10 uploads a month).\n"
            "2. In their dashboard, create a **profile** (e.g. `jakedylan`) and connect TikTok, Instagram "
            "and YouTube to it.\n"
            "3. Copy your **API key** from their dashboard and paste it below with the profile name.")
        k = st.text_input("Upload-Post API key", value=cfg.get("uploadpost_key", ""), type="password")
        u = st.text_input("Upload-Post profile name", value=cfg.get("uploadpost_user", ""))
        plats = st.multiselect("Post to", list(poster.PLATFORMS), default=cfg.get("post_platforms"),
                               format_func=lambda p: poster.PLATFORMS[p])
        c1, c2, c3 = st.columns(3)
        ppd = c1.slider("Posts per day", 1, 10, int(cfg["posts_per_day"]))
        sh = c2.slider("First post around (hour)", 6, 20, int(cfg["post_start_hour"]))
        eh = c3.slider("Last post before (hour)", sh + 1, 24, max(sh + 1, int(cfg["post_end_hour"])))
        auto = st.toggle("🤖 Auto-approve: skip my review and schedule every new clip automatically",
                         value=bool(cfg.get("auto_approve")))
        if st.button("Save posting setup", type="primary"):
            settings.save(uploadpost_key=k.strip(), uploadpost_user=u.strip(), post_platforms=plats,
                          posts_per_day=ppd, post_start_hour=sh, post_end_hour=eh, auto_approve=auto)
            st.success("Saved!")
            st.rerun()

    items = poster.load()
    waiting = [i for i in items if i["status"] in ("waiting", "failed")]
    upcoming = sorted([i for i in items if i["status"] == "scheduled"], key=lambda i: i["when"])
    done = [i for i in items if i["status"] == "posted"]
    m = st.columns(3)
    m[0].metric("Waiting for you", len(waiting))
    m[1].metric("Scheduled", len(upcoming))
    m[2].metric("Posted", len(done))

    st.subheader("Waiting to be scheduled")
    if not waiting:
        st.info("Nothing waiting. Click 'Add to posting queue' under any video, or keep clips "
                "from the Auto-clip review queue.")
    else:
        if st.button(f"📅 Schedule all {len(waiting)} ({cfg['posts_per_day']} a day)", type="primary"):
            with st.spinner("Uploading to Upload-Post..."):
                errs = poster.schedule([i["id"] for i in waiting])
            st.error(errs[0]) if errs else st.success("Scheduled!")
            st.rerun()
    for it in waiting:
        with st.container(border=True):
            c1, c2 = st.columns([1, 2])
            v = Path(it["video"])
            if v.exists():
                c1.video(str(v))
            with c2:
                title = st.text_input("Title (YouTube)", it["title"], key=f"t-{it['id']}")
                cap = st.text_area("Caption + hashtags", it["caption"], key=f"c-{it['id']}", height=120)
                if (title, cap) != (it["title"], it["caption"]):
                    poster.update(it["id"], title=title, caption=cap)
                if it["status"] == "failed":
                    st.error(it["error"])
                b1, b2, b3 = st.columns(3)
                if b1.button("📅 Schedule", key=f"s-{it['id']}"):
                    errs = poster.schedule([it["id"]])
                    st.error(errs[0]) if errs else None
                    st.rerun()
                if b2.button("🚀 Post now", key=f"n-{it['id']}"):
                    errs = poster.schedule([it["id"]], now=True)
                    st.error(errs[0]) if errs else None
                    st.rerun()
                if b3.button("🗑️ Remove", key=f"r-{it['id']}"):
                    poster.remove(it["id"])
                    st.rerun()

    if upcoming:
        st.subheader("Scheduled")
        st.caption("Upload-Post posts these at the listed time, even if your computer is off. "
                   "To cancel one, delete it in your Upload-Post dashboard.")
        st.dataframe([{"When": i["when"].replace("T", " "), "Title": i["title"],
                       "Video": Path(i["video"]).name} for i in upcoming], hide_index=True)
    if done:
        with st.expander(f"Posted ({len(done)})"):
            st.dataframe([{"When": i["when"].replace("T", " "), "Title": i["title"]} for i in done],
                         hide_index=True)

# ---------------- AI assistant ----------------
with tab_ai:
    st.header("🤖 Your AI assistant")
    st.caption("Ask it to change things for you, e.g. \"make the captions bigger and green\", "
               "\"add a character called Mia to Jordan & Penelope, she's Penelope's jealous best friend\", "
               "\"make me a sample of the series\", or \"how do I get more views?\"")
    if not config.has_claude_key():
        st.warning("The assistant needs your Claude API key. Add it in the left sidebar.")
    else:
        hist = st.session_state.setdefault("ai_history", [])
        log = st.session_state.setdefault("ai_log", [])
        for role, text, vids in log:
            with st.chat_message(role):
                st.markdown(text)
                for v in vids:
                    if Path(v).exists():
                        st.video(str(v))
        if st.button("Clear chat", key="ai-clear") and log:
            hist.clear(); log.clear(); st.rerun()
        prompt = st.chat_input("Tell the assistant what you want...")
        if prompt:
            log.append(("user", prompt, []))
            with st.chat_message("user"):
                st.markdown(prompt)
            with st.chat_message("assistant"):
                status = st.status("Thinking...", expanded=False)
                keep = len(hist)
                try:
                    reply, vids = assistant.chat(hist, prompt, lambda m: status.write(m))
                    status.update(label="Done", state="complete")
                except Exception as e:
                    reply, vids = f"Something went wrong: {friendly(e)}", []
                    status.update(label="Error", state="error")
                    del hist[keep:]  # drop the broken turn so the next message starts clean
                st.markdown(reply)
                for v in vids:
                    st.video(str(v))
            log.append(("assistant", reply, [str(v) for v in vids]))
            st.rerun()

# ---------------- analytics ----------------
with tab_stats:
    st.header("📊 Analytics and earnings")
    link = st.text_input("Link to your Tracker Google Sheet", value=settings.load().get("sheet_link", ""),
                         help="In Google Sheets: Share → General access → 'Anyone with the link' (Viewer).")
    if link != settings.load().get("sheet_link", ""):
        settings.save(sheet_link=link.strip())
    if not link:
        st.info("Paste the link to your Tracker sheet above. Then in Google Sheets click **Share**, "
                "set **General access** to **Anyone with the link** (Viewer) so the app can read it.")
    else:
        if st.button("🔄 Refresh"):
            st.cache_data.clear()

        @st.cache_data(ttl=600, show_spinner="Reading your tracker...")
        def _load(l):
            return analytics.load_posts(l), analytics.load_earnings(l)

        try:
            posts, earn = _load(link)
        except Exception as e:
            st.error(friendly(e))
            st.stop()

        total_earned = float(earn["Earned ($)"].sum()) if "Earned ($)" in earn else 0.0
        unpaid = float(earn.loc[~earn["Paid out"], "Earned ($)"].sum()) if "Paid out" in earn and len(earn) else 0.0
        m = st.columns(4)
        m[0].metric("Total earned", f"${total_earned:,.2f}")
        m[1].metric("Waiting to be paid", f"${unpaid:,.2f}")
        m[2].metric("Total views", f"{int(posts['Views'].sum()) if 'Views' in posts else 0:,}")
        m[3].metric("Posts", f"{len(posts):,}")

        if posts.empty:
            st.info("No posts in your Post log yet. Once posts are logged, stats show here.")
        else:
            st.subheader("By account")
            by = posts.groupby("Platform").agg(Posts=("Views", "size"), Views=("Views", "sum"),
                                               Likes=("Likes", "sum"),
                                               Followers=("Followers gained", "sum")).reset_index()
            by["Avg views per post"] = (by["Views"] / by["Posts"]).round(0)
            cols = st.columns(max(1, len(by)))
            for col, (_, r) in zip(cols, by.iterrows()):
                with col.container(border=True):
                    st.markdown(f"**{r['Platform']}**")
                    st.metric("Views", f"{int(r['Views']):,}")
                    st.caption(f"{int(r['Posts'])} posts · {int(r['Avg views per post']):,} avg views · "
                               f"+{int(r['Followers']):,} followers")

            if "Week" in posts:
                st.subheader("Views per week")
                weekly = posts.groupby("Week")["Views"].sum()
                weekly.index = weekly.index.strftime("%Y-%m-%d")
                st.bar_chart(weekly, y_label="Views", x_label="Week starting")

            st.subheader("Top 10 posts")
            show = [c for c in ["Date posted", "Platform", "Creator", "Hook", "Views", "Likes",
                                "Followers gained", "Post link"] if c in posts]
            st.dataframe(posts.sort_values("Views", ascending=False)[show].head(10), hide_index=True,
                         column_config={"Post link": st.column_config.LinkColumn("Link"),
                                        "Date posted": st.column_config.DateColumn("Date")})
            if "Niche" in posts:
                st.subheader("What's working (by niche)")
                niche = posts.groupby("Niche").agg(Posts=("Views", "size"), Views=("Views", "sum")).reset_index()
                niche["Avg views per post"] = (niche["Views"] / niche["Posts"]).round(0)
                st.dataframe(niche.sort_values("Avg views per post", ascending=False), hide_index=True)

        st.subheader("Earnings")
        if earn.empty:
            st.info("No earnings yet. Log campaign payouts in the Campaign earnings tab.")
        else:
            if "Week" in earn:
                wk = earn.groupby("Week")["Earned ($)"].sum()
                wk.index = wk.index.strftime("%Y-%m-%d")
                st.bar_chart(wk, y_label="Earned ($)", x_label="Week starting")
            camp = earn.groupby("Campaign").agg(Earned=("Earned ($)", "sum"),
                                                Views=("Views counted", "sum")).reset_index()
            st.dataframe(camp.sort_values("Earned", ascending=False), hide_index=True,
                         column_config={"Earned": st.column_config.NumberColumn("Earned ($)", format="$%.2f")})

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
