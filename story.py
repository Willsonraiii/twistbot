"""Story generation for Twist & Truth: dialogue-only episodes.

The characters TALK to each other. There is no narrator and no
storyteller voice-over: every beat is one character speaking a line
of dialogue, and the Owl Detective is a character who speaks, not
a narrator. TWO-STAGE engine: first 3 distinct premises are
generated (each on a different story engine) and scored, and the
episode is written from the best one — the premise itself must stop
a scroller in 3 seconds. Then several story options are written,
scored, and the best kept, with up to two "sharpen" retries that
demand a twist that REFRAMES the story, not just explains it.
About 1 in 3 episodes is a Part 1 cliffhanger instead of a resolved
story. Stories are for ALL AGES (small kids to older people):
bright, warm, gentle mischief, layered so a kid follows the mystery
and an adult still enjoys the twist.
"""
import os, json, time, random, requests

KEY = os.environ.get("GEMINI_API_KEY", "")
MODELS = [m for m in [os.environ.get("GEMINI_MODEL", "")] +
          ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.7-flash", "gemini-2.5-flash", "gemini-3.5-flash-lite"] if m]
_good = None  # remembers the model that worked
MIN_SCORE = float(os.environ.get("MIN_STORY_SCORE", "7.5"))
OPTIONS = int(os.environ.get("STORY_OPTIONS", "3"))
# About 1 in 3 episodes ends on a cliffhanger ("Part 2 tomorrow").
PART1_CHANCE = float(os.environ.get("PART1_CHANCE", "0.33"))

FORMATS = [
    "whodunit: a puzzling crime where the obvious suspect is innocent",
    "what really happened: a strange scene with a surprising, innocent explanation",
    "trap backfires: someone sets a trap and it catches the wrong person",
    "honesty rewarded: a hidden test of character with a twist reveal",
    "misjudged hero: the person everyone blames is secretly the helper",
]

SFX = "none|door|footsteps|gasp|sting|whoosh|thump|ding"

# Rotating story ENGINES — one is picked per premise, so episodes do
# not all feel like the same shape. The premise stage must use a
# DIFFERENT engine for each of its 3 premises.
ENGINES = [
    "a rule everyone obeys, broken once — and the rule-breaker was right",
    "an object that behaves impossibly — and the impossible thing has a kind, ordinary cause",
    "a character who is not who they seem — the helper was the suspect all along, or the other way round",
    "a kindness that looks like a crime — someone is blamed for doing good in secret",
    "a race against a deadline — something must be solved before the clock runs out, and the solution is not what anyone expects",
]

# Premises that are DONE — never generate these again. The early
# episodes reused them (missing apple, missing crown, switched
# painting) and the user called the content generic. Checked
# case-insensitively against every new premise, plus against the
# past title/twist list the bot passes in.
BANNED_PREMISES = [
    "missing apple", "poisoned apple", "golden apple", "stolen apple",
    "missing crown", "stolen crown", "crown jewel",
    "switched painting", "stolen painting", "missing painting",
    "missing loaf", "stolen loaf", "harvest loaf",
    "glass rose", "sugar candy rose",
    "missing key", "stolen key",
]

_STOPWORDS = set("the a an of to in on and or is was were are be been it its this that with for from by at as he she they we you i his her their our your my me him them not no so but if then when who what where why how".split())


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


def gen_prompt(fmt, past, sharpen=False, premise=None, engine=None, part="final"):
    past_txt = "\n".join(f"- {p}" for p in past[:40]) or "- (none yet)"
    sharpen_txt = ""
    if sharpen:
        sharpen_txt = """
SHARPEN THIS STORY: the last version was too gentle — the twist was soft
and there were no real stakes. The twist must REFRAME what the viewer
thought, not just explain it. It must be one of these shapes:
  * the suspect is innocent for a SURPRISING reason nobody guessed;
  * the clue meant the OPPOSITE of what everyone (and the viewer) assumed;
  * the "victim" did it to THEMSELVES, on purpose, for a good reason.
A twist that only explains ("it was healing nectar") is NOT enough — the
viewer must feel their whole reading of the story flip in one line.
Raise the STAKES too (someone is about to be blamed for something they
did not do, or something precious is about to be lost), and make the
fake-out stronger. Keep it all-ages and gentle — raise the tension,
not the darkness.
"""
    premise_txt = ""
    if premise:
        premise_txt = f"""
PREMISE (chosen as the strongest of 3 — this IS the story, do not drift
away from it):
"{premise}"
Story engine: {engine or "pick the one that fits the premise best"}.
Every beat must serve this premise. The premise is the hook: the first
line of the episode must make a stranger understand it in 3 seconds.
"""
    part_txt = ""
    if part == "1":
        part_txt = """
THIS IS A PART 1 CLIFFHANGER — do NOT resolve the story and do NOT
deliver the moral:
  * The story builds to the twist REVEAL and stops there: the last beat
    is the reveal landing ("It was YOU all along?!") with NO explanation
    yet, and the beat before it is a character asking viewers a question
    ("Who do YOU think did it?").
  * There is NO moral beat and NO "moral" field — set "moral" to "".
  * The title MUST end with "(Part 1)". The "description" must say the
    answer comes in the next episode.
  * The twist reveal must be strong enough that the viewer NEEDS Part 2:
    a name, a face, or a fact that changes everything — not a vague tease.
"""
    else:
        part_txt = """
THIS IS A COMPLETE STORY (part "final"):
  * Second-to-last beat: the Owl speaks the moral as dialogue, in his own voice
    (for example "Owl: So the real thief was greed all along!"). Last beat: a
    character asks viewers a question ("What would YOU have done?").
"""
    return f"""You write 45-second vertical video scripts for the YouTube Shorts channel "Twist & Truth":
original mystery stories with a moral ending, for ALL AGES worldwide (not kids-targeted).
This is DIALOGUE ONLY. There is NO narrator and NO storyteller. Every beat is one character
speaking to another character. The Owl Detective is a character who speaks, not a narrator.
Episode format: {fmt}
Do NOT repeat or resemble these past stories:
{past_txt}
{sharpen_txt}{premise_txt}{part_txt}
Write {OPTIONS} DIFFERENT story options. Rules for each:
- ALL AGES, small kids to older people: bright, warm and cosy, never dark,
  scary, violent or horror. Gentle mischief only — a missing apple, a
  switched painting, a prank that backfires — never anything violent, no
  death, no crime beyond a prank. The mystery is LAYERED so both ages enjoy
  it: a small kid must be able to follow it (one clear suspect, one clear
  visible clue, simple words, reactions they can read), AND an older viewer
  must still enjoy it (the twist must be genuinely clever, not babyish).
  The moral is simple and warm.
- Totally original. No retelling of famous fables or known stories.
- REAL MYSTERY STRUCTURE — every story must have all of it:
  * Beat 1 is a SHOCKING line of dialogue in the first 2 seconds — a gasp,
    an accusation, an impossible claim — and it MUST end with "!" or "?".
    No setup, no "once upon a time", no describing the scene in words.
  * By beat 3 there is ONE clear suspect AND one fair visible clue (an
    object anyone can see in the picture). The clue is named in the visual
    of the beat where it appears, so the viewer can spot it too.
  * The middle beats build a FAKE-OUT: real evidence that points the WRONG
    way, so the viewer is sure they know who did it — and is wrong.
  * The REAL twist reframes everything in ONE line: the thing that looked
    bad was innocent, or the innocent-looking thing was the trick.
  * The Owl Detective appears by beat 3 and ACTIVELY INVESTIGATES: he asks
    a sharp question, points at the clue, examines something. He NEVER just
    arrives at the end to deliver the moral — he earns the reveal.
  * Short punchy lines. A new tension, reaction or reveal every 1-2 beats.
    Characters REACT to each other — surprise, doubt, laughter, fear —
    they do not just state facts one after another.
- 10 to 12 beats. Each beat = ONE character speaking ONE line of 5 to 16 words,
  simple clear English. At least 3 beats must end with "!" or "?" so the delivery
  has energy. Use natural pauses: a short line, then a reaction, not long speeches.
- Total dialogue 90 to 120 words.
- Safe for all ages: no gore, violence, sexual content, real people, brands, politics or religion. Suspense, not horror.
- Cast: the Owl Detective plus 2 to 3 other characters (2-4 total). In "cast",
  give each a fixed visual description that NEVER changes between beats:
  age + gender in plain words (old man, young woman, little boy), hair
  style + colour, glasses (wears them / does NOT wear them — say it
  explicitly), top + its colour, one distinctive feature. Example: "old
  man, grey hair, green vest, NO glasses, brown trousers". Every "speaker"
  must be a name in "cast". At least 2 different characters must speak in
  the episode.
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
"premise":"the one-line premise this story was written from","part":"final" or "1",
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
        # Part shape: a Part 1 cliffhanger must end on the twist reveal
        # with NO moral and "(Part 1)" in the title — the explanation
        # comes in Part 2. A complete story must HAVE a moral (spoken
        # second-to-last). Old stories have no "part" field and default
        # to "final".
        part = s.get("part") or "final"
        if part not in ("1", "2", "final"):
            part = "final"
        s["part"] = part
        if part == "1":
            if (s.get("moral") or "").strip():
                return False
            if "(Part 1)" not in (s.get("title") or ""):
                return False
            if not _beat_text(b[-1]).rstrip().endswith(("!", "?")):
                return False
        else:
            if not (s.get("moral") or "").strip():
                return False
        # NEW stories must hook in beat 1 and bring the Owl in early to
        # investigate: a story where the Owl only shows up at the end to
        # deliver the moral is the gentle, unengaging shape the user
        # rejected on 2026-12-03. Fully-legacy stories (every beat
        # converted from old narration) are exempt — they are all Owl
        # already, and must still render instead of crashing.
        if legacy != len(b):
            if not _beat_text(b[0]).rstrip().endswith(("!", "?")):
                return False
            if not any(_beat_speaker(s, x) == "Owl" for x in b[:3]):
                return False
        return bool(s.get("title")) and bool(s.get("twist"))
    except Exception:
        return False


def _stem(w):
    """Light stemmer so "paintings switch places" matches the banned
    "switched painting": strip the plural first, then -ing/-ed.
    Applied on both sides, so both forms reduce the same way."""
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]  # paintings -> painting
    if len(w) > 5 and w.endswith("ing"):
        w = w[:-3]  # painting -> paint
    elif len(w) > 4 and w.endswith("ed"):
        w = w[:-2]  # switched -> switch
    return w


def _content_words(text):
    """Lowercased stemmed content words of a string (stopwords dropped),
    for repeat detection."""
    import re
    return {_stem(w) for w in re.findall(r"[a-z]+", (text or "").lower())
            if w not in _STOPWORDS and len(w) > 2}


def _premise_is_repeat(premise, past):
    """True if the premise reuses a banned premise or closely resembles
    a past story (title/twist). `past` is the bot's list of
    "title - twist" strings. A banned phrase counts when ALL its
    content words appear in the premise (stemmed), so "paintings
    switch places" still matches the banned "switched painting"."""
    low = (premise or "").lower()
    for banned in BANNED_PREMISES:
        if banned in low:
            return True
        if _content_words(banned) and _content_words(banned) <= _content_words(premise):
            return True
    words = _content_words(premise)
    if not words:
        return True
    for entry in past or []:
        if len(words & _content_words(entry)) >= 3:
            return True
    return False


def premise_prompt(fmt, past):
    past_txt = "\n".join(f"- {p}" for p in past[:40]) or "- (none yet)"
    engines_txt = "\n".join(f"{i + 1}. {e}" for i, e in enumerate(ENGINES))
    banned_txt = ", ".join(BANNED_PREMISES)
    return f"""You invent premises for the YouTube Shorts channel "Twist & Truth":
original mystery stories with a moral, dialogue-only, for ALL AGES.
A premise is ONE sentence a stranger understands in 3 seconds — and it
must make them NEED to know what happens next. If it does not stop a
scroller, it is a bad premise. "Someone lost an apple" is a bad premise.
"A baker's loaves all rise into the shape of a face nobody knows" is a
good one. Think WEIRD, SPECIFIC, VISUAL — a strange rule, an impossible
object, a person who is not who they seem.

Story engines — use a DIFFERENT one for each premise:
{engines_txt}

Do NOT repeat or resemble these past stories:
{past_txt}
NEVER use these done premises (or anything close to them):
{banned_txt}
Rules for each premise:
- One sentence, max 25 words, plain English a kid understands.
- Original: no famous fables, no retellings, nothing from the past list.
- All ages: bright and warm, gentle mischief only, never dark, scary,
  violent or horror.
- It must contain a mystery with a twist IN IT: a rule, an impossibility,
  or a suspicion — not just a nice situation.
- Also give, for each premise, the hook line: the shocking first line of
  dialogue the episode would open with (must end with "!" or "?").
Return ONLY JSON:
{{"premises":[{{"premise":"...","engine":1,"hook":"..."}},
{{"premise":"...","engine":2,"hook":"..."}},
{{"premise":"...","engine":3,"hook":"..."}}]}}"""


def premise_score_prompt(premises):
    items = [{"i": i, "premise": p["premise"], "hook": p.get("hook", "")}
             for i, p in enumerate(premises)]
    return f"""You are a strict YouTube Shorts editor. Score each premise 1-10 on:
stop (would a stranger stop scrolling on this in 3 seconds?), originality
(have you seen this a hundred times, or is it fresh?), twist_potential
(does it hide a twist that REFRAMES the story — the suspect innocent for
a surprising reason, the clue meaning the opposite, the "victim" doing it
to themselves for a good reason — or only a soft explanation?).
Be harsh: 7 means good, 9 means excellent. Return ONLY JSON:
{{"scores":[{{"i":0,"stop":0,"originality":0,"twist_potential":0,"total":0}}]}}
total = average of the three scores.
Premises: {json.dumps(items)}"""


def _premises_from(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        v = data.get("premises", [])
        return v if isinstance(v, list) else []
    return []


def _pick_premise(fmt, past):
    """STAGE 1 of the story engine: generate 3 distinct premises, score
    them, return (premise, engine) of the best one that is not a repeat.
    Returns (None, None) if anything fails — the caller then falls back
    to the old single-stage path instead of killing the episode."""
    try:
        cands = [p for p in _premises_from(gem(premise_prompt(fmt, past), 1.0))
                 if isinstance(p, dict) and isinstance(p.get("premise"), str)
                 and p["premise"].strip()
                 and not _premise_is_repeat(p["premise"], past)]
        if not cands:
            print("[story] premise stage: no usable premises, falling back", flush=True)
            return None, None
        try:
            scores = {x["i"]: float(x["total"]) for x in
                      _scores_from(gem(premise_score_prompt(cands), 0.2))
                      if isinstance(x, dict) and "i" in x and "total" in x}
        except Exception:
            scores = {}
        best_i, best_sc = 0, -1.0
        for i, p in enumerate(cands):
            sc = scores.get(i, 5.0)
            print(f"[story] premise {i + 1} score {sc:.1f}: {p['premise'][:80]}", flush=True)
            if sc > best_sc:
                best_i, best_sc = i, sc
        chosen = cands[best_i]
        eng = ENGINES[(int(chosen.get("engine", best_i + 1)) - 1) % len(ENGINES)]
        print(f"[story] picked premise (score {best_sc:.1f}): {chosen['premise']}", flush=True)
        return chosen["premise"], eng
    except Exception as e:
        print(f"[story] premise stage failed ({type(e).__name__}), falling back", flush=True)
        return None, None


def _try_round(fmt, past, sharpen, best, best_score, premise=None, engine=None, part="final"):
    """One generate+score round. Returns (best, best_score) updated."""
    stories = [s for s in _stories_from(gem(gen_prompt(fmt, past, sharpen, premise, engine, part))) if valid(s)]
    if not stories:
        return best, best_score
    try:
        scores = {x["i"]: float(x["total"]) for x in _scores_from(gem(score_prompt(stories), 0.2)) if isinstance(x, dict) and "i" in x and "total" in x}
    except Exception:
        scores = {}
    for i, s in enumerate(stories):
        sc = scores.get(i, 5.0)
        if sc > best_score:
            best, best_score = s, sc
    return best, best_score


def make_story(fmt, past):
    """Returns (story, score). TWO-STAGE engine:

    STAGE 1 — premises: generate 3 distinct premises (different
    engines), score them, write the episode from the best one. The
    premise is the hook: if it would not stop a scroller, it never
    becomes a story. If the premise stage fails, fall back to the
    old single-stage path instead of killing the episode.
    STAGE 2 — stories: up to 2 generate+score rounds from the
    winning premise, keeping the best. About 1 in 3 episodes is a
    Part 1 cliffhanger (no moral, twist reveal + viewer question,
    "Part 2 tomorrow") instead of a resolved story.
    The bar is enforced for real: if the best story is still below
    MIN_SCORE, up to TWO sharpen rounds run (the sharpen prompt
    demands a REFRAME twist, not just an explanation) and the better
    story wins. The best story is still returned even if it stays
    below the bar (the bot must keep producing episodes) — but the
    low score is logged as LOW, so a weak story is visible instead
    of quiet.
    """
    part = "1" if random.random() < PART1_CHANCE else "final"
    premise, engine = _pick_premise(fmt, past)
    best, best_score = None, -1.0
    for rnd in range(2):
        best, best_score = _try_round(fmt, past, False, best, best_score, premise, engine, part)
        print(f"[story] round {rnd + 1} best score {best_score:.1f}", flush=True)
        if best_score >= MIN_SCORE:
            break
    for sharp in range(2):
        if best is None or best_score >= MIN_SCORE:
            break
        print(f"[story] best score {best_score:.1f} < {MIN_SCORE} — sharpen retry {sharp + 1}/2", flush=True)
        best, best_score = _try_round(fmt, past, True, best, best_score, premise, engine, part)
        print(f"[story] after sharpen {sharp + 1} best score {best_score:.1f}", flush=True)
    if best is None:
        raise RuntimeError("No valid story produced")
    if best_score < MIN_SCORE:
        print(f"[story] LOW score {best_score:.1f} < {MIN_SCORE} — sending anyway: '{best['title']}'", flush=True)
    best["format"] = fmt
    best.setdefault("premise", premise or "")
    # Trust the story's own shape: valid() already enforced that the
    # ending matches the part the story declares. If Gemini disobeyed
    # the requested part and wrote a resolved story, it ships as a
    # resolved story — never stamp "1" on a story that resolves.
    best["part"] = best.get("part") or "final"
    return best, best_score
