"""Media pipeline: AI images + neural voice + word-highlight captions + sfx + music -> 1080x1920 mp4."""
import os, glob, random, asyncio, subprocess, base64, io, math, shutil, time
import requests
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
A = os.environ.get("ASSETS_DIR", os.path.join(HERE, "assets"))
T = int(os.environ.get("THREADS", "1"))
GEM = os.environ.get("GEMINI_API_KEY", "")
PROVIDERS = [p.strip() for p in os.environ.get("IMAGE_PROVIDERS", "pollinations").split(",") if p.strip()]
POLL_KEY = os.environ.get("POLLINATIONS_API_KEY", "").strip()
POLL_MODEL = os.environ.get("POLLINATIONS_IMAGE_MODEL", "flux")
# Classic (keyless) Pollinations allows 1 image at a time, >=45s apart per IP.
# With a key, gen.pollinations.ai has no such per-IP wait.
_LAST_POLL = 0.0
GEM_IMGS = [x for x in [os.environ.get("GEMINI_IMAGE_MODEL", "")] + ["gemini-3.1-flash-image", "gemini-2.5-flash-image"] if x]
VOICE_NAR = os.environ.get("VOICE_NARRATOR", "en-US-GuyNeural")
VOICE_OWL = os.environ.get("VOICE_OWL", "en-GB-RyanNeural")
RATE = os.environ.get("VOICE_RATE", "+8%")
STYLE = os.environ.get(
    "ART_STYLE",
    "illustrated storybook art, cinematic lighting, rich detail, painterly, moody colors, "
    "vertical 9:16 composition, no text, no watermark")
W, H = 1080, 1920
MIN_BEAT, GAP = 2.2, 0.25
OWL_BOTTOM = 1300


def run(cmd, **kw):
    try:
        return subprocess.run((["nice", "-n", "10"] if shutil.which("nice") else []) + cmd, check=True, capture_output=True, text=True, **kw)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"{cmd[0]} failed: {(e.stderr or '')[-500:]}")


def dur(p):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]).stdout)


# ---------- default sound effects and music (synthesized, so it works on day one) ----------
def ensure_assets():
    os.makedirs(f"{A}/sfx", exist_ok=True)
    os.makedirs(f"{A}/music", exist_ok=True)
    src = {
        "whoosh": (["-f", "lavfi", "-i", "anoisesrc=d=0.8:c=pink:a=0.5"],
                   "highpass=f=300,lowpass=f=4000,afade=t=in:d=0.35,afade=t=out:st=0.35:d=0.45"),
        "thump": (["-f", "lavfi", "-i", "sine=f=55:d=0.45"], "afade=t=out:d=0.45,volume=3"),
        "sting": (["-f", "lavfi", "-i", "aevalsrc=0.5*sin(2*PI*392*t)+0.4*sin(2*PI*415*t)+0.3*sin(2*PI*622*t):d=1.0"],
                  "afade=t=out:st=0.2:d=0.8,volume=0.8"),
        "ding": (["-f", "lavfi", "-i", "sine=f=1318:d=0.9"], "afade=t=out:d=0.9,volume=0.6"),
        "footsteps": (["-f", "lavfi", "-i", "aevalsrc=0.9*sin(2*PI*70*t)*exp(-12*mod(t\\,0.45)):d=2.0"], "lowpass=f=220"),
        "door": (["-f", "lavfi", "-i", "aevalsrc=0.4*sin(2*PI*(180+160*t)*t)*(0.7+0.3*sin(2*PI*14*t)):d=1.1"],
                 "lowpass=f=1200,afade=t=out:st=0.7:d=0.4"),
        "gasp": (["-f", "lavfi", "-i", "anoisesrc=d=0.5:c=white:a=0.4"],
                 "bandpass=f=2500:width_type=h:w=2000,afade=t=in:d=0.1,afade=t=out:st=0.15:d=0.35"),
    }
    for name, (inp, af) in src.items():
        out = f"{A}/sfx/{name}.wav"
        if not os.path.exists(out):
            run(["ffmpeg", "-y"] + inp + ["-af", af, "-ar", "44100", "-ac", "1", out])
    if not glob.glob(f"{A}/music/*"):
        run(["ffmpeg", "-y", "-f", "lavfi", "-i",
             "aevalsrc=0.5*sin(2*PI*110*t)+0.35*sin(2*PI*164.8*t)+0.25*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.2*t)):d=60:s=44100",
             "-af", "lowpass=f=500,volume=0.3", f"{A}/music/drone.wav"])


# ---------- images ----------
def _pollinations_keyed(prompt, seed, out):
    """Authenticated image via gen.pollinations.ai. Needs a free sk_ key.

    Flux is the free model: ~0.002 Pollen per image, paid from free Quest
    Pollen (0.25 Pollen for creating your first key, more quests in the
    dashboard). No 45-second per-IP wait on this endpoint.
    """
    from urllib.parse import quote
    r = requests.get(
        "https://gen.pollinations.ai/image/" + quote(prompt[:900]),
        params={"width": 864, "height": 1536, "seed": seed,
                "nologo": "true", "model": POLL_MODEL},
        headers={"Authorization": f"Bearer {POLL_KEY}"},
        timeout=240)
    if r.status_code == 401:
        raise RuntimeError(
            "pollinations: 401 - key rejected. Use a secret sk_ key, not pk_")
    if r.status_code == 402:
        raise RuntimeError(
            "pollinations: 402 - Pollen balance empty. Claim free Quest "
            "Pollen at enter.pollinations.ai, then retry")
    if r.status_code != 200 or "image" not in r.headers.get("content-type", ""):
        raise RuntimeError(f"pollinations: status {r.status_code} {r.text[:120]}")
    open(out, "wb").write(r.content)


def _pollinations_classic(prompt, seed, out):
    """Keyless fallback. 1 image at a time, >=45s apart per IP, else 402."""
    global _LAST_POLL
    from urllib.parse import quote
    wait = 50 - (time.time() - _LAST_POLL)
    if wait > 0:
        time.sleep(wait)
    for attempt in range(2):
        _LAST_POLL = time.time()
        r = requests.get(
            "https://image.pollinations.ai/prompt/" + quote(prompt[:900]),
            params={"width": 864, "height": 1536, "seed": seed,
                    "nologo": "true", "model": "flux"},
            timeout=240)
        if r.status_code == 402:
            # Too soon for the next free slot: honour Retry-After, once.
            try:
                delay = int(r.headers.get("Retry-After", "60"))
            except ValueError:
                delay = 60
            if attempt == 0:
                time.sleep(delay + 5)
                continue
            raise RuntimeError(
                "pollinations: status 402 - free slot not ready. "
                "Add a POLLINATIONS_API_KEY, or wait and retry")
        if r.status_code != 200 or "image" not in r.headers.get("content-type", ""):
            raise RuntimeError(f"pollinations: status {r.status_code}")
        open(out, "wb").write(r.content)
        return


def gen_image(prompt, seed, out):
    errs = []
    for prov in PROVIDERS:
        try:
            if prov == "pollinations":
                if POLL_KEY:
                    _pollinations_keyed(prompt, seed, out)
                else:
                    _pollinations_classic(prompt, seed, out)
                return
            if prov == "gemini":
                # Free Gemini API keys have 0 quota for image models
                # (429, limit: 0). Only try it if the user opted in
                # knowing billing is needed.
                for gm in GEM_IMGS:
                    r = requests.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{gm}:generateContent",
                        params={"key": GEM},
                        json={"contents": [{"parts": [{"text": prompt}]}],
                              "generationConfig": {"responseModalities": ["IMAGE"]}}, timeout=240)
                    if r.status_code != 200:
                        errs.append(f"{gm}: {r.status_code} {r.text[:200]}")
                        continue
                    for part in r.json()["candidates"][0]["content"]["parts"]:
                        if not isinstance(part, dict):
                            continue
                        d = part.get("inlineData") or part.get("inline_data")
                        if d:
                            open(out, "wb").write(base64.b64decode(d["data"]))
                            return
                    errs.append(f"{gm}: no image")
                continue
        except Exception as e:
            errs.append(f"{prov}: {e}")
    raise RuntimeError("image failed: " + " | ".join(errs))


def beat_prompt(story, b):
    cast = "; ".join(f"{n}: {story['cast'][n]}" for n in b.get("cast", []) if n in story["cast"])
    return f"{STYLE}. {b['scene']}." + (f" Characters: {cast}." if cast else "")


def fit(path, owl):
    im = Image.open(path).convert("RGB")
    r = max(W / im.width, H / im.height)
    im = im.resize((math.ceil(im.width * r), math.ceil(im.height * r)), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    im = im.crop((l, t, l + W, t + H))
    op = f"{A}/owl.png"
    if owl and os.path.exists(op):
        o = Image.open(op).convert("RGBA")
        ow = int(W * 0.62)
        o = o.resize((ow, int(o.height * ow / o.width)), Image.LANCZOS)
        im.paste(o, ((W - ow) // 2, OWL_BOTTOM - o.height), o)
    im.save(path, "JPEG", quality=92)


# ---------- voice ----------
async def _tts(text, voice, out):
    import edge_tts
    try:
        com = edge_tts.Communicate(text, voice, rate=RATE, boundary="WordBoundary")
    except TypeError:
        com = edge_tts.Communicate(text, voice, rate=RATE)
    audio, words = bytearray(), []
    async for ch in com.stream():
        if ch["type"] == "audio":
            audio += ch["data"]
        elif ch["type"] == "WordBoundary":
            words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
    open(out, "wb").write(audio)
    return words


def tts_one(text, voice, out):
    return asyncio.run(_tts(text, voice, out))


# ---------- captions (word highlight, big, above the Shorts UI) ----------
def _t(x):
    return f"{int(x // 3600)}:{int(x % 3600 // 60):02}:{x % 60:05.2f}"


def write_ass(words, path, group=3):
    hdr = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\n"
           "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
           "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,"
           "MarginV,Encoding\nStyle: Default,DejaVu Sans,88,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,"
           "100,100,0,0,1,7,2,2,60,60,400,1\n\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,"
           "MarginV,Effect,Text\n")
    lines = []
    groups = [words[i:i + group] for i in range(0, len(words), group)]
    for gi, g in enumerate(groups):
        for k, (s, e, _) in enumerate(g):
            if k + 1 < len(g):
                end = g[k + 1][0]
            else:
                nxt = groups[gi + 1][0][0] if gi + 1 < len(groups) else e + 0.3
                end = nxt if nxt - e < 0.3 else e + 0.1
            txt = " ".join(("{\\c&H0000FFFF&}" + w[2].upper() + "{\\c&H00FFFFFF&}") if j == k else w[2].upper()
                           for j, w in enumerate(g))
            lines.append(f"Dialogue: 0,{_t(s)},{_t(max(end, s + 0.05))},Default,,0,0,0,,{txt}")
    open(path, "w", encoding="utf-8").write(hdr + "\n".join(lines) + "\n")


def zoom(i, N):
    c = "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    k = i % 4
    if k == 0:
        return f"z='1+0.15*on/{N}':{c}"
    if k == 1:
        return f"z='1.15-0.15*on/{N}':{c}"
    if k == 2:
        return f"z='1.18':x='(iw-iw/zoom)*on/{N}':y='ih/2-(ih/zoom/2)'"
    return f"z='1.18':x='(iw-iw/zoom)*(1-on/{N})':y='ih/2-(ih/zoom/2)'"


# ---------- main render ----------
def render(story, wd, out):
    ensure_assets()
    seed = abs(hash(story["title"])) % 100000
    clips, wavs, words_all, sfx, t0 = [], [], [], [], 0.0
    for i, b in enumerate(story["beats"]):
        img = f"{wd}/{i}.jpg"
        gen_image(beat_prompt(story, b), seed + i, img)
        fit(img, b.get("owl"))
        mp3 = f"{wd}/{i}.mp3"
        w = tts_one(b["narration"], VOICE_OWL if b.get("owl") else VOICE_NAR, mp3)
        vd = dur(mp3)
        d = max(MIN_BEAT, vd + GAP)
        if not w:  # fallback: spread words evenly
            toks = b["narration"].split()
            w = [(vd * k / len(toks), vd * (k + 1) / len(toks), tk) for k, tk in enumerate(toks)]
        words_all += [(t0 + s, t0 + e, tx) for s, e, tx in w]
        run(["ffmpeg", "-y", "-i", mp3, "-af", f"apad=whole_dur={d}", "-ar", "44100", "-ac", "1", f"{wd}/{i}.wav"])
        N = int(d * 30)
        run(["ffmpeg", "-y", "-i", img, "-vf",
             f"scale=1458:2592,zoompan={zoom(i, N)}:d={N}:s=1080x1920:fps=30,"
             f"fade=t=in:st=0:d=0.1,fade=t=out:st={d - 0.1:.2f}:d=0.1",
             "-t", f"{d:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-threads", str(T),
             "-pix_fmt", "yuv420p", f"{wd}/{i}.mp4"])
        clips.append(f"{wd}/{i}.mp4")
        wavs.append(f"{wd}/{i}.wav")
        if b.get("sfx", "none") != "none" and os.path.exists(f"{A}/sfx/{b['sfx']}.wav"):
            sfx.append((f"{A}/sfx/{b['sfx']}.wav", int((t0 + 0.1) * 1000)))
        os.remove(img)
        os.remove(mp3)
        t0 += d
    open(f"{wd}/vl.txt", "w").write("".join(f"file '{c}'\n" for c in clips))
    open(f"{wd}/al.txt", "w").write("".join(f"file '{a}'\n" for a in wavs))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", f"{wd}/vl.txt", "-c", "copy", f"{wd}/video.mp4"])
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", f"{wd}/al.txt", "-c", "copy", f"{wd}/voice.wav"])
    write_ass(words_all, f"{wd}/cap.ass")
    music = random.choice(glob.glob(f"{A}/music/*"))
    cmd = ["ffmpeg", "-y", "-i", f"{wd}/video.mp4", "-i", f"{wd}/voice.wav", "-stream_loop", "-1", "-i", music]
    flt = f"[1:a]volume=1.0[v];[2:a]volume=0.12,afade=t=out:st={t0 - 2:.2f}:d=2[m];"
    labels = "[v][m]"
    for k, (f, ms) in enumerate(sfx):
        cmd += ["-i", f]
        flt += f"[{3 + k}:a]adelay={ms}|{ms},volume=0.8[s{k}];"
        labels += f"[s{k}]"
    flt += f"{labels}amix=inputs={2 + len(sfx)}:duration=first:normalize=0,alimiter=limit=0.95[a]"
    cmd += ["-filter_complex", flt, "-vf", "ass=cap.ass", "-map", "0:v", "-map", "[a]", "-t", f"{t0:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-threads", str(T), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out]
    run(cmd, cwd=wd)
    return t0
