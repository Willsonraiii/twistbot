"""Story generation for Twist & Truth: dialogue-only episodes.

The characters TALK to each other. There is no narrator and no
storyteller voice-over: every beat is one character speaking a line
of dialogue, and the Owl Detective is a character who speaks, not
a narrator. Writes several options, scores them, keeps the best.
"""
import os, json, time, requests

KEY = os.environ.get("GEMINI_API_KEY", "")
MODELS = [m for m in [os.environ.get("GEMINI_MODEL", "")] +
          ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.7-flash", "gemini-2.5-flash", "gemini-3.5-flash-lite"] if m]
_good = None  # remembers the model that worked
MIN_SCORE = float(os.environ.get("MIN_STORY_SCORE", "7.5"))
OPTIONS = int(os.environ.get("STORY_OPTIONS", "3"))

FORMATS = [
    "whodunit: a puzzling crime where the obvious suspect is innocent",
    "what really happened: a strange scene with a surprising, innocent explanation",
    "trap backfires: someone sets a trap and it catches the wrong person",
    "honesty rewarded: a hidden test of character with a twist reveal",
    "misjudged hero: the person everyone blames is secretly the helper",
]

SFX = "none|door|footsteps|gasp|sting|whoosh|thump|ding"


def _stories_from(data):
    """Gemini sometimes returns a bare list instead of {"stories": [...]}.
    Accept both shapes, and never crash with '"list" object has no attribute "get"'. """
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        v = data.get("stories", [])
        return v if isinstance(v, list) else []
    return []


def _scores_from(data):
    """Accept {"scores": [...]} or a bare list of score objects."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        v = data.get("scores", [])
        return v if isinstance(v, list) else []
    return []


def gem(prompt, temp=1.0):
    global _good
    order = ([_good] if _good else []) + [m for m in MODELS if m != _good]
    last = None
    for model in order:
        for attempt in range(3):
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": KEY},
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"responseMimeType": "application/json", "temperature": temp}},
                    timeout=180)
                if r.status_code == 404:          # model name not available: try the next one
                    last = f"{model}: 404 not found"
                    break
                if r.status_code == 429 or r.status_code >= 500:
                    last = f"{model}: {r.status_code} busy/limit"
                    time.sleep(20 * (attempt + 1))
                    continue
                if r.status_code != 200:
                    raise RuntimeError(f"{model}: {r.status_code} {r.text[:200]}")
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                data = json.loads(txt.strip().removeprefix("```json").removesuffix("```").strip())
                _good = model
                return data
            except RuntimeError:
                raise
            except Exception as e:                # bad JSON, network, etc.
                last = f"{model}: {type(e).__name__}"
                time.sleep(5)
    raise RuntimeError(f"Gemini failed: {last}")


def gen_prompt(fmt, past):
    past_txt = "\n".join(f"- {p}" for p in past[:40]) or "- (none yet)"
    return f"""You write 45-second vertical video scripts for the YouTube Shorts channel "Twist & Truth":
original mystery stories with a moral ending, for ALL AGES worldwide (not kids-targeted).
This is DIALOGUE ONLY. There is NO narrator and NO storyteller. Every beat is one character
speaking to another character. The Owl Detective is a character who speaks, not a narrator.
Episode format: {fmt}
Do NOT repeat or resemble these past stories:
{past_txt}

Write {OPTIONS} DIFFERENT story options. Rules for each:
- Totally original. No retelling of famous fables or known stories.
- ENGAGING, not flat: beat 1 is a SHOCKING line of dialogue in the first 2 seconds
  (a gasp, an accusation, a impossible claim) — no setup, no "once upon a time",
  no describing the scene in words. Short punchy lines. A new tension, reaction
  or reveal every 1-2 beats. Characters REACT to each other — surprise, doubt,
  laughter, fear — they do not just state facts one after another.
- 10 to 12 beats. Each beat = ONE character speaking ONE line of 5 to 16 words,
  simple clear English. At least 3 beats must end with "!" or "?" so the delivery
  has energy. Use natural pauses: a short line, then a reaction, not long speeches.
- A fake-out twist first, then the REAL twist. Plant one fair visual clue early
  and pay it off in dialogue.
- Second-to-last beat: the Owl speaks the moral as dialogue, in his own voice
  (for example "Owl: So the real thief was greed all along!"). Last beat: a
  character asks viewers a question ("What would YOU have done?").
- Total dialogue 90 to 120 words.
- Safe for all ages: no gore, violence, sexual content, real people, brands, politics or religion. Suspense, not horror.
- Cast: the Owl Detective plus 2 to 3 other characters (2-4 total). In "cast",
  give each a fixed visual description (age, clothing colors, hair, one distinctive
  feature). Every "speaker" must be a name in "cast". At least 2 different
  characters must speak in the episode.
- "scene" = the SETTING of the shot: where it takes place and the mood
  (a grand museum hall at night, a cosy bakery at dawn). Do not put text in the image.
- "visual" = what is ON SCREEN during that exact line — a concrete, filmable
  description, max 25 words: who is where, doing what, what object is visible,
  what expression or action matches the words. It must be derivable from the
  line itself: if the line mentions an object that IS there (lock, case,
  loaf, key), that object MUST be visible in the visual; if the line is a
  question, the speaker must be shown looking at the thing being asked
  about; if the line is a reaction (shock, accusation, laughter, fear),
  the speaker's body and face must show that reaction. If the line says
  an object is GONE / missing / stolen, the visual shows the EMPTY place
  it was — and must NOT name the missing object at all, because the
  image model latches onto the noun and draws it anyway (it drew a crown
  in an "empty" case). The visual is what the camera shows while the
  line is spoken — if the visual shows something else, the beat is
  useless. The speaker must be visible in the scene, facing the thing they
  are talking about.
- "sfx" is one of: {SFX}. Use sparingly, only at big moments.
Return ONLY JSON:
{{"stories":[{{"title":"max 60 chars, curiosity-driven","twist":"one sentence","moral":"one sentence",
"cast":{{"Owl":"wise owl detective in a brown coat and round glasses","Name":"visual description"}},
"beats":[{{"speaker":"Owl","line":"...","scene":"...","visual":"...","cast":["Owl","Name"],"sfx":"none"}}],
"description":"two engaging lines for the video description","tags":["mystery","story","moral"]}}]}}"""


def _beat_text(b):
    """The spoken text of a beat, new dialogue format or old narration format."""
    if not isinstance(b, dict):
        return ""
    return (b.get("line") or b.get("narration") or "").strip()


def _beat_speaker(story, b):
    if not isinstance(b, dict):
        return ""
    sp = (b.get("speaker") or "").strip()
    if sp:
        return sp
    if b.get("owl"):
        return "Owl"
    cast = story.get("cast") if isinstance(story, dict) else {}
    if isinstance(cast, dict) and cast:
        return next(iter(cast))
    return "Owl"


def score_prompt(stories):
    items = []
    for i, s in enumerate(stories):
        items.append({"i": i, "title": s["title"], "twist": s["twist"],
                      "script": " / ".join(f"{_beat_speaker(s, b)}: {_beat_text(b)}" for b in s["beats"])})
    return f"""You are a strict YouTube Shorts story editor. Score each story 1-10 on:
hook (first 2 seconds — a shocking line of dialogue, not setup), dialogue (do the
characters sound like real people talking to each other, with reactions and energy,
not flat statements?), twist (surprising but fair), pace (no filler), originality,
emotion (satisfying moral).
Be harsh: 7 means good, 9 means excellent. Return ONLY JSON:
{{"scores":[{{"i":0,"hook":0,"twist":0,"pace":0,"originality":0,"emotion":0,"total":0}}]}}
total = average of the six scores.
Stories: {json.dumps(items)}"""


def _derive_visual(story, b):
    """Fallback visual for beats written before the visual field existed
    (old queued stories have only scene + line): derive it from the
    line + scene, so the image prompt still shows what is being said,
    not just the setting. The line itself is quoted in, so any object
    the line mentions is in the prompt and therefore in the picture."""
    sp = _beat_speaker(story, b)
    line = _beat_text(b)
    scene = (b.get("scene") or "").strip()
    base = f"{sp} in the scene, acting out this line: \"{line}\"."
    return f"{base} {scene}" if scene else base


def valid(s):
    """Dialogue-only validation. Old narration-style beats are converted
    to Owl dialogue instead of crashing, so a queued old story still works."""
    try:
        if not isinstance(s, dict):
            return False
        b = s.get("beats")
        if not isinstance(b, list):
            return False
        if not isinstance(s.get("cast", {}), dict):
            s["cast"] = {}
        if not 8 <= len(b) <= 14:
            return False
        s.setdefault("cast", {})
        s.setdefault("tags", [])
        s.setdefault("description", "")
        if "Owl" not in s["cast"]:
            s["cast"]["Owl"] = "wise owl detective in a brown coat and round glasses"
        speakers = set()
        lively = 0
        legacy = 0  # beats converted from old narration format
        for x in b:
            if not isinstance(x, dict):
                return False
            # Backwards compat: an old-style narration beat becomes Owl dialogue.
            if not x.get("line") and x.get("narration"):
                x["line"] = x.pop("narration")
                x["speaker"] = "Owl" if x.pop("owl", False) else x.get("speaker") or "Owl"
                legacy += 1
            if not isinstance(x.get("line"), str) or not isinstance(x.get("scene"), str):
                return False
            line = x["line"].strip()
            words = line.split()
            if not line or not x["scene"].strip() or not 4 <= len(words) <= 18:
                return False
            sp = (x.get("speaker") or "").strip()
            if sp not in s["cast"]:
                return False
            speakers.add(sp)
            # Every beat needs a visual: what is on screen while this
            # exact line is spoken. A beat without one gets it derived
            # from its line + scene, so an old story still renders
            # aligned instead of showing a generic setting.
            if not isinstance(x.get("visual"), str) or not x["visual"].strip():
                x["visual"] = _derive_visual(s, x)
            if line.endswith(("!", "?")):
                lively += 1
            x["cast"] = [n for n in x.get("cast", []) if n in s["cast"]]
            if sp not in x["cast"]:
                x["cast"] = [sp] + x["cast"]
            x["sfx"] = x.get("sfx", "none") if x.get("sfx") in SFX.split("|") else "none"
            x.pop("narration", None)
            x.pop("owl", None)
        # A brand-new dialogue story needs at least 2 speakers. A whole
        # story converted from the old narration format is the one
        # exception: it is all Owl speaking, and it must still render
        # instead of crashing — it just sounds like the Owl telling it.
        if len(speakers) < 2 and legacy != len(b):
            return False
        if lively < 2:
            return False
        return bool(s.get("title")) and bool(s.get("twist"))
    except Exception:
        return False


def make_story(fmt, past):
    """Returns (story, score). Tries up to 2 rounds, keeps the best story seen."""
    best, best_score = None, -1.0
    for _ in range(2):
        stories = [s for s in _stories_from(gem(gen_prompt(fmt, past))) if valid(s)]
        if not stories:
            continue
        try:
            scores = {x["i"]: float(x["total"]) for x in _scores_from(gem(score_prompt(stories), 0.2)) if isinstance(x, dict) and "i" in x and "total" in x}
        except Exception:
            scores = {}
        for i, s in enumerate(stories):
            sc = scores.get(i, 5.0)
            if sc > best_score:
                best, best_score = s, sc
        if best_score >= MIN_SCORE:
            break
    if best is None:
        raise RuntimeError("No valid story produced")
    best["format"] = fmt
    return best, best_score
