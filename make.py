#!/usr/bin/env python3
"""Paisa Logic: one command in, one 9:16 short video out.

    python make.py "why chai costs ₹10"      # script written by `claude -p`
    python make.py scripts/chai-10.json       # use a script you already have

Steps: script -> voice (edge-tts, with word timings) -> visuals (Pexels, or a
plain gradient if no key) -> captions (burned in) -> output/<slug>.mp4
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "output"
CACHE = ROOT / "cache"
W, H, FPS = 1080, 1920, 30
VOICE = os.environ.get("PL_VOICE", "en-IN-NeerjaNeural")
RATE = os.environ.get("PL_RATE", "+8%")
GAP = 0.25  # seconds of air after each beat


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("Command failed: %s\n%s" % (" ".join(map(str, cmd[:4])), r.stderr[-1500:]))
    return r.stdout


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:40] or "video"


# 1. SCRIPT ---------------------------------------------------------------
def write_script(topic):
    if not shutil.which("claude"):
        sys.exit("`claude` CLI not found. Pass a script file instead: python make.py scripts/chai-10.json")
    playbook = (ROOT / "PLAYBOOK.md").read_text()
    prompt = (
        "Write a 30 second vertical video script for the page Paisa Logic.\n"
        "Topic: %s\n\nFollow this playbook exactly:\n%s\n\n"
        "Return ONLY JSON with keys: title, hook_text (2 to 3 short lines, uppercase, max 22 chars per line, "
        "separated by \\n), beats (list of 6 to 8 objects with `text` and `query`; `query` is a 2 to 4 word "
        "stock video search), sources (list of URLs, may be empty). Total spoken words 70 to 90. "
        "Do not invent statistics." % (topic, playbook)
    )
    out = run(["claude", "-p", prompt])
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        sys.exit("Claude did not return JSON:\n" + out[:500])
    return json.loads(m.group(0))


# 2. VOICE ----------------------------------------------------------------
async def _tts(text, mp3):
    import edge_tts
    try:
        com = edge_tts.Communicate(text, VOICE, rate=RATE, boundary="WordBoundary")
    except TypeError:  # older edge-tts only has word boundaries anyway
        com = edge_tts.Communicate(text, VOICE, rate=RATE)
    words = []
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append((ch["text"], ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7))
    return words


def duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float(out.strip())


def make_voice(beats, work):
    """Return per-beat audio files, start times, durations, and word timings."""
    t = 0.0
    parts = []
    for i, b in enumerate(beats):
        mp3 = work / ("beat%02d.mp3" % i)
        # full stops make this voice pause for about a second; commas keep it flowing
        spoken = re.sub(r"[.!]\s+(?=\S)", ", ", b["text"])
        words = asyncio.run(_tts(spoken, mp3))
        d = (words[-1][2] if words else duration(mp3)) + GAP
        parts.append({"mp3": mp3, "start": t, "dur": d, "words": [(w, s + t, e + t) for w, s, e in words]})
        t += d
    return parts, t


# 3. VISUALS --------------------------------------------------------------
def pexels_clip(query, key):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / (slugify(query) + ".mp4")
    if f.exists():
        return f
    url = "https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
        {"query": query, "orientation": "portrait", "per_page": 8})
    req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": "paisa-logic"})
    data = json.load(urllib.request.urlopen(req, timeout=30))
    for v in data.get("videos", []):
        files = [x for x in v["video_files"] if x["file_type"] == "video/mp4" and x["height"] >= 1280]
        if files:
            pick = sorted(files, key=lambda x: x["height"])[0]
            urllib.request.urlretrieve(pick["link"], f)
            return f
    return None


USED, CREDITS = set(), []
SCENE_DIR = [None]  # set in main(): scenes/<slug>/ holds AI-drawn pictures from genimg.py


def openverse_image(query):
    """No key needed: an openly licensed photo matching the beat, from Openverse."""
    CACHE.mkdir(exist_ok=True)
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
        {"q": query, "page_size": 12, "license_type": "commercial", "mature": "false"})
    req = urllib.request.Request(url, headers={"User-Agent": "paisa-logic"})
    try:
        data = json.load(urllib.request.urlopen(req, timeout=30))
    except Exception as e:
        print("    openverse failed for %r: %s" % (query, e))
        return None
    for r in data.get("results", []):
        if r["url"] in USED or (r.get("height") or 0) < 600:
            continue
        f = CACHE / (slugify(r["id"]) + ".jpg")
        try:
            if not f.exists():
                req = urllib.request.Request(r["url"], headers={"User-Agent": "paisa-logic"})
                f.write_bytes(urllib.request.urlopen(req, timeout=30).read())
            subprocess.run(["ffprobe", "-v", "error", str(f)], check=True)
        except Exception:
            continue
        USED.add(r["url"])
        CREDITS.append("%s by %s, %s %s, %s" % (r.get("title") or "photo", r.get("creator") or "unknown",
                                               r["license"].upper(), r.get("license_version") or "",
                                               r.get("foreign_landing_url") or r["url"]))
        return f
    return None


def make_segment(i, part, query, key, work):
    seg = work / ("seg%02d.mp4" % i)
    d = "%.3f" % part["dur"]
    ai = SCENE_DIR[0] / ("beat%02d.png" % i) if SCENE_DIR[0] else None
    ai = ai if ai and ai.exists() else None
    clip = None if ai else (pexels_clip(query, key) if key else None)
    img = ai or (None if clip else openverse_image(query))
    vf_fit = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,fps=%d,"
              "eq=brightness=-0.08:saturation=1.1,setsar=1" % (W, H, W, H, FPS))
    if clip:
        cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(clip), "-t", d, "-vf", vf_fit,
               "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(seg)]
    elif img:  # photo with a slow zoom (in on even beats, out on odd) so it moves
        BW, BH = int(W * 1.25), int(H * 1.25)
        z = "min(1+0.0012*on,1.2)" if i % 2 == 0 else "max(1.2-0.0012*on,1)"
        vf = ("scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,crop=%d:%d,setsar=1,"
              "zoompan=z='%s':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=%dx%d:fps=%d,"
              "eq=brightness=-0.10:saturation=1.15" % (BW, BH, BW, BH, z, W, H, FPS))
        cmd = ["ffmpeg", "-y", "-loop", "1", "-framerate", str(FPS), "-i", str(img), "-t", d,
               "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(seg)]
    else:  # nothing found: slow moving colour gradient so the video still works
        c0, c1 = [("0x14142b", "0x9c3d1e"), ("0x0b2a3d", "0x6b4a00"), ("0x1f1422", "0x8a3a2c"),
                  ("0x0d2f3a", "0x1f5c4a")][i % 4]
        src = "gradients=s=%dx%d:d=%s:speed=0.03:c0=%s:c1=%s:rate=%d" % (W, H, d, c0, c1, FPS)
        cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", src, "-an", "-c:v", "libx264",
               "-preset", "veryfast", "-pix_fmt", "yuv420p", str(seg)]
    run(cmd)
    return seg


# 4. CAPTIONS -------------------------------------------------------------
def ts(t):
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return "%d:%02d:%05.2f" % (h, m, s)


def make_ass(parts, hook_text, path):
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: %d
PlayResY: %d

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Cap,Arial Black,92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,8,3,2,80,170,560,1
Style: Hook,Arial Black,100,&H0000D7FF,&H0000D7FF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,9,4,8,80,170,300,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
""" % (W, H)
    ev = []
    hook_end = parts[0]["dur"] if parts else 3
    ev.append("Dialogue: 1,%s,%s,Hook,,0,0,0,,{\\fad(100,200)}%s" % (
        ts(0), ts(min(hook_end, 3.2)), hook_text.replace("\n", "\\N")))
    # chunk inside each beat so a caption never spans two beats; 2 to 3 words each
    chunks = []
    for p in parts:
        ws, n = p["words"], len(p["words"])
        i = 0
        while i < n:
            take = 3 if (n - i) != 4 else 2  # avoid a lonely single word at the end
            chunks.append(ws[i:i + take])
            i += take
    for ci, chunk in enumerate(chunks):
        for wi, (txt, s, e) in enumerate(chunk):
            end = chunk[wi + 1][1] if wi + 1 < len(chunk) else (chunks[ci + 1][0][1] if ci + 1 < len(chunks) else e)
            end = min(max(end, e), e + 0.35)
            line = " ".join(("{\\c&H0000D7FF&\\fscx112\\fscy112}%s{\\r}" % t.upper()) if k == wi else t.upper()
                            for k, (t, _, _) in enumerate(chunk))
            ev.append("Dialogue: 0,%s,%s,Cap,,0,0,0,,%s" % (ts(s), ts(end), line))
    path.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")


# 5. ASSEMBLE -------------------------------------------------------------
def assemble(slug, parts, segs, total, ass, work):
    voice_list = work / "voice.txt"
    voice_list.write_text("".join("file '%s'\n" % p["mp3"].resolve() for p in parts))
    voice = work / "voice.m4a"
    # re-encode each beat then pad with gap silence so the voice track matches video timing
    filt = "".join("[%d:a]apad=pad_dur=%.3f,atrim=0:%.3f[a%d];" % (i, GAP, p["dur"], i) for i, p in enumerate(parts))
    filt += "".join("[a%d]" % i for i in range(len(parts))) + "concat=n=%d:v=0:a=1[v]" % len(parts)
    cmd = ["ffmpeg", "-y"]
    for p in parts:
        cmd += ["-i", str(p["mp3"])]
    cmd += ["-filter_complex", filt, "-map", "[v]", "-c:a", "aac", str(voice)]
    run(cmd)

    concat = work / "segs.txt"
    concat.write_text("".join("file '%s'\n" % s.resolve() for s in segs))
    silent = work / "silent.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(silent)])

    OUT.mkdir(exist_ok=True)
    final = OUT / (slug + ".mp4")
    # soft synthetic pad under the voice (no copyright issues), faded in and out
    music = ("sine=f=220:d=%.2f,sine=f=277.18:d=%.2f,sine=f=329.63:d=%.2f" % (total, total, total))
    af = ("[1:a]volume=1.0[v];"
          "sine=f=220:d={t}[m1];sine=f=277.18:d={t}[m2];sine=f=329.63:d={t}[m3];"
          "[m1][m2][m3]amix=inputs=3,volume=0.05,tremolo=f=0.3:d=0.4,"
          "afade=t=in:d=1,afade=t=out:st={f}:d=1.5[m];"
          "[v][m]amix=inputs=2:duration=first:normalize=0[a]").format(t="%.2f" % total, f="%.2f" % max(total - 1.5, 0))
    ass_path = str(ass.resolve()).replace(":", "\\:")
    run(["ffmpeg", "-y", "-i", str(silent), "-i", str(voice), "-filter_complex",
         af + ";[0:v]subtitles=%s[vid]" % ass_path,
         "-map", "[vid]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
         "-shortest", str(final)])
    return final


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    load_env()
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit("%s not found. Install it with: brew install ffmpeg-full" % tool)
    arg = sys.argv[1]
    if arg.endswith(".json"):
        script = json.loads(Path(arg).read_text())
        slug = slugify(Path(arg).stem)
    else:
        script = write_script(arg)
        slug = slugify(arg)
        (ROOT / "scripts").mkdir(exist_ok=True)
        (ROOT / "scripts" / (slug + ".json")).write_text(json.dumps(script, ensure_ascii=False, indent=2))
    work = ROOT / "work" / slug
    work.mkdir(parents=True, exist_ok=True)
    SCENE_DIR[0] = ROOT / "scenes" / Path(arg).stem

    print("1/4 voice ...")
    parts, total = make_voice(script["beats"], work)
    print("2/4 visuals ...")
    key = os.environ.get("PEXELS_API_KEY", "")
    if not key:
        print("    (no PEXELS_API_KEY: using openly licensed photos from Openverse)")
    segs = [make_segment(i, p, b["query"], key, work) for i, (p, b) in enumerate(zip(parts, script["beats"]))]
    if CREDITS:
        (OUT / (slug + ".credits.txt")).write_text("Photos:\n" + "\n".join(CREDITS) + "\n")
    print("3/4 captions ...")
    ass = work / "captions.ass"
    make_ass(parts, script.get("hook_text", script["title"].upper()), ass)
    print("4/4 assembling ...")
    final = assemble(slug, parts, segs, total, ass, work)
    print("Done: %s (%.1f s)" % (final, total))


if __name__ == "__main__":
    main()
