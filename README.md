# Paisa Logic

**Live videos:** https://youtube.com/shorts/A9TBDr8tm24 (99 vs 100) and https://youtube.com/shorts/WrdkS64st48 (airport samosa, AI-drawn scenes)  
**Channel:** Paisa Logic, `@PaisaLogicDaily` on YouTube

A YouTube Shorts page that explains why everyday things cost what they cost, in
30 seconds. This repo makes the videos: one command in, one vertical MP4 out.

```
topic -> script -> voice -> visuals -> captions -> output/<name>.mp4
```

## Set up (once)

```bash
brew install ffmpeg-full   # needs subtitle support
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # optional: add a free Pexels key for real stock clips
```

## Make a video

```bash
# from a topic (needs the `claude` CLI logged in; it writes the script)
python make.py "why a 99 price feels cheaper than 100"

# from a script you already wrote
python make.py scripts/chai-10.json
```

The finished video lands in `output/`. Scripts are saved to `scripts/`.

## What each step uses

| Step | Tool | Cost |
|---|---|---|
| Script | `claude -p`, following `PLAYBOOK.md` | your Claude plan |
| Voice | edge-tts, Indian English voice, gives word timings | free |
| Visuals | Pexels stock video with a key; with no key, openly licensed photos from Openverse with a slow zoom (credits in `output/<name>.credits.txt`) | free |
| Captions | ASS subtitles, one highlighted word at a time, burned in | free |
| Video | ffmpeg, 1080x1920, 30 fps | free |
| Music | a soft synthesized pad, so no copyright issues | free |

No secrets are stored in the repo. The Pexels key lives only in `.env`.

## Why people keep watching

See [PLAYBOOK.md](PLAYBOOK.md). Short version: open with a puzzle (dopamine),
speak to one person in a warm voice about a shared everyday thing (oxytocin),
change the picture every 2 to 3 seconds, pay off the puzzle, then tease tomorrow.

## Posting to YouTube Shorts / Instagram Reels

The video is made for Reels: 9:16, 1080x1920, under 90 seconds. Captions stay
inside the Reels safe zone: below the top bar, above the caption and username
area, and left of the like, comment and share buttons. Each video gets a
ready-to-paste caption with hashtags in `output/<name>.caption.txt`.

Upload from the Instagram app as a Reel. Turn on "Also share to feed" and pick a
cover frame from the first two seconds, where the hook text shows.

## Daily run (optional)

A scheduled run can call `python make.py "<today's topic>"` from `topics.txt`.

## AI-drawn scenes

`genimg.py` draws one picture per scene with SDXL-Turbo on a Mac (needs Python 3.12 and a 7 GB model download). `make.py` uses the pictures in `scenes/<name>/` when they exist (run `genimg.py` first); otherwise it falls back to openly licensed photos. The airport samosa video was made this way.
