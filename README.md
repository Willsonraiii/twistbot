# Twist & Truth Bot

Makes 45-second mystery-with-a-moral Shorts, sends them to you on Telegram, uploads the approved ones to YouTube.

**Flow:** Gemini writes 3 dialogue stories -> best one chosen -> AI scene image per beat + one tight headshot per character -> each beat opens with a 0.7 s establishing shot of the scene, then cuts to the speaker's headshot full-screen, mouth moving with their words -> speaker-coloured captions, sound effects and music -> Telegram Approve/Reject -> scheduled YouTube upload. Episodes run about 50 seconds (45 s of dialogue + the scene shots). There is no portrait box pasted over a scene — the scene and the talking head never overlap.

**Dialogue, not narration:** there is no narrator or storyteller. Every beat is one character speaking a short, punchy line of dialogue to another character — the Owl Detective speaks too, he does not narrate. Stories open with a shocking line in the first 2 seconds, with a reaction or reveal every 1-2 beats, a fake-out twist then the real twist, and the moral spoken as dialogue by the Owl. Each character has a distinct free Edge TTS voice with its own pitch and rate (no gTTS — it is too flat for main characters), so nobody sounds robotic. See `story.py` and `media.py` for the exact rules.

**Honest limits:** the mouth is a loudness-driven flap, NOT phoneme-perfect lip-sync — it opens with the voice loudness, it does not know which letter is being said. This is NOT true generated video clips: free tools cannot generate a moving video per beat. What moves is the mouth, a small head bob, and the scene zoom/pan. The mouth is placed only where a face detector actually found a face (OpenCV Haar for human faces, iris detection for the Owl's beak) — if no face is found, no mouth is drawn at all, rather than a mouth guessed onto a chest. That needs `opencv-python-headless` (pinned to 4.10 in requirements.txt — 5.x removed the Haar cascades); if it is missing, portraits still render with head bob and zoom, just no mouth.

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
- Drop royalty-free music into `assets/music/` and sound effects into `assets/sfx/` (names: door, footsteps, gasp, sting, whoosh, thump, ding).
- After about 20 uploads, check YouTube retention graphs and tune the prompts in `story.py`.

## Troubleshooting
- **"image failed" / Pollinations 402:** Pollen balance is empty. Claim free Quest Pollen at enter.pollinations.ai, then retry. **401:** the key is wrong - use a secret `sk_` key, not a `pk_` key. Without a key the bot falls back to the keyless endpoint, which only allows 1 image every 45+ seconds, so an episode takes much longer.
- **Gemini image 429:** free Gemini API keys have 0 quota for image models (`limit: 0`), so Gemini is no longer tried for images by default. Do not set `IMAGE_PROVIDERS=gemini` unless billing is enabled.
- **Gemini 429 errors:** free daily limit reached. Lower `GEN_PER_DAY`.
- **Captions look wrong on Windows:** install the DejaVu Sans font, or use WSL.
- **Upload goes private:** new Google API projects may force private until audited. Publish manually or request the audit.
- **Smoke test without internet:** `python3 dev_test.py <folder with s1..s8.png>` (needs espeak-ng).

## Rules to stay monetizable
Original stories only, vary the plots, approve every video, no gore or real people, keep the Owl and style consistent.
