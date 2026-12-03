# Twist & Truth Bot

Makes 45-second mystery-with-a-moral Shorts, sends them to you on Telegram, uploads the approved ones to YouTube.

**Flow:** Gemini writes 3 premises, scores them, and writes 3 dialogue stories from the best one -> best one chosen (score gate enforced: below 7.5 triggers up to two "sharpen" retries that demand a twist that REFRAMES the story) -> one AI scene image per beat -> each beat shows the scene full-screen while the character speaks in their own voice, with a smooth slow drift only (slow zoom + one-direction pan, tiny slow nod, slide-in when the speaker changes — no zoom jumps, no cuts, no shake: the mid-beat punch-in cut and "!" punch zoom were removed 2026-12-03 after the user called them unnecessary zooming/shaking) -> speaker-coloured captions, sound effects and a free mystery music bed under the whole episode -> Telegram Approve/Reject -> scheduled YouTube upload. Episodes run about 45 seconds of dialogue. There is no portrait anywhere: no full-screen talking headshot and no portrait box pasted over a scene — the scene IS the visual, the speaker is identified by the name chip, the coloured caption and their voice.

**Scene-first visuals (2026-12-03):** every beat's image is a WIDE SHOT of the story happening — the whole location visible, the characters in it at full-body / three-quarter size doing the action in the line. The old version filled the frame with one giant close-up face per beat and the user rejected it ("why so big faces? show proper scenes"), so the talking portraits were removed entirely: no portrait is generated, no headshot is shown. The scene prompt repeats the cast descriptions verbatim every beat so the same characters look like the same people in every scene.

**Voice, story and visual must connect (2026-12-03):** every beat now carries a "visual" — a concrete description of what is on screen during that exact line (who is where, doing what, which object is visible, what reaction the speaker shows). The image prompt is built from the beat's visual + setting, so the picture shows what is being said: if the line asks about the lock, the speaker is shown looking at the lock; if the line says something is gone, the visual shows the empty place it was. Before this, the prompt used only the generic scene description and never the line, so the visual could show something else while the voice said another thing — useless. The line itself is deliberately NOT quoted in the image prompt: quoting it made the model draw objects the line says are missing (a crown in the "empty" case) and render the words as text in the image — and for an absent object the visual must describe the emptiness without naming the missing object, because the model latches onto the noun and draws it anyway. Beats from old stories with no visual get one derived from their line + scene in `story.valid()`, so they still render aligned.

**Dialogue, not narration:** there is no narrator or storyteller. Every beat is one character speaking a short, punchy line of dialogue to another character — the Owl Detective speaks too, he does not narrate. Stories open with a shocking line in the first 2 seconds, with a reaction or reveal every 1-2 beats, a fake-out twist then the real twist, and the moral spoken as dialogue by the Owl. Each character has a distinct free Edge TTS voice with its own pitch and rate (no gTTS — it is too flat for main characters), so nobody sounds robotic. See `story.py` and `media.py` for the exact rules.

**Engaging, all ages (2026-12-03):** the user watched the "golden apple" episode and said the story and visuals weren't engaging — he was right: the twist was soft, the Owl only arrived at the end, each picture sat still for 3-4 seconds, and there was no audible music. Fixed in three places. **Story:** real mystery structure is now enforced — beat 1 is a shocking question or accusation, one clear suspect and one visible clue by beat 3, a fake-out pointing the wrong way, the real twist reframing everything in one line, and the Owl appears by beat 3 and actively investigates (asks a question, points at the clue) instead of just delivering the moral. The 7.5 score gate is enforced with sharpen retries when the best story scores below it. **Pacing:** the picture moves with a slow smooth drift only — the mid-beat punch-in cut and "!" punch zoom added the same day were removed the same day after the user called them unnecessary zooming/shaking. **Music:** a real free mystery bed — "Mystery Quirky" by leberch, Pixabay License, no attribution required — is downloaded once from a direct CDN link, cached in `assets/music/` (gitignored, never committed), and mixed ~-20 dB under the voices, fading out in the last second; if the download fails the episode still renders without music. Everything is all-ages: bright, warm, cosy storybook visuals, gentle mischief only, layered so a small kid follows the mystery (clear suspect, clear clue, simple words) and an older viewer still enjoys a genuinely clever twist.

**High-tier stories (2026-12-04):** the user watched the viral Roblox "In this town..." videos (1.4M and 2.1M likes) and said: do not copy them bit for bit, but the content must be proper audience-pulling, engaging, and HIGH TIER — the early stories were too generic (a missing apple, a soft twist). The story engine is now two-stage: Gemini first writes 3 DISTINCT premises (each on a different engine — a rule broken once, an impossible object, a character who is not who they seem, a kindness that looks like a crime, a race against a deadline), scores them on stop-the-scroll power, originality and twist potential, and the episode is written from the best one. Done premises are banned outright (missing/poisoned apple, missing/stolen crown, switched/stolen painting, missing loaf, glass rose) and new premises are also checked against the last 40 aired stories, so nothing repeats. The sharpen retry now runs up to twice and must demand a REFRAME twist (the suspect innocent for a surprising reason, the clue meaning the opposite, the "victim" doing it to themselves for a good reason) — a twist that only explains is not enough. About 1 in 3 episodes is a Part 1 cliffhanger (twist reveal, no moral, "(Part 1)" in the title, answer in the next episode); the moral lands in Part 2. There is NO cross-episode memory yet: the bot does not track which Part 1 aired, so a Part 2 follow-up is not generated automatically — that is a later job. A story that stays below 7.5 after retries is still sent (the bot never blocks), but logged as LOW. Lessons taken from the viral videos only: a premise you understand in 3 seconds, a mystery that makes you NEED to know what happens, a twist about someone close, an ending that makes you want the next one. Twist & Truth keeps its own identity: dialogue between characters, Owl + Leo cast, no Roblox copy.

**Honest limits:** there is NO lip-sync and NO drawn mouth. A drawn mouth was tried twice and landed in the wrong place both times — first on the chest, then above the real lips / under the beak — so it was removed on 2026-12-03 rather than shipped broken. Drawing a fake mouth on top of a real mouth shows both mouths. There is also NO eye blink: the eye positions face detection gave were as unreliable as the mouth positions, and a blink lid drawn even slightly off the eyes would look as bad as the mouth did, so it was dropped, not shipped unverified. This is NOT true generated video clips: free tools cannot generate a moving video per beat. What moves is a slow smooth drift (zoom 1.00->1.05 and a one-direction pan of ~24 px across the beat, a tiny nod of <=0.4 degrees, slide-in on speaker changes) and NOTHING else — no zoom jumps, no cuts, no shake. The first puppet version (tilt +/-2 degrees, breathing, voice-synced bob) made the whole photo shake, so it was removed on 2026-12-03 — see `_puppet_frame` in media.py. A mid-beat punch-in cut and a +4% punch zoom on "!" / "?" lines were added the same day and removed the same day after the user called them unnecessary zooming/shaking. The puppet render is CPU-heavy (one affine transform per frame): a 12-second sample took about 70 seconds to render, so a full ~50-second episode takes several minutes to generate. Captions never mix speakers: each caption group stays inside one character's line. Character drift is reduced, not solved: cast descriptions now state hair, glasses yes/no and clothing colours verbatim every beat, but image models still drift — expect glasses or outfits to change occasionally, especially on the keyless fallback path, which also shortens prompts and adds a small watermark.

## 1. Get the keys (free)
- **Gemini:** aistudio.google.com -> Get API key.
- **Pollinations (images, free):** enter.pollinations.ai -> sign in with GitHub/Google -> Keys -> create a secret `sk_` key (not `pk_`). Claim the free Quest Pollen in the dashboard (no card; 0.25 Pollen for creating your first key). Put it in settings.env as `POLLINATIONS_API_KEY`. Flux images cost about 0.002 Pollen each, so 0.25 Pollen is about 125 images.
- **Telegram:** @BotFather -> /newbot -> token. Open your bot and press Start. Message @userinfobot to get your chat ID.
- **YouTube (only needed for auto-upload):**
  1. Create the channel first.
  2. console.cloud.google.com -> new project -> enable "YouTube Data API v3".
  3. OAuth consent screen: External, add yourself as test user, then click "Publish app" (otherwise login expires in 7 days).
  4. Credentials -> OAuth client ID -> Desktop app -> download JSON, rename `client_secret.json`, put it next to `auth_youtube.py`.
  5. On a computer with a browser: `pip install google-auth-oauthlib` then `python auth_youtube.py`. Copy the new `token.json` into `data/`.

Never share keys in chats. Keep them only in `.env`.

## 2. Install and run on your own machine (testing)
**Linux (Mint/Ubuntu) or Windows with WSL (Ubuntu):**
```
sudo apt update && sudo apt install -y ffmpeg fonts-dejavu-core python3-pip
cd twistbot
pip install -r requirements.txt --break-system-packages
edit settings.env: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, GEMINI_API_KEY, POLLINATIONS_API_KEY
python3 bot.py
```
Then in Telegram send `/new`. The first video takes about 3-10 minutes. Other commands: `/status`.
Without `token.json` everything works except the final YouTube upload.

## 3. Install on the VPS (Docker)
```
sudo apt update && sudo apt install -y docker.io docker-compose-plugin
cd twistbot
edit settings.env
mkdir -p data && cp /path/to/token.json data/
docker compose up -d --build
docker compose logs -f
```
No Docker on the VPS? Use the "own machine" steps above and keep it running with `tmux` or a systemd service.

## 4. Settings (.env)
- `UPLOAD_HOURS=11,17,21` upload slots (server local time). `GEN_PER_DAY=4` videos made per day. `QUEUE_MAX=8` max waiting.
- `MIN_STORY_SCORE=7.5` quality bar. `THREADS=1` raise on stronger machines.
- `VOICE_OWL` changes the Owl's voice. There is no narrator voice any more — every other character gets a distinct expressive Edge voice automatically from the pool in `media.py` (deterministic by character name, so the same character always sounds the same). `VOICE_RATE` is no longer used for dialogue; each voice has its own pitch/rate in that pool. `ART_STYLE` changes the look of every image.
- `IMAGE_PROVIDERS=pollinations,gemini` tried in order. `MARK_SYNTHETIC=true` marks uploads as AI-generated.

## 5. Make it better
- Replace `assets/owl.png` with a nicer transparent-PNG owl (generate one, remove background).
- The music bed downloads itself on first render ("Mystery Quirky" by leberch, Pixabay License). To use a different bed, drop any mp3 into `assets/music/` and set `MUSIC_BED_URL` to its direct link — or just replace `mystery-bed.mp3`. Sound effects live in `assets/sfx/` (names: door, footsteps, gasp, sting, whoosh, thump, ding).
- After about 20 uploads, check YouTube retention graphs and tune the prompts in `story.py`.

## Troubleshooting
- **Pollinations 402 (Pollen balance empty) — the episode does NOT fail any more.** Since 2026-12-03 the bot falls back automatically to the free keyless endpoint when the keyed call returns 402 (empty balance) or 401 (key rejected): it logs "Pollen empty — falling back to free keyless images" and keeps going, 50 s between images, so a full episode takes ~10 minutes instead of ~1 minute but still completes. Each new episode retries the fast keyed path first once, so claiming more free Quest Pollen at enter.pollinations.ai brings the fast path back on its own. Flux costs ~0.002 Pollen per image, ~12 images per episode (~0.024 Pollen), so the free 0.25 Quest Pollen covers about 10 episodes — the earlier test renders used a real chunk of it. Two fallback-only limits: the keyless endpoint mangles long prompts, so the fallback sends a shortened ~350-char prompt (tested on-prompt), and it ignores `nologo`, so fallback images carry a small pollinations.ai watermark. **401:** the key is wrong - use a secret `sk_` key, not a `pk_` key. Without a key at all the bot uses the keyless endpoint from the start.
- **Gemini image 429:** free Gemini API keys have 0 quota for image models (`limit: 0`), so Gemini is no longer tried for images by default. Do not set `IMAGE_PROVIDERS=gemini` unless billing is enabled.
- **Gemini 429 errors:** free daily limit reached. Lower `GEN_PER_DAY`.
- **Captions look wrong on Windows:** install the DejaVu Sans font, or use WSL.
- **Upload goes private:** new Google API projects may force private until audited. Publish manually or request the audit.
- **Smoke test without internet:** `python3 dev_test.py <folder with s1..s8.png>` (needs espeak-ng).

## Rules to stay monetizable
Original stories only, vary the plots, approve every video, no gore or real people, keep the Owl and style consistent.
