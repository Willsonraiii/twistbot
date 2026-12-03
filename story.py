"""Story generation for Twist & Truth: writes several options, scores them, keeps the best."""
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
Narrator: the Owl Detective, witty, dramatic, with short punchlines.
Episode format: {fmt}
Do NOT repeat or resemble these past stories:
{past_txt}

Write {OPTIONS} DIFFERENT story options. Rules for each:
- Totally original. No retelling of famous fables or known stories.
- Beat 1 is the Owl speaking a shocking or puzzling hook (first 2 seconds must grab attention).
- 10 to 12 beats. Each beat = ONE short narration line of 8 to 14 words, simple clear English, one new visual per beat.
- Rising tension: something goes wrong or is revealed every 1-2 beats.
- A fake-out twist first, then the REAL twist. Plant one fair visual clue early and pay it off.
- Second-to-last beat: the Owl says the moral in one sentence. Last beat: the Owl asks viewers to comment their guess or opinion (a question).
- Total narration 90 to 120 words.
- Safe for all ages: no gore, violence, sexual content, real people, brands, politics or religion. Suspense, not horror.
- 2 to 4 recurring characters. In "cast", give each a fixed visual description (age, clothing colors, hair, one distinctive feature).
- "scene" = a vivid visual description of the shot (setting, action, mood, camera angle). Do not put text in the image.
- "sfx" is one of: {SFX}. Use sparingly, only at big moments.
Return ONLY JSON:
{{"stories":[{{"title":"max 60 chars, curiosity-driven","twist":"one sentence","moral":"one sentence",
"cast":{{"Name":"visual description"}},
"beats":[{{"narration":"...","scene":"...","cast":["Name"],"owl":false,"sfx":"none"}}],
"description":"two engaging lines for the video description","tags":["mystery","story","moral"]}}]}}"""


def score_prompt(stories):
    items = []
    for i, s in enumerate(stories):
        items.append({"i": i, "title": s["title"], "twist": s["twist"],
                      "script": " / ".join(b["narration"] for b in s["beats"])})
    return f"""You are a strict YouTube Shorts story editor. Score each story 1-10 on:
hook (first 2 seconds), twist (surprising but fair), pace (no filler), originality, emotion (satisfying moral).
Be harsh: 7 means good, 9 means excellent. Return ONLY JSON:
{{"scores":[{{"i":0,"hook":0,"twist":0,"pace":0,"originality":0,"emotion":0,"total":0}}]}}
total = average of the five scores.
Stories: {json.dumps(items)}"""


def valid(s):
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
        for x in b:
            if not isinstance(x, dict):
                return False
            if not isinstance(x.get("narration"), str) or not isinstance(x.get("scene"), str):
                return False
            if not x["narration"].strip() or not x["scene"].strip() or len(x["narration"].split()) > 24:
                return False
        s.setdefault("cast", {})
        s.setdefault("tags", [])
        s.setdefault("description", "")
        for x in b:
            x["cast"] = [n for n in x.get("cast", []) if n in s["cast"]]
            x["sfx"] = x.get("sfx", "none") if x.get("sfx") in SFX.split("|") else "none"
            x["owl"] = bool(x.get("owl"))
        b[0]["owl"] = True
        b[-1]["owl"] = True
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
