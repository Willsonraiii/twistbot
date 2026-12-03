"""Twist & Truth bot: story -> video -> Telegram approval -> scheduled YouTube upload."""
import os
# load settings.env (or .env) from the project folder
for _name in ("settings.env", ".env"):
    _env = os.path.join(os.path.dirname(os.path.abspath(__file__)), _name)
    if os.path.exists(_env):
        for _l in open(_env, encoding="utf-8"):
            _l = _l.strip()
            if _l and not _l.startswith("#") and "=" in _l:
                _k, _v = _l.split("=", 1)
                if _v.strip():
                    os.environ.setdefault(_k.strip(), _v.strip())
import json, time, sqlite3, shutil, tempfile, datetime, logging
import requests
import story as ST
import media as MD

D = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
TG = os.environ["TELEGRAM_TOKEN"]
CHAT = str(os.environ["TELEGRAM_CHAT_ID"])
HOURS = [int(h) for h in os.environ.get("UPLOAD_HOURS", "11,17,21").split(",")]
PRIVACY = os.environ.get("UPLOAD_PRIVACY", "public")
GEN_PER_DAY = int(os.environ.get("GEN_PER_DAY", "4"))
QUEUE_MAX = int(os.environ.get("QUEUE_MAX", "8"))
MIN_FREE_GB = float(os.environ.get("MIN_FREE_GB", "1.5"))
SYNTHETIC_FLAG = os.environ.get("MARK_SYNTHETIC", "false").lower() == "true"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("twistbot")
for p in ("tmp", "videos"):
    os.makedirs(f"{D}/{p}", exist_ok=True)
db = sqlite3.connect(f"{D}/bot.db")
db.executescript("""
create table if not exists stories(id integer primary key autoincrement, title text, twist text, fmt text, score real, created real);
create table if not exists videos(id integer primary key autoincrement, path text, title text, descr text,
  tags text, status text, created real);
""")
offset, force_new = 0, False


def tg(method, files=None, **kw):
    return requests.post(f"https://api.telegram.org/bot{TG}/{method}", data=kw, files=files, timeout=180).json()


def notify(text):
    try:
        tg("sendMessage", chat_id=CHAT, text=text[:3900])
    except Exception as e:
        log.warning("notify failed: %s", e)


def free_gb():
    return shutil.disk_usage(D).free / 1e9


def count(where, *a):
    return db.execute(f"select count(*) from videos where {where}", a).fetchone()[0]


def can_generate():
    return (count("status in ('pending','approved')") < QUEUE_MAX
            and count("created > ?", time.time() - 86400) < GEN_PER_DAY
            and free_gb() > MIN_FREE_GB)


# ---------- generation ----------
def generate():
    n = db.execute("select count(*) from stories").fetchone()[0]
    fmt = ST.FORMATS[n % len(ST.FORMATS)]
    past = [f"{r[0]} - {r[1]}" for r in db.execute("select title,twist from stories order by id desc limit 40")]
    story, score = ST.make_story(fmt, past)
    log.info("Story '%s' score %.1f", story["title"], score)
    wd = tempfile.mkdtemp(dir=f"{D}/tmp")
    try:
        out = f"{D}/videos/ep{int(time.time())}.mp4"
        secs = MD.render(story, wd, out)
    finally:
        shutil.rmtree(wd, ignore_errors=True)
    title = story["title"][:85] + " #shorts"
    descr = (f"{story.get('description', '')}\n\nWhat's your guess? Tell us in the comments!\n\n"
             "#shorts #mystery #story #moral #twist")
    db.execute("insert into stories(title,twist,fmt,score,created) values(?,?,?,?,?)",
               (story["title"], story["twist"], fmt, score, time.time()))
    cur = db.execute("insert into videos(path,title,descr,tags,status,created) values(?,?,?,?,?,?)",
                     (out, title, descr, json.dumps(story.get("tags", [])), "pending", time.time()))
    db.commit()
    kb = {"inline_keyboard": [[{"text": "Approve", "callback_data": f"ok:{cur.lastrowid}"},
                               {"text": "Reject", "callback_data": f"no:{cur.lastrowid}"}]]}
    cap = (f"{story['title']}\n{secs:.0f}s | score {score:.1f}\nTwist: {story['twist']}\n"
           f"Moral: {story.get('moral', '')}")[:1000]
    with open(out, "rb") as f:
        tg("sendVideo", chat_id=CHAT, caption=cap, reply_markup=json.dumps(kb), files={"video": f})


# ---------- Telegram ----------
def poll():
    global offset, force_new
    r = tg("getUpdates", offset=offset, timeout=20, allowed_updates=json.dumps(["callback_query", "message"]))
    for u in r.get("result", []):
        offset = u["update_id"] + 1
        cb = u.get("callback_query")
        if cb and str(cb["from"]["id"]) == CHAT:
            act, vid = cb["data"].split(":")
            row = db.execute("select path,status from videos where id=?", (vid,)).fetchone()
            if row and row[1] == "pending":
                if act == "ok":
                    db.execute("update videos set status='approved' where id=?", (vid,))
                else:
                    db.execute("update videos set status='rejected' where id=?", (vid,))
                    if os.path.exists(row[0]):
                        os.remove(row[0])
                db.commit()
            tg("answerCallbackQuery", callback_query_id=cb["id"], text="Approved" if act == "ok" else "Rejected")
            tg("editMessageReplyMarkup", chat_id=CHAT, message_id=cb["message"]["message_id"],
               reply_markup=json.dumps({"inline_keyboard": []}))
        m = u.get("message")
        if m and str(m["chat"]["id"]) == CHAT:
            txt = m.get("text", "")
            if txt.startswith("/status"):
                c = dict(db.execute("select status,count(*) from videos group by status").fetchall())
                notify(f"Videos: {c}\nFree disk: {free_gb():.1f} GB")
            elif txt.startswith("/new"):
                force_new = True
                notify("Generating a new episode now...")


# ---------- YouTube upload ----------
def upload(row):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    tok = f"{D}/token.json"
    cred = Credentials.from_authorized_user_file(tok)
    if cred.expired and cred.refresh_token:
        cred.refresh(Request())
        open(tok, "w").write(cred.to_json())
    yt = build("youtube", "v3", credentials=cred, cache_discovery=False)
    status = {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}
    if SYNTHETIC_FLAG:
        status["containsSyntheticMedia"] = True
    body = {"snippet": {"title": row[2][:100], "description": row[3], "categoryId": "24",
                        "tags": json.loads(row[4] or "[]")[:15]}, "status": status}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(row[1], chunksize=1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def maybe_upload():
    now = datetime.datetime.now()
    slot = now.strftime("%Y-%m-%d-%H")
    sf = f"{D}/last_slot.txt"
    last = open(sf).read().strip() if os.path.exists(sf) else ""
    if now.hour not in HOURS or slot == last:
        return
    open(sf, "w").write(slot)
    row = db.execute("select id,path,title,descr,tags from videos where status='approved' order by created limit 1").fetchone()
    if not row:
        return
    try:
        vid = upload(row)
        db.execute("update videos set status='uploaded' where id=?", (row[0],))
        db.commit()
        if os.path.exists(row[1]):
            os.remove(row[1])
        notify(f"Uploaded: https://youtu.be/{vid}")
    except Exception as e:
        notify(f"Upload failed: {e}")


def main():
    global force_new
    MD.ensure_assets()
    notify("Twist & Truth bot started")
    last_gen, fails = 0.0, 0
    while True:
        try:
            poll()
        except Exception as e:
            log.warning("poll error: %s", e)
            time.sleep(5)
        try:
            maybe_upload()
            auto = fails < 3 and time.time() - last_gen > 600 and can_generate()
            if force_new or auto:
                if force_new:
                    fails = 0
                force_new = False
                last_gen = time.time()
                try:
                    generate()
                    fails = 0
                except Exception as e:
                    fails += 1
                    log.error("generate failed (%d): %s", fails, str(e)[:300])
                    if fails == 1:
                        notify(f"Generation failed: {str(e)[:300]}")
                    elif fails == 3:
                        notify("Failed 3 times, so I paused automatic generation. Fix the problem, then send /new.")
        except Exception as e:
            log.exception("loop error: %s", e)


if __name__ == "__main__":
    main()
