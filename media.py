"""Media pipeline: dialogue video, not a narrated slideshow.

Each beat is one character SPEAKING:
  * the character gets their own expressive Edge TTS voice (free,
    no key), with a different pitch and rate per character, so no
    two speakers sound the same and nobody sounds flat;
  * the speaker's tight headshot portrait fills the screen while
    they talk — a loudness-driven mouth flap from their own audio,
    with a small head bob. The mouth is placed ONLY where a face
    detector actually found a face (see _detect_mouth); if no face
    is found, no mouth is drawn at all. There is NO portrait box
    pasted over the scene: each beat starts with a short
    establishing shot of the scene (0.7 s, Ken Burns motion),
    then cuts to the full-screen talking portrait;
  * captions burn in the speaker's name in their colour.

HONEST LIMITS (do not oversell this):
  * The mouth is a LOUDNESS-driven flap, NOT phoneme-perfect
    lip-sync: it opens with the voice loudness, it does not know
    which letter is being said. For cartoon faces this reads as
    talking; it is not true lip-sync.
  * This is NOT true generated video clips. Free tools cannot
    generate a moving video per beat. What moves is the mouth,
    the head bob, and the scene zoom/pan.
  * No gTTS anywhere: it is the flattest free voice and is only
    ever used for throwaway lines. Main characters use expressive
    neural Edge voices only. No paid voice service is used.
"""
import os, glob, random, asyncio, subprocess, base64, io, math, shutil, time, hashlib
import requests
import numpy as np
try:
    import cv2
except Exception:  # opencv not installed: portraits render with head bob only, no mouth
    cv2 = None
from PIL import Image, ImageDraw, ImageFont, ImageFilter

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
VOICE_OWL = os.environ.get("VOICE_OWL", "en-GB-RyanNeural")
RATE = os.environ.get("VOICE_RATE", "+8%")
STYLE = os.environ.get(
    "ART_STYLE",
    "illustrated storybook art, cinematic lighting, rich detail, painterly, moody colors, "
    "vertical 9:16 composition, no text, no watermark")
W, H = 1080, 1920
MIN_BEAT, GAP = 2.2, 0.25
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# Expressive neural Edge TTS voices only (free, no key). Each entry is
# (voice, pitch in semitones, rate delta in %). Pitch AND rate are
# varied per character — a different voice name with the same flat
# delivery is not enough. gTTS is deliberately not in this pool.
VOICE_POOL = [
    ("en-US-EricNeural", +3, +12),
    ("en-US-GuyNeural", +1, +5),
    ("en-US-AnaNeural", +4, +15),
    ("en-GB-SoniaNeural", +3, +10),
    ("en-US-AriaNeural", +3, +12),
    ("en-US-JennyNeural", +2, +10),
    ("en-GB-LibbyNeural", +4, +18),
    ("en-US-DavisNeural", -2, -5),
    ("en-GB-MaisieNeural", +5, +20),
    ("en-US-ChristopherNeural", -1, 0),
    ("en-GB-RyanNeural", +2, +8),
    ("en-US-RogerNeural", -3, -8),
]

# Speaker colours (hex RGB), used for the name chip and captions.
SPEAKER_COLOURS = ["FF8C00", "468CFF", "3CB45A", "DC3C78", "8A5CFF",
                   "E0A800", "2E9E8C", "D94F30", "5A7DFF", "C77DFF"]


def _hash_int(name):
    return int(hashlib.sha256(str(name).encode("utf-8")).hexdigest()[:8], 16)


def assign_voices(cast):
    """One distinct expressive voice per character, deterministic by name.

    The Owl keeps VOICE_OWL. Every other character gets the next
    unused voice from VOICE_POOL (by name hash, skipping any voice
    already taken), so the same cast always sounds the same across
    episodes and no two speakers in one episode share a voice.
    Returns {name: (voice, pitch_semitones, rate_delta_pct)}.
    """
    out = {}
    used = set()
    used_pr = set()
    names = sorted(cast or {})
    if "Owl" in names:
        out["Owl"] = (VOICE_OWL, +2, +8)
        used.add(VOICE_OWL)
        used_pr.add((+2, +8))
    for name in names:
        if name in out:
            continue
        start = _hash_int(name) % len(VOICE_POOL)
        for k in range(len(VOICE_POOL)):
            voice, pitch, rate = VOICE_POOL[(start + k) % len(VOICE_POOL)]
            # Distinct voice AND distinct pitch/rate, so two characters
            # never end up sounding the same.
            if voice not in used and (pitch, rate) not in used_pr:
                out[name] = (voice, pitch, rate)
                used.add(voice)
                used_pr.add((pitch, rate))
                break
    return out


def speaker_colour(name):
    return SPEAKER_COLOURS[_hash_int(name) % len(SPEAKER_COLOURS)]


def _hex_to_rgb(hex_str):
    h = (hex_str or "FFFFFF").lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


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


def portrait_prompt(story, speaker):
    """TIGHT headshot of one character, for the full-screen talking shot.

    One portrait per character per episode (not per beat), so the
    image cost stays at 10-12 scene images + 2-4 portraits.
    The face must fill most of the frame and be centred: the mouth
    is located by face detection, and a small face in a wide shot
    makes detection unreliable. A beaked character (the Owl) gets
    the same tight headshot; its "mouth" is placed just below the
    beak from the detected eye positions.
    """
    desc = story["cast"].get(speaker, speaker)
    return (f"{STYLE}. Extreme close-up headshot, face fills 80 percent "
            f"of the frame, centred, facing straight at the camera, mouth "
            f"closed, plain dark background, no other people, no body, "
            f"no hands. Character: {speaker}, {desc}.")


def fit(path, owl=False):
    im = Image.open(path).convert("RGB")
    r = max(W / im.width, H / im.height)
    im = im.resize((math.ceil(im.width * r), math.ceil(im.height * r)), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    im = im.crop((l, t, l + W, t + H))
    im.save(path, "JPEG", quality=92)


# ---------- voices: one expressive Edge voice per character, no narrator ----------
async def _tts(text, voice, out, pitch_semi=0, rate_pct=0):
    """Expressive neural Edge TTS (free, no key).

    pitch_semi: semitones (+ = higher). rate_pct: delta in percent.
    "..." becomes a real pause so the delivery breathes, and "!" / "?"
    in the line itself drive the intonation — flat, monotone lines
    are a story problem, not just a voice problem.
    """
    import edge_tts
    ssml_text = text.replace("...", '<break time="450ms"/>')
    com = edge_tts.Communicate(
        ssml_text, voice,
        rate=f"{rate_pct:+d}%",
        pitch=f"{pitch_semi * 8:+d}Hz",
        boundary="WordBoundary")
    audio, words = bytearray(), []
    async for ch in com.stream():
        if ch["type"] == "audio":
            audio += ch["data"]
        elif ch["type"] == "WordBoundary":
            words.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
    open(out, "wb").write(audio)
    return words


def tts_one(text, voice, out, pitch_semi=0, rate_pct=0):
    return asyncio.run(_tts(text, voice, out, pitch_semi, rate_pct))


# ---------- talking portrait: face-detected mouth flap ----------
SCENE_DUR = 0.7  # establishing shot of the scene at the start of each beat


def _detect_mouth(img_path):
    """Find where the mouth goes, from the face itself — never a guess.

    img_path must be the portrait already fitted to 1080x1920, so the
    returned coordinates are in final-frame pixels.
    Returns {"mx", "my", "mw", "mh"} or None when no face was found.
    No face -> NO mouth (head bob + zoom only). A missing mouth is
    far better than a mouth drawn on a chest, which is what a fixed
    "64% down the portrait" heuristic did: generated head-and-
    shoulders portraits put the face in the top third, so 64% down
    was the torso/apron.

    Detection runs on a 540 px wide downscale of the portrait (fast,
    and Haar/Hough are reliable at that size); coordinates are scaled
    back to 1080x1920.

    Method 1 (human faces): OpenCV Haar frontal face, largest box,
    minNeighbors=5, box at least 35% of the image width and starting
    in the upper half. The mouth is anchored on the EYES when two
    are found (mouth line = eye line + 0.95 * eye distance, width
    0.45 * eye distance — measured on real generated portraits);
    otherwise it falls back to 79% down the face box, 25% of the
    face width wide. The box is cross-checked with the eye cascade:
    if eyes ARE found and none of their centres lies in the upper
    two-thirds of the face box, the box is a false positive (e.g.
    a chest pattern) and is rejected.
    Method 2 (beaked / non-human faces, e.g. the Owl): Haar finds
    no face on an owl, so fall back to HoughCircles irises — the
    two large round eyes. A pair only counts if both circles are
    iris-sized (0.07–0.18 of the image width), the eye line is in
    the upper-middle band (20–55% of the height), the pair is
    roughly centred, and the eye distance is 0.30–0.55 of the width
    — feather swirls and coat buttons fail those checks. The mouth
    sits just below the beak tip, at eye-line + 0.9 * eye distance.
    """
    if cv2 is None:
        return None
    img = cv2.imread(img_path)
    if img is None:
        return None
    small = cv2.resize(img, (540, 960))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    h, w = gray.shape  # 960, 540
    scale = img.shape[1] / w  # 2.0 for a 1080x1920 fitted portrait

    def _eyes():
        try:
            ec = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye.xml")
            found = ec.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5,
                                        minSize=(15, 15))
        except Exception:
            return []
        return [(int(x + ew / 2), int(y + eh / 2), int(ew))
                for x, y, ew, eh in found if ew >= 15]

    def _eye_pair(centres):
        """Two eye centres, similar height, sensibly spaced. Largest first."""
        cs = sorted(centres, key=lambda c: -c[2])
        for i in range(len(cs)):
            for j in range(i + 1, len(cs)):
                x1, y1, _ = cs[i]
                x2, y2, _ = cs[j]
                ed = abs(x2 - x1)
                if (abs(y1 - y2) <= 0.25 * max(cs[i][2], cs[j][2]) + 10
                        and 0.20 * w <= ed <= 0.60 * w):
                    return (x1 + x2) // 2, (y1 + y2) // 2, ed
        return None

    # --- Method 1: Haar face ---
    try:
        cc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        faces = cc.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5,
                                    minSize=(w // 6, w // 6))
    except Exception:
        faces = []
    faces = [tuple(map(int, f)) for f in faces
             if f[2] >= 0.35 * w and f[1] < 0.50 * h]
    if faces:
        fx, fy, fw, fh = max(faces, key=lambda b: b[2] * b[3])
        centres = _eyes()
        if centres and not any(fx <= cx <= fx + fw and fy <= cy <= fy + int(fh * 0.67)
                               for cx, cy, _ in centres):
            pass  # false positive: fall through to the iris method
        else:
            pair = _eye_pair(centres)
            if pair is not None:
                ex, ey, ed = pair
                return {"mx": int(ex * scale), "my": int((ey + 0.95 * ed) * scale),
                        "mw": int(0.45 * ed * scale), "mh": int(0.10 * fh * scale)}
            return {"mx": int((fx + fw // 2) * scale), "my": int((fy + fh * 0.79) * scale),
                    "mw": int(fw * 0.25 * scale), "mh": int(fh * 0.08 * scale)}
    # --- Method 2: two round irises (owl eyes) ---
    try:
        blur = cv2.medianBlur(gray, 5)
        circles = cv2.HoughCircles(blur, cv2.HOUGH_GRADIENT, dp=1,
                                   minDist=w // 4, param1=100, param2=60,
                                   minRadius=int(w * 0.07), maxRadius=int(w * 0.18))
    except Exception:
        circles = None
    if circles is not None:
        cs = sorted((tuple(map(int, c)) for c in circles[0]),
                    key=lambda c: -c[2])
        best = None
        for i in range(len(cs)):
            for j in range(i + 1, len(cs)):
                x1, y1, r1 = cs[i]
                x2, y2, r2 = cs[j]
                ed = abs(x2 - x1)
                ey = (y1 + y2) // 2
                mx = (x1 + x2) // 2
                if (abs(r1 - r2) <= 0.35 * max(r1, r2)
                        and abs(y1 - y2) <= 0.30 * max(r1, r2)
                        and 0.30 * w <= ed <= 0.55 * w
                        and 0.20 * h <= ey <= 0.55 * h
                        and 0.35 * w <= mx <= 0.65 * w):
                    cand = (min(r1, r2), mx, ey, ed)
                    if best is None or cand[0] > best[0]:
                        best = cand
        if best is not None:
            _, mx, ey, ed = best
            return {"mx": int(mx * scale), "my": int((ey + 0.90 * ed) * scale),
                    "mw": int(0.35 * ed * scale), "mh": int(0.22 * ed * scale)}
    return None


def _audio_openness(mp3_path, n_frames, fps=25, sr=16000):
    """Per-frame mouth openness 0..1 from the audio loudness envelope.

    Same approach as the Nov 30 lip-sync pipeline: decode to 16 kHz
    mono, RMS per frame, envelope follower (instant attack, slow
    release), normalised to the 95th percentile. Loud = mouth open.
    This is NOT phoneme-perfect: it knows loudness, not letters.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "audio.raw")
        run(["ffmpeg", "-y", "-v", "error", "-i", mp3_path,
             "-ac", "1", "-ar", str(sr), "-f", "s16le", raw])
        pcm = np.fromfile(raw, dtype=np.int16).astype(np.float32) / 32768.0
    hop = sr // fps
    rms = np.zeros(n_frames, dtype=np.float32)
    for i in range(n_frames):
        seg = pcm[i * hop:(i + 1) * hop]
        if len(seg):
            rms[i] = float(np.sqrt(np.mean(seg ** 2)))
    env = np.zeros_like(rms)
    peak = 0.0
    for i, v in enumerate(rms):
        peak = v if v > peak else peak * 0.86
        env[i] = peak
    ref = np.percentile(env, 95) if len(env) else 1.0
    if ref <= 0:
        ref = 1.0
    env = np.clip(env / ref, 0, 1)
    env = np.convolve(env, np.ones(3) / 3.0, mode="same")
    return np.clip((env - 0.10) / 0.75, 0, 1) ** 0.7


def _draw_mouth(frame, mx, my, mw, mh, op):
    """Draw a mouth that looks like a mouth, not a flat red slit.

    frame is the PIL frame (drawn on in place). Closed (op < 0.12):
    a thin dark lip line with a faint lower-lip shadow. Open: a
    dark mouth interior with the tongue at the bottom and teeth at
    the top — drawn on an overlay and clipped to the mouth ellipse,
    so the teeth never stick out above the mouth like a white bar.
    """
    d = ImageDraw.Draw(frame)
    if op < 0.12:
        d.line([mx - mw * 0.40, my, mx + mw * 0.40, my],
               fill=(70, 35, 28), width=max(3, int(mh * 0.18)))
        d.ellipse([mx - mw * 0.30, my + mh * 0.10, mx + mw * 0.30,
                   my + mh * 0.45], fill=(150, 100, 90))
        return
    h = max(6.0, op * mh) * 1.15
    w = mw * (0.72 + 0.28 * op) * 1.12
    ow, oh = int(w) + 4, int(h) + 4
    ov = Image.new("RGB", (ow, oh), (45, 15, 12))
    od = ImageDraw.Draw(ov)
    th = h * 0.45
    od.ellipse([ow * 0.22, oh - th, ow * 0.78, oh], fill=(175, 85, 80))
    if op > 0.55:
        od.rectangle([ow * 0.15, 0, ow * 0.85, h * 0.26], fill=(240, 235, 225))
    mask = Image.new("L", (ow, oh), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, ow - 1, oh - 1], fill=255)
    frame.paste(ov, (int(mx - ow // 2), int(my - oh // 2)), mask)


def _render_talking_portrait(portrait_path, mp3_path, duration, speaker, out_mp4, fps=25):
    """Render the speaker's portrait FULL-SCREEN (1080x1920) talking.

    portrait_path must already be fitted to 1080x1920. The mouth is
    placed by _detect_mouth; if it returns None, no mouth and no
    cover patch are drawn at all — the shot still moves with a
    small head bob and a slow zoom. The original mouth is covered
    The open mouth is drawn slightly larger than the original lips
    so it covers them; no colour patch is pasted (a sampled patch
    showed up as a pale halo on skin and a grey blob on feathers).
    There is deliberately NO inset box and NO overlay on a scene:
    this clip is the whole frame.
    """
    img = Image.open(portrait_path).convert("RGB")
    if img.size != (W, H):
        r = max(W / img.width, H / img.height)
        img = img.resize((math.ceil(img.width * r), math.ceil(img.height * r)), Image.LANCZOS)
        l, t = (img.width - W) // 2, (img.height - H) // 2
        img = img.crop((l, t, l + W, t + H))
    # Overscan for the head bob: crop a moving 1080x1920 window.
    big = img.resize((1140, 2028), Image.LANCZOS)
    mouth = _detect_mouth(portrait_path)
    # No cover patch: sampling a "cheek colour" and pasting it over
    # the original mouth left a visible pale halo on humans and a
    # grey blob on the Owl's white feathers. Instead the open mouth
    # is drawn slightly larger than the original lips (see
    # _draw_mouth), so it swallows them, and the closed mouth is
    # just a line drawn on the original lips.
    colour = _hex_to_rgb(speaker_colour(speaker))
    try:
        font_name = ImageFont.truetype(FONT_PATH, 44)
    except Exception:
        font_name = ImageFont.load_default()
    n_frames = max(1, int(round(duration * fps)))
    openness = _audio_openness(mp3_path, n_frames, fps=fps)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "pipe:0",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
           "-pix_fmt", "yuv420p", "-r", str(fps), out_mp4]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n_frames):
            op = float(openness[i])
            dy = int(round(3 * op)) - 1  # tiny head bob with the voice
            frame = big.crop((30, 54 + dy, 30 + W, 54 + dy + H))
            d = ImageDraw.Draw(frame)
            if mouth is not None:
                mx, my, mw, mh = mouth["mx"], mouth["my"], mouth["mw"], mouth["mh"]
                # Frame-relative coordinates (crop offset 30, 54+dy).
                fx, fy = mx - 30, my - 54 - dy
                _draw_mouth(frame, fx, fy, mw, mh, op)
            # Speaker name chip, in the speaker's colour.
            nw = d.textlength(speaker, font=font_name)
            d.rounded_rectangle([20, 20, 20 + nw + 36, 78], radius=16, fill=colour)
            d.text((38, 24), speaker, font=font_name, fill=(255, 255, 255))
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("talking portrait ffmpeg failed")


# ---------- captions (word highlight + speaker name in their colour) ----------
def _t(x):
    return f"{int(x // 3600)}:{int(x % 3600 // 60):02}:{x % 60:05.2f}"


def _ass_colour(hex_rgb):
    h = (hex_rgb or "FFFFFF").lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def write_ass(words, path, group=3):
    """words: (start, end, text, speaker) tuples in time order.

    Word highlight in yellow, speaker name in their colour on the
    first caption group of each beat. Word timing is exact from
    Edge TTS WordBoundary events (fallback: even split in render).
    """
    hdr = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\n"
           "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
           "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,"
           "MarginV,Encoding\nStyle: Default,DejaVu Sans,88,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,"
           "100,100,0,0,1,7,2,2,60,60,400,1\n\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,"
           "MarginV,Effect,Text\n")
    lines = []
    groups = [words[i:i + group] for i in range(0, len(words), group)]
    for gi, g in enumerate(groups):
        sp = g[0][3] if len(g[0]) > 3 else ""
        for k, (s, e, _) in enumerate([(w[0], w[1], w[2]) for w in g]):
            if k + 1 < len(g):
                end = g[k + 1][0]
            else:
                nxt = groups[gi + 1][0][0] if gi + 1 < len(groups) else e + 0.3
                end = nxt if nxt - e < 0.3 else e + 0.1
            txt = " ".join(("{\\c&H0000FFFF&}" + w[2].upper() + "{\\c&H00FFFFFF&}") if j == k else w[2].upper()
                           for j, w in enumerate(g))
            # Speaker name in their colour on every caption event, so the
            # name is visible for the whole line, not just the first word.
            if sp:
                colour = _ass_colour(speaker_colour(sp))
                txt = f"{{\\c{colour}}}{sp}:{{\\c&H00FFFFFF&}} {txt}"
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
    voices = assign_voices(story.get("cast", {}))
    # One tight headshot per character (not per beat): 2-4 images.
    # Each portrait is fitted to 1080x1920 once and its mouth position
    # is detected once here (cached per character).
    portraits = {}
    for j, name in enumerate(sorted(story.get("cast", {}))):
        ppath = f"{wd}/portrait-{j}.jpg"
        try:
            gen_image(portrait_prompt(story, name), seed + 1000 + j, ppath)
            fit(ppath)
        except Exception:
            ppath = None  # fall back to the scene image for this speaker
        portraits[name] = ppath
    clips, wavs, words_all, sfx, t0 = [], [], [], [], 0.0
    for i, b in enumerate(story["beats"]):
        speaker = b.get("speaker") or "Owl"
        line = b.get("line") or b.get("narration") or ""
        voice, pitch, rate = voices.get(speaker, (VOICE_OWL, +2, +8))
        img = f"{wd}/{i}.jpg"
        gen_image(beat_prompt(story, b), seed + i, img)
        fit(img)
        mp3 = f"{wd}/{i}.mp3"
        w = tts_one(line, voice, mp3, pitch_semi=pitch, rate_pct=rate)
        vd = dur(mp3)
        d = max(MIN_BEAT, vd + GAP)
        if not w:  # fallback: spread words evenly
            toks = line.split()
            w = [(vd * k / len(toks), vd * (k + 1) / len(toks), tk) for k, tk in enumerate(toks)]
        # Words start when the portrait starts (after the scene shot).
        words_all += [(t0 + SCENE_DUR + s, t0 + SCENE_DUR + e, tx, speaker) for s, e, tx in w]
        # Voice starts with the portrait: delay the audio by the scene shot.
        run(["ffmpeg", "-y", "-i", mp3, "-af",
             f"adelay={int(SCENE_DUR * 1000)}|{int(SCENE_DUR * 1000)},apad=whole_dur={SCENE_DUR + d}",
             "-ar", "44100", "-ac", "1", f"{wd}/{i}.wav"])
        # Establishing shot of the scene (0.7 s, Ken Burns, no portrait
        # on top of it — the scene and the portrait never overlap).
        n_scene = max(1, int(SCENE_DUR * 30))
        run(["ffmpeg", "-y", "-i", img, "-vf",
             f"scale=1458:2592,zoompan={zoom(i, n_scene)}:d={n_scene}:s=1080x1920:fps=30,"
             f"fade=t=in:st=0:d=0.1,fade=t=out:st={SCENE_DUR - 0.1:.2f}:d=0.1",
             "-t", f"{SCENE_DUR:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
             "-threads", str(T), "-pix_fmt", "yuv420p", f"{wd}/{i}-scene.mp4"])
        # Full-screen talking portrait. If the portrait failed, the
        # scene image itself is the portrait source; _detect_mouth
        # then either finds a face in it or draws no mouth at all.
        ppath = portraits.get(speaker) or img
        talk_mp4 = f"{wd}/{i}-talk.mp4"
        _render_talking_portrait(ppath, mp3, d, speaker, talk_mp4)
        clips.append(f"{wd}/{i}-scene.mp4")
        clips.append(talk_mp4)
        wavs.append(f"{wd}/{i}.wav")
        if b.get("sfx", "none") != "none" and os.path.exists(f"{A}/sfx/{b['sfx']}.wav"):
            sfx.append((f"{A}/sfx/{b['sfx']}.wav", int((t0 + 0.1) * 1000)))
        os.remove(img)
        os.remove(mp3)
        t0 += SCENE_DUR + d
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
