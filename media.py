"""Media pipeline: dialogue video, not a narrated slideshow.

Each beat is one character SPEAKING, shown as a PROPER SCENE:
  * the character gets their own expressive Edge TTS voice (free,
    no key), with a different pitch and rate per character, so no
    two speakers sound the same and nobody sounds flat;
  * the MAIN VISUAL for the whole beat is the scene image itself,
    full-screen 1080x1920: a WIDE SHOT of the story happening —
    the characters visible IN the environment, doing the thing in
    the line, the room / street / forest clearly visible. The
    image is generated from the beat's "visual" + setting (see
    beat_prompt), so the picture shows what is actually being
    said in that beat — before 2026-12-03 the prompt used only
    the generic scene description and never the line, so the
    visual could show something else while the voice said
    another thing, which the user called useless. The line
    itself is deliberately NOT quoted in the image prompt:
    quoting it made the model draw objects the line says are
    absent (a crown in the "empty" case) and render the words
    as text in the image. NO big
    face: the old full-screen talking portrait filled the frame
    with one giant close-up face and the user hated it ("why so
    big faces? show proper scenes"), so it was removed on
    2026-12-03. There is NO portrait box pasted over the scene
    either — that was tried before and came back as a big black
    box covering the scene. Speaker identity is carried by the
    speaker-name chip, the name in colour in the captions, and the
    distinct voice per character — no portrait overlay at all.
    The scene moves with a SMOOTH slow drift only: a slow Ken
    Burns zoom and a slow one-direction pan across the beat, a
    tiny slow nod, a smooth punch zoom on "!" / "?" lines, and a
    slide/scale-in when the speaker changes — plus ONE hard mid-beat
    cut to a punch-in close-up of the same scene, so the picture
    changes inside the beat instead of sitting still for 3-4 s.
    A free mystery music bed plays under the whole episode, mixed
    low under the voices. NO mouth is drawn:
    a drawn mouth was tried twice and landed in the wrong place
    both times (on the chest, then above the real lips / under the
    beak), so it was removed rather than shipped broken;
  * captions burn in the speaker's name in their colour.

HONEST LIMITS (do not oversell this):
  * There is NO lip-sync and NO drawn mouth. A drawn mouth flap
    was tried twice and landed in the wrong place both times, so
    it was removed on 2026-12-03 rather than shipped broken.
    There is also NO eye blink: the eye positions face detection
    gave were as unreliable as the mouth positions, and a blink
    lid drawn even slightly off the eyes would look as bad as the
    mouth did. It was dropped, not shipped unverified.
  * This is NOT true generated video clips. Free tools cannot
    generate a moving video per beat. What moves is a slow smooth
    drift (zoom + pan), a tiny nod, a smooth punch zoom and a
    slide-in, plus ONE mid-beat cut to a punch-in close-up of the
    SAME scene image — the cut is a reframing, not a second
    generated shot (a generated second shot per beat would double
    the Pollen cost and double the ~10 min keyless-fallback time
    while the Pollen balance is empty). The earlier version's
    tilt/sway/voice-bob made the whole photo shake, so it was
    removed on 2026-12-03 — see _puppet_frame.
  * No gTTS anywhere: it is the flattest free voice and is only
    ever used for throwaway lines. Main characters use expressive
    neural Edge voices only. No paid voice service is used.
  * IMAGES COST POLLEN, AND POLLEN RUNS OUT. Flux costs ~0.002
    Pollen per image, ~12 images per episode, so one episode is
    ~0.024 Pollen; the free Quest Pollen for a first key (0.25)
    covers about 10 episodes. When the balance hits zero the
    authenticated endpoint returns 402 — and on 2026-12-03 that
    hard-failed a whole episode, because the keyed call was the
    only path. Since then gen_image FALLS BACK automatically to
    the free keyless classic endpoint (50 s between images, so a
    12-image episode takes ~10 minutes instead of ~1), and the
    episode COMPLETES instead of failing. The fallback is
    per-episode: each new episode tries the keyed path first
    once, so if the user claims more free Quest Pollen at
    enter.pollinations.ai, the fast path comes back on its own.
    Two fallback-only limits: the keyless endpoint mangles long
    prompts (a ~900-char beat prompt came back as an unrelated
    forest), so the fallback sends a shortened ~350-char prompt
    — tested on-prompt; and it ignores nologo, so fallback
    images carry a small pollinations.ai watermark. The keyed
    path has neither problem. Gemini image is NOT a fallback:
    free Gemini keys have limit 0 for image models (429 that
    never clears).
"""
import os, asyncio, subprocess, base64, math, shutil, time, hashlib
import requests
import numpy as np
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
# Set True for the rest of the current episode once the authenticated
# endpoint fails with 401/402, so the remaining images in the episode
# go straight to the keyless fallback instead of retrying a dead key
# once per image. Reset at the start of every render() call, so each
# new episode tries the fast keyed path first once — if the user has
# claimed more free Quest Pollen since, the fast path comes back.
_KEYED_DEAD = False


class _PollenEmpty(RuntimeError):
    """Authenticated Pollinations is unusable right now: 402 means the
    Pollen balance is empty, 401 means the key was rejected. Either
    way the episode must fall back to the keyless classic endpoint
    instead of hard-failing — see gen_image."""
GEM_IMGS = [x for x in [os.environ.get("GEMINI_IMAGE_MODEL", "")] + ["gemini-3.1-flash-image", "gemini-2.5-flash-image"] if x]
VOICE_OWL = os.environ.get("VOICE_OWL", "en-GB-RyanNeural")
RATE = os.environ.get("VOICE_RATE", "+8%")
STYLE = os.environ.get(
    "ART_STYLE",
    "bright warm clear illustrated storybook art, warm golden light, cosy "
    "and friendly, expressive cute characters with clearly readable faces, "
    "rich detail, painterly, vertical 9:16 composition, never dark, scary, "
    "creepy, horror or violent, no text, no watermark")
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
# Music bed: "Mystery Quirky" by leberch — Pixabay License (free for
# personal and commercial use, no attribution required), 2:25, playful
# detective pizzicato, bright and light, never scary. Direct CDN link,
# no key, no account, no payment. Downloaded ONCE on first render and
# cached in assets/music/ — the mp3 is gitignored and never committed.
# If the download fails (offline, link moved), the episode still renders
# WITHOUT music and logs it clearly — music must never hard-fail an
# episode. Override the URL with MUSIC_BED_URL if the link ever dies.
MUSIC_URL = os.environ.get(
    "MUSIC_BED_URL",
    "https://cdn.pixabay.com/audio/2025/06/06/audio_bc99d5aabf.mp3")
MUSIC_FILE = "mystery-bed.mp3"


def ensure_music():
    """Download the free music bed once, cache it, return its path or None.

    Returns None (and logs) if the download fails — the render then
    goes ahead with voices only. Never raises.
    """
    os.makedirs(f"{A}/music", exist_ok=True)
    path = f"{A}/music/{MUSIC_FILE}"
    if os.path.exists(path) and os.path.getsize(path) > 100000:
        return path
    try:
        r = requests.get(MUSIC_URL, timeout=60)
        if r.status_code != 200 or len(r.content) < 100000:
            raise RuntimeError(f"status {r.status_code}, {len(r.content)} bytes")
        open(path, "wb").write(r.content)
        print(f"[music] downloaded free bed ({len(r.content) // 1024} KB)", flush=True)
        return path
    except Exception as e:
        print(f"[music] bed download failed ({e}) — rendering WITHOUT music", flush=True)
        return None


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
    # NOTE 2026-12-03: the old synthesized drone bed is GONE. It was a low
    # chord drone at volume 0.12 — so quiet the user heard no music at all
    # ("no music, voices only"). The bed is now a real free track, see
    # ensure_music() above; if its download fails the episode renders
    # without music instead of with an inaudible drone.


# ---------- images ----------
def _pollinations_keyed(prompt, seed, out):
    """Authenticated image via gen.pollinations.ai. Needs a free sk_ key.

    Flux is the cheapest healthy flat-rate model: ~0.002 Pollen per
    image, paid from free Quest Pollen (0.25 Pollen for creating your
    first key, more quests in the dashboard) — checked against the
    live model list 2026-12-03, flux.1-schnell is still the cheapest
    known flat-rate healthy image model (z-image-turbo 0.004, FLUX.2
    Klein 0.005; the Microsoft MAI models look cheaper per token but
    are token-priced with an unknown per-image cost, are tuned for
    realistic photos not cartoon scenes, and were not switched to).
    No 45-second per-IP wait on this endpoint. On 401/402 this
    raises _PollenEmpty (NOT a plain error) so gen_image falls back
    to the keyless endpoint instead of failing the episode — on
    2026-12-03 a 402 hard-failed a whole episode because there was
    no fallback after the keyed call.
    """
    from urllib.parse import quote
    r = requests.get(
        "https://gen.pollinations.ai/image/" + quote(prompt[:900]),
        params={"width": 864, "height": 1536, "seed": seed,
                "nologo": "true", "model": POLL_MODEL},
        headers={"Authorization": f"Bearer {POLL_KEY}"},
        timeout=240)
    if r.status_code == 401:
        raise _PollenEmpty(
            "pollinations: 401 - key rejected. Use a secret sk_ key, not pk_")
    if r.status_code == 402:
        raise _PollenEmpty(
            "pollinations: 402 - Pollen balance empty. Claim free Quest "
            "Pollen at enter.pollinations.ai, then retry")
    if r.status_code != 200 or "image" not in r.headers.get("content-type", ""):
        raise RuntimeError(f"pollinations: status {r.status_code} {r.text[:120]}")
    open(out, "wb").write(r.content)


def _classic_prompt(prompt):
    """Shorten a beat prompt for the keyless classic endpoint.

    The classic endpoint mangles very long prompts: a ~900-char beat
    prompt came back as an unrelated dark forest (tested 2026-12-03),
    while a ~280-char prompt with the same content came back on-prompt
    (Leo shocked in the museum hall, empty case in front of him). So
    the fallback sends only the core, ~300 chars, with the character
    description FIRST (the model weights early tokens most — when the
    cast came last, the endpoint drew a marble statue instead of Leo),
    then the visual action, then the setting if it fits, plus a short
    style tail. The keyed endpoint gets the full prompt; only the
    fallback is shortened. NOTE: the classic endpoint also ignores
    nologo — its images carry a small pollinations.ai watermark. That
    is a fallback-only limitation; the keyed path has no watermark.
    Even shortened, classic generations are less reliable than keyed
    flux at matching characters and key objects — the fallback
    guarantees the episode still gets made, not that every fallback
    image is perfectly on-prompt. Claiming more free Quest Pollen
    (fast keyed path) is still the real fix for quality.
    """
    core = prompt
    if "On screen:" in prompt:
        core = prompt.split("On screen:", 1)[1].strip()
    cast, setting = "", ""
    if "Characters:" in core:
        core, cast = core.split("Characters:", 1)
        cast = cast.strip().rstrip(".")
    if "Setting:" in core:
        visual, setting = core.split("Setting:", 1)
        visual, setting = visual.strip().rstrip("."), setting.strip().rstrip(".")
    else:
        visual = core.strip().rstrip(".")
    # Character first, then the action, then the setting if it fits.
    text = ". ".join(p for p in [cast, visual] if p)
    if setting and len(text) < 200:
        text += ". Setting: " + setting
    if len(text) > 300:
        cut = text[:300]
        for sep in (". ", "; "):
            idx = cut.rfind(sep)
            if idx > 150:
                cut = cut[:idx + 1]
                break
        text = cut
    if not text.endswith("."):
        text += "."
    return text + " Illustrated storybook art, wide shot, no text."


def _pollinations_classic(prompt, seed, out):
    """Keyless fallback. 1 image at a time, >=45s apart per IP, else 402.

    Free, no key — but slow: with the 50 s spacing, a 12-image
    episode takes ~10 minutes on this path. That is still far better
    than failing the episode, which is what happened on 2026-12-03
    when the Pollen balance ran out and there was no fallback.
    The classic endpoint is also flaky (a 503 killed the first
    fallback test on 2026-12-03 even though the endpoint was fine
    minutes later), so 5xx responses and connection errors are
    retried up to 3 times with a 45 s pause — a single transient
    503 must not fail the episode either. A 402 (free slot not
    ready) honours Retry-After up to twice, then fails.
    """
    global _LAST_POLL
    from urllib.parse import quote
    prompt = _classic_prompt(prompt)
    wait = 50 - (time.time() - _LAST_POLL)
    if wait > 0:
        time.sleep(wait)
    retries_402 = 0
    last_err = None
    for attempt in range(3):
        _LAST_POLL = time.time()
        try:
            r = requests.get(
                "https://image.pollinations.ai/prompt/" + quote(prompt),
                params={"width": 864, "height": 1536, "seed": seed,
                        "nologo": "true", "model": "flux"},
                timeout=240)
        except requests.RequestException as e:
            last_err = RuntimeError(f"pollinations: classic request failed: {e}")
            if attempt < 2:
                time.sleep(45)
                continue
            raise last_err
        if r.status_code == 402:
            # Too soon for the next free slot: honour Retry-After,
            # up to twice — the free window is sometimes longer
            # than the 50 s spacing (seen 2026-12-03).
            if retries_402 < 2:
                retries_402 += 1
                try:
                    delay = min(int(r.headers.get("Retry-After", "60")), 120)
                except ValueError:
                    delay = 60
                time.sleep(delay + 5)
                continue
            raise RuntimeError(
                "pollinations: status 402 - free slot not ready. "
                "Claim free Quest Pollen at enter.pollinations.ai, "
                "or wait and retry")
        if r.status_code >= 500:
            # Transient server error on the flaky classic endpoint:
            # retry instead of failing the episode on one bad call.
            last_err = RuntimeError(f"pollinations: status {r.status_code}")
            if attempt < 2:
                time.sleep(45)
                continue
            raise last_err
        if r.status_code != 200 or "image" not in r.headers.get("content-type", ""):
            raise RuntimeError(f"pollinations: status {r.status_code}")
        open(out, "wb").write(r.content)
        return
    raise last_err or RuntimeError("pollinations: classic failed")


def gen_image(prompt, seed, out):
    """Generate one image, with a REAL fallback chain.

    1. Authenticated Pollinations (flux, fast, ~0.002 Pollen/image)
       — unless the key is missing or the keyed path already failed
       in this episode.
    2. If the keyed call comes back 401 (key rejected) or 402
       (Pollen balance empty), fall back AUTOMATICALLY to the free
       keyless classic endpoint (50 s between images) and log it
       clearly — the episode completes slowly instead of failing.
       Once the keyed path fails, the rest of the episode goes
       straight to the keyless path (_KEYED_DEAD); a fresh episode
       retries the keyed path first once, so claiming more free
       Quest Pollen brings the fast path back on its own.
    3. Gemini image is only tried if the user explicitly listed
       "gemini" in IMAGE_PROVIDERS — free Gemini keys have limit 0
       for image models (429 that never clears), so it is NOT a
       fallback and is never reached by default.
    """
    global _KEYED_DEAD
    errs = []
    for prov in PROVIDERS:
        try:
            if prov == "pollinations":
                if POLL_KEY and not _KEYED_DEAD:
                    try:
                        _pollinations_keyed(prompt, seed, out)
                    except _PollenEmpty as e:
                        _KEYED_DEAD = True
                        print(f"[img] {e} — falling back to free keyless "
                              f"images for the rest of this episode "
                              f"(50 s between images, ~10 min for a full "
                              f"episode). Claim free Quest Pollen at "
                              f"enter.pollinations.ai to get the fast path "
                              f"back.", flush=True)
                        _pollinations_classic(prompt, seed, out)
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
    """Wide-shot scene prompt for one beat — ALIGNED to the line.

    The picture must show what the character is SAYING in this
    beat, not just the setting. Before 2026-12-03 this prompt used
    only b['scene'] and the cast, and never the line — so the image
    could show anything in the location while the voice said
    something else, and the user called that useless ("one
    character says one thing but visual is another"). Now the
    prompt is built from the beat's "visual" (what is on screen
    during that exact line: who is where, doing what, which object
    is visible, what reaction the speaker shows) plus the scene
    (the setting) and the cast. If the line mentions an object,
    the visual names it, so it is in the picture; if the line is
    a question, the visual shows the speaker looking at the thing
    asked about. Beats with no visual field (old stories) get one
    derived from their line + scene, so they still render aligned.
    The line itself is NOT quoted verbatim in the prompt: quoting
    it made the image model draw objects the line says are ABSENT
    (it drew a crown in the case for "the crown is gone!") and
    render the words as text in the picture. The visual already
    carries the line's meaning, including which objects must be
    present — and for an absent object the visual must describe
    the emptiness WITHOUT naming the missing object, because the
    model latches onto the noun and draws it anyway. The wide-shot
    framing line stays: camera pulled back, whole location
    visible, characters no taller than one third of the frame,
    NOT a close-up, NO giant face. Cast descriptions are repeated
    verbatim every beat so the same characters look like the same
    people in every scene.
    """
    speaker = (b.get("speaker") or "Owl").strip()
    line = (b.get("line") or b.get("narration") or "").strip()
    visual = (b.get("visual") or "").strip()
    if not visual:
        # Old beat with no visual field: derive one from the line +
        # scene so the image still shows what is being said.
        visual = f"{speaker} in the scene, acting out this line: \"{line}\". {b.get('scene', '')}".strip()
    cast_parts = []
    for n in b.get("cast", []):
        if n not in story["cast"]:
            continue
        desc = story["cast"][n]
        if n == "Owl" and "bird" not in desc.lower():
            # The keyless fallback endpoint humanises "Owl" into a man in
            # a brown coat with glasses (seen in a 2026-12-03 test render:
            # the Owl came out as a young man). Say it is a bird, twice,
            # in the cast line itself — the fallback prompt puts the cast
            # first, so this is what the model weights most. Harmless on
            # the keyed path, which already casts the Owl correctly.
            desc = "a wise owl bird detective (an animal bird, NOT a human), " + desc
        cast_parts.append(f"{n}: {desc}")
    cast = "; ".join(cast_parts)
    framing = ("WIDE SHOT, full scene, camera pulled back: show the whole "
               "location and the characters' full bodies inside it, "
               "characters no taller than one third of the frame, the "
               "environment clearly visible. NOT a close-up, NOT a "
               "portrait, NO giant face, no face filling the frame. "
               "Keep every character EXACTLY as described — same hair, "
               "same glasses or no glasses, same clothes and colours in "
               "every shot; do not add or remove glasses, hats or "
               "clothing, do not change anyone's hair or outfit. "
               "NO text, NO words, NO letters anywhere in the image — "
               "the spoken line is heard in the voice, never written "
               "on screen.")
    return (f"{STYLE}. {framing} On screen: {visual}. "
            f"Setting: {b.get('scene', '')}."
            + (f" Characters: {cast}." if cast else ""))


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


# ---------- scene beat: the scene IS the whole beat, no portrait ----------
# NOTE 2026-12-03: the full-screen talking portrait is REMOVED. It filled
# the frame with one giant close-up face and the user rejected it ("why so
# big faces? show proper scenes"). The scene image is now the whole beat.
# No portrait is generated at all, and there is NO inset portrait box —
# that was tried before and came back as a big black box covering the
# scene. Speaker identity is the name chip + coloured caption + voice.
# NOTE 2026-12-03 (mouth): the drawn mouth is REMOVED, on purpose. Face
# detection placed it ~100px above the real lips on Leo (eye-line +
# 0.95*eye-distance is too high for these big-eyed cartoon faces), and a
# human mouth ellipse under the Owl's beak looked like a floating pill in
# the feathers. Drawing a fake mouth on top of a real mouth shows BOTH
# mouths, which looks worse than no drawn mouth at all. Do not re-add a
# drawn mouth unless its position is verified frame-by-frame on a real
# render. Same for motion: the scene moves with a slow smooth drift only
# (see _puppet_frame) — the old voice-synced bob shook the whole photo.

def _audio_openness(mp3_path, n_frames, fps=25, sr=16000):
    """Per-frame voice energy 0..1 from the audio loudness envelope.

    Same approach as the Nov 30 lip-sync pipeline: decode to 16 kHz
    mono, RMS per frame, envelope follower (instant attack, slow
    release), normalised to the 95th percentile. Loud = mouth open.
    This is NOT phoneme-perfect: it knows loudness, not letters.
    NOTE 2026-12-03: the envelope is used ONLY to pick the punch
    moment in _render_scene_beat — it no longer drives any
    per-frame motion, because the voice-synced bob made the whole
    photo shake.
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




def _puppet_frame(big, t, duration, op, punch_t, intro_dir, cut_at=None):
    """One frame of the 2D puppet animation, whole-image only.

    No face coordinates are used anywhere here — the whole scene
    image is tilted, scaled and shifted as one rigid puppet, so
    nothing can land on the wrong part of a face the way the drawn
    mouth did.

    NOTE 2026-12-03 (shake fix): the first puppet version moved the
    whole photo every frame — tilt +/-2 deg oscillating, a 1.3 Hz
    wobble, and a voice-energy bob of up to 7 px that jumped with
    every loudness change. On screen that read as the entire photo
    shaking/wobbling, and the user hated it ("whats that photo
    shaking unnecessarily???"). ALL of that is removed. Motion now
    is SMOOTH, SLOW and MONOTONIC — nothing oscillates, nothing
    follows the voice energy frame to frame, and adjacent frames
    differ by ~1 px at most at the frame edges:
      * slow drift zoom: scale 1.00 -> 1.05, linear across the beat;
      * slow pan: one direction per beat (intro_dir, alternating),
        ~24 px total across the beat, linear;
      * tiny slow nod: one gentle cycle per beat, <=0.4 deg — so
        slow (max ~0.03 deg/frame) it cannot read as shaking;
      * punch zoom: on "!" / "?" lines, a smooth raised-cosine
        bump of +4% over 1.0 s centred on the loudest moment
        (punch_t) — eases in and out, no snap;
      * slide/scale-in: first 0.4 s, the scene slides in ~30 px
        from the side (direction alternates per beat) and settles
        from ~4% zoomed-in, so a speaker change is a transition,
        not a hard cut.
    `op` (per-frame voice energy) is deliberately NOT used for
    motion any more — it only picks the punch moment in
    _render_scene_beat. big is the scene image overscanned to
    1200x2133, so the drift and zoom never expose a black edge.

    NOTE 2026-12-03 (mid-beat cut): a beat used to be ONE still
    picture for 3-4 s with only the slow drift, and the user called
    the episodes unengaging. Now every beat cuts ONCE mid-beat
    (cut_at, ~55% through): the second shot is a punch-in close-up
    of the SAME scene image — scale jumps to ~1.28 and drifts to
    ~1.36, panning the other way — so the picture visibly changes
    inside the beat without generating a second image (a generated
    second shot would double the Pollen cost and double the ~10 min
    keyless-fallback time while the Pollen balance is empty). It is
    a hard cut between two smooth, monotonic moves, not a shake:
    nothing oscillates on either side of the cut.
    """
    # Progress across the beat, 0..1, monotonic.
    u = min(max(t / max(duration, 0.01), 0.0), 1.0)
    if cut_at is not None and t >= cut_at:
        # Second shot: punch-in close-up of the same scene.
        u2 = min(max((t - cut_at) / max(duration - cut_at, 0.01), 0.0), 1.0)
        scale = 1.28 + 0.08 * u2
        tx = -24.0 * (u2 - 0.5) * intro_dir
        ty = -30.0 * u2
        ang = 0.4 * math.sin(2 * math.pi * u2)
    else:
        # Slow drift zoom: 1.00 -> 1.05, linear.
        scale = 1.0 + 0.05 * u
        # Slow pan: one direction per beat, ~24 px total, linear.
        tx = 24.0 * (u - 0.5) * intro_dir
        ty = 0.0
        # Tiny slow nod: one gentle cycle per beat, <=0.4 deg.
        ang = 0.4 * math.sin(2 * math.pi * u)
    th = math.radians(ang)
    # Punch zoom: smooth raised-cosine bump, 1.0 s wide, +4%.
    if punch_t is not None:
        dt = t - punch_t
        if -0.5 <= dt <= 0.5:
            pe = 0.5 * (1.0 - math.cos(2 * math.pi * (dt + 0.5) / 1.0))
            scale *= 1.0 + 0.04 * pe
    # Slide/scale-in, first 0.4 s (cubic ease-out).
    if t < 0.4:
        e = t / 0.4
        ease = 1.0 - (1.0 - e) ** 3
        tx += intro_dir * 30.0 * (1.0 - ease)
        scale *= 1.0 + 0.04 * (1.0 - ease)
    scale = min(max(scale, 0.98), 1.45)
    # Affine: output pixel (x, y) maps to source pixel
    # (a*x + b*y + c, d*x + e*y + f), centre (600, 1066.5) of big.
    co, si = math.cos(th), math.sin(th)
    a, b = co / scale, si / scale
    d, e = -si / scale, co / scale
    c = 600 - a * 540 - b * 960 + tx
    f = 1066.5 - d * 540 - e * 960 + ty
    return big.transform((W, H), Image.AFFINE, (a, b, c, d, e, f),
                         resample=Image.BICUBIC, fillcolor=(0, 0, 0))


def _render_scene_beat(scene_path, mp3_path, duration, speaker, out_mp4,
                       fps=25, punch=False, intro_dir=1):
    """Render one beat as a FULL-SCREEN SCENE (1080x1920).

    scene_path must already be fitted to 1080x1920. The scene is the
    whole visual for the beat — a wide shot of the story happening,
    characters in the environment — with NO portrait anywhere: no
    full-screen talking headshot (removed 2026-12-03, the user
    rejected the giant faces), no inset portrait box (that came
    back as a big black box covering the scene). The speaker is
    identified by the name chip, the coloured caption and their
    voice. NO mouth is drawn. The shot moves with a slow smooth
    drift — see _puppet_frame: slow zoom + one-direction pan, a
    tiny slow nod, a smooth punch zoom on "!" / "?" lines
    (punch=True), and a slide/scale-in (intro_dir +1/-1,
    alternating per beat) — plus one hard mid-beat cut to a
    punch-in close-up of the same scene.
    """
    img = Image.open(scene_path).convert("RGB")
    if img.size != (W, H):
        r = max(W / img.width, H / img.height)
        img = img.resize((math.ceil(img.width * r), math.ceil(img.height * r)), Image.LANCZOS)
        l, t = (img.width - W) // 2, (img.height - H) // 2
        img = img.crop((l, t, l + W, t + H))
    # Overscan for the puppet motion (tilt/zoom/pan): a 1200x2133
    # canvas leaves a margin so no transform exposes a black edge.
    big = img.resize((1200, 2133), Image.LANCZOS)
    colour = _hex_to_rgb(speaker_colour(speaker))
    try:
        font_name = ImageFont.truetype(FONT_PATH, 44)
    except Exception:
        font_name = ImageFont.load_default()
    n_frames = max(1, int(round(duration * fps)))
    openness = _audio_openness(mp3_path, n_frames, fps=fps)
    # Punch moment: the loudest frame in the middle of the line.
    punch_t = None
    if punch:
        lo, hi = n_frames // 4, max(n_frames // 4 + 1, (3 * n_frames) // 4)
        punch_t = float(int(np.argmax(openness[lo:hi])) + lo) / fps
    # Mid-beat cut: one hard cut ~55% through the beat to a punch-in
    # close-up of the same scene, so the picture changes inside the
    # beat instead of sitting still for 3-4 s. Both shots must be at
    # least ~0.9 s or the cut reads as flicker — with MIN_BEAT 2.2 s
    # that is always true.
    cut_at = 0.55 * duration if duration - 0.55 * duration >= 0.9 else None
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "pipe:0",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
           "-pix_fmt", "yuv420p", "-r", str(fps), out_mp4]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n_frames):
            op = float(openness[i])
            frame = _puppet_frame(big, i / fps, duration, op, punch_t, intro_dir, cut_at)
            d = ImageDraw.Draw(frame)
            # Speaker name chip, in the speaker's colour.
            nw = d.textlength(speaker, font=font_name)
            d.rounded_rectangle([20, 20, 20 + nw + 36, 78], radius=16, fill=colour)
            d.text((38, 24), speaker, font=font_name, fill=(255, 255, 255))
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("scene beat ffmpeg failed")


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
    # Groups must never cross a speaker change: the old global chunking
    # could put the last words of one character and the first word of
    # the next in one caption ("Leo: IS GONE LOOK" over the Owl).
    # Chunk each same-speaker run separately instead.
    runs = []
    for w in words:
        sp = w[3] if len(w) > 3 else ""
        if runs and runs[-1][0] == sp:
            runs[-1][1].append(w)
        else:
            runs.append((sp, [w]))
    groups = []
    for _sp, run in runs:
        for i in range(0, len(run), group):
            groups.append(run[i:i + group])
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


# ---------- main render: SCENE-FIRST ----------
# Each beat is ONE clip: the scene image, full-screen, for the whole
# beat, with the speaker's voice over it. No portrait is generated,
# no establishing shot is cut in front of it, and the voice starts
# at the beat start (no delay). Scene-first since 2026-12-03: the
# user rejected the giant-face talking portraits ("why so big
# faces? show proper scenes").
def render(story, wd, out):
    global _KEYED_DEAD
    # Fresh episode: retry the fast keyed image path first once. If it
    # comes back 402/401, gen_image falls back to the free keyless
    # endpoint for the rest of this episode (see _KEYED_DEAD).
    _KEYED_DEAD = False
    ensure_assets()
    seed = abs(hash(story["title"])) % 100000
    voices = assign_voices(story.get("cast", {}))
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
        # Voice and captions start at the beat start — the scene is
        # the whole beat, nothing plays before it.
        words_all += [(t0 + s, t0 + e, tx, speaker) for s, e, tx in w]
        run(["ffmpeg", "-y", "-i", mp3, "-af",
             f"apad=whole_dur={d}",
             "-ar", "44100", "-ac", "1", f"{wd}/{i}.wav"])
        # The scene, full-screen, for the whole beat. Speaker is
        # identified by the name chip + coloured caption + voice —
        # no portrait anywhere, no mouth drawn.
        beat_mp4 = f"{wd}/{i}-scene.mp4"
        _render_scene_beat(img, mp3, d, speaker, beat_mp4,
                           punch=line.rstrip().endswith(("!", "?")),
                           intro_dir=1 if i % 2 == 0 else -1)
        clips.append(beat_mp4)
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
    # Free music bed, downloaded once and cached (see ensure_music).
    # If the download failed, the episode still renders — voices only —
    # instead of failing over music.
    music = ensure_music()
    cmd = ["ffmpeg", "-y", "-i", f"{wd}/video.mp4", "-i", f"{wd}/voice.wav"]
    flt = "[1:a]volume=1.0[v];"
    labels = "[v]"
    n_audio = 1  # voice
    next_in = 2  # next ffmpeg input index
    if music:
        cmd += ["-stream_loop", "-1", "-i", music]
        # Bed sits ~-20 dB under the voice (volume 0.12), fades out in
        # the last second.
        flt += f"[2:a]volume=0.12,afade=t=out:st={t0 - 1:.2f}:d=1[m];"
        labels += "[m]"
        n_audio += 1
        next_in = 3
    else:
        print("[music] no bed — voices only", flush=True)
    for k, (f, ms) in enumerate(sfx):
        cmd += ["-i", f]
        flt += f"[{next_in + k}:a]adelay={ms}|{ms},volume=0.8[s{k}];"
        labels += f"[s{k}]"
        n_audio += 1
    flt += f"{labels}amix=inputs={n_audio}:duration=first:normalize=0,alimiter=limit=0.95[a]"
    cmd += ["-filter_complex", flt, "-vf", "ass=cap.ass", "-map", "0:v", "-map", "[a]", "-t", f"{t0:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-threads", str(T), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out]
    run(cmd, cwd=wd)
    return t0
