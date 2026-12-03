# Twist & Truth Bot

Makes 45-second mystery-with-a-moral Shorts, sends them to you on Telegram, uploads the approved ones to YouTube.

**Flow:** Gemini writes 3 stories -> best one chosen -> AI image per beat -> neural voice -> word-highlight captions,
sound effects and music -> Telegram Approve/Reject -> scheduled YouTube upload.

## 1. Get the keys (free)
- **Gemini:** aistudio.google.com -> Get API key.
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
edit settings.env: TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, GEMINI_API_KEY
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
- `VOICE_NARRATOR`, `VOICE_OWL`, `VOICE_RATE` change voices and speed. `ART_STYLE` changes the look of every image.
- `IMAGE_PROVIDERS=pollinations,gemini` tried in order. `MARK_SYNTHETIC=true` marks uploads as AI-generated.

## 5. Make it better
- Replace `assets/owl.png` with a nicer transparent-PNG owl (generate one, remove background).
- Drop royalty-free music into `assets/music/` and sound effects into `assets/sfx/` (names: door, footsteps, gasp, sting, whoosh, thump, ding).
- After about 20 uploads, check YouTube retention graphs and tune the prompts in `story.py`.

## Troubleshooting
- **"image failed":** the free image service may be busy or changed. Retry, or set `IMAGE_PROVIDERS=gemini` (needs a Gemini plan that allows images).
- **Gemini 429 errors:** free daily limit reached. Lower `GEN_PER_DAY`.
- **Captions look wrong on Windows:** install the DejaVu Sans font, or use WSL.
- **Upload goes private:** new Google API projects may force private until audited. Publish manually or request the audit.
- **Smoke test without internet:** `python3 dev_test.py <folder with s1..s8.png>` (needs espeak-ng).

## Rules to stay monetizable
Original stories only, vary the plots, approve every video, no gore or real people, keep the Owl and style consistent.
