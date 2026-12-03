# 🎬 Clip Factory

Turns long YouTube / Twitch videos into ready-to-post vertical clips for TikTok, Instagram Reels and YouTube Shorts, and makes AI story videos with recurring characters.

**What it does**

- **Clipper:** paste a YouTube or Twitch link (VOD or clip) → it downloads the video, listens to it, has Claude pick the most viral moments, and cuts each into a 9:16 video with big TikTok-style captions and a hook at the top.
- **4 layouts:** split-screen (clip on top, gameplay on the bottom), streamer (facecam on top, game on the bottom), blurred background, or zoomed full screen.
- **AI story videos:** create a series with recurring characters, each with their own description and picture. Each time you click, Claude writes the next part (it remembers earlier parts), a free AI voice reads it, and it gets put over gameplay with captions and a "PART 3" tag.
- **Ready to post:** every video comes with a `.txt` file holding the caption and hashtags to copy-paste.

Everything runs on your own computer. The only paid part is Claude (a few cents per video).

---

## Setup (one time, about 10 minutes)

### 1. Install Python
Download it from **https://www.python.org/downloads/** and install it.
- **Windows:** on the first install screen, tick **"Add python.exe to PATH"**.
- **Mac:** just run the installer.

### 2. Download this app
On this GitHub page click the green **Code** button → **Download ZIP**. Unzip it somewhere easy, like your Desktop.

### 3. Get your Claude API key
1. Go to **https://console.anthropic.com** and sign up (this is separate from your claude.ai account).
2. Add a little credit under **Billing** ($5 is plenty to start).
3. Go to **API Keys** → **Create Key** and copy it.

You'll paste it into the app the first time you open it. (The app still clips without a key, it just picks the loudest moments instead of the smartest ones.)

### 4. Start the app
- **Mac:** double-click **`start-mac.command`**. If it says it can't be opened, right-click it → **Open** → **Open**. (If it still won't run, open Terminal and type `chmod +x ` then drag the file into the window and press Enter, then try again.)
- **Windows:** double-click **`start-windows.bat`**. If Windows warns you, click **More info → Run anyway**.

The first start takes a few minutes while it installs things. Then the app opens in your web browser. **Keep the black window open while you use it**; close it when you're done.

### 5. Add gameplay videos (for split-screen and stories)
In the app's left sidebar, upload a few gameplay videos (Minecraft parkour, Subway Surfers, GTA driving...). Use footage you recorded yourself or that's labelled free to use. They're saved in the `backgrounds` folder.

---

## Using it

**Clip a video**
1. Paste a link. For a long Twitch stream, fill in "Only from / Only to" (for example `2:10:00` to `2:25:00`) so it downloads just that part. It's much faster.
2. Type what the video is (e.g. "Kai Cenat reacts to GTA 6 trailer"). Claude uses it to write better hooks.
3. Choose how many clips, how long, and a layout. Click **Make my clips**.
4. Each clip shows up with its caption and hashtags. Videos are saved in the `output` folder.

**AI story video**
1. Create a series: name, vibe and narrator voice.
2. Add characters, each with a description and an optional picture. Name the picture's character correctly: whenever a line is about them, their picture shows (with a slow zoom). Lines about two people show both.
3. Click **Quick sample** to preview, or **Make the next part**. Do it again tomorrow for part 2; it remembers the story.

**AI assistant tab**
Just tell it what you want: "make the captions bigger and green", "add a character called Mia, Penelope's jealous best friend", "make me a sample", "how do I get more views?". It changes your settings, series and characters and can make sample videos. (It can't change the app's code.)

**Caption accuracy:** "base" is fine for most videos. Use "small" if names or words come out wrong (slower).

---

## Posting

Upload the `.mp4` from the `output` folder and paste the text from the matching `.txt` file. See **POSTING_TIPS.md** (also in the app's Help tab) for what's working right now.

**Play it safe with copyright:** clip streamers who allow clipping or who run paid clipping campaigns (for example on Whop Content Rewards). Add something of your own (the hook, captions, split-screen) and don't re-upload whole videos.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "Python is not installed" | Install it from python.org (Windows: tick "Add to PATH"), then restart your computer. |
| Download fails | YouTube changes things often. Close the app and start it again: it updates the downloader automatically. |
| Very slow | Use "Only from / Only to" for long streams, and keep caption accuracy on "tiny" or "base". |
| "Claude declined this request" | Try a different video or idea. |
| Anything else | Copy the red error message and ask Claude about it. |

---

<details><summary>For techies</summary>

- Python 3.10+, Streamlit UI (`app.py`), pipeline in `clipfactory/`.
- Download: yt-dlp. Transcription: faster-whisper (local, word timestamps). Rendering: ffmpeg (bundled via imageio-ffmpeg) with `.ass` captions and the Anton font (OFL, in `fonts/`).
- Claude (`claude-opus-5-5` by default, change with `CLAUDE_MODEL` in `.env`) picks highlights and writes hooks, captions, hashtags and story scripts using structured outputs.
- Voice: Microsoft Edge neural voices via `edge-tts` (free, needs internet).
- Manual run: `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt && streamlit run app.py`
</details>
