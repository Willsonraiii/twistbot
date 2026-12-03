"""Offline smoke test of the render pipeline (no internet, fake images/voice). Needs espeak-ng + ffmpeg."""
import os, sys, shutil, subprocess, tempfile
os.environ.setdefault("TELEGRAM_TOKEN", "x"); os.environ.setdefault("TELEGRAM_CHAT_ID", "1")
import media
IMGS = sys.argv[1] if len(sys.argv) > 1 else "."
def fake_img(prompt, seed, out):
    shutil.copy(f"{IMGS}/s{seed % 8 + 1}.png", out)
def fake_tts(text, voice, out):
    subprocess.run(["espeak-ng", "-s", "165", "-w", out, text], check=True)
    d = media.dur(out); toks = text.split()
    return [(d * k / len(toks), d * (k + 1) / len(toks), t) for k, t in enumerate(toks)]
media.gen_image, media.tts_one = fake_img, fake_tts
story = {"title": "t", "cast": {}, "beats": [
 {"narration": "The baker is stealing his own bread. Or is he?", "scene": "x", "owl": True, "sfx": "sting", "cast": []},
 {"narration": "Every night, the shelves go empty and the door stays locked.", "scene": "x", "sfx": "door", "cast": []},
 {"narration": "The village blames Ravi, the new boy.", "scene": "x", "sfx": "gasp", "cast": []},
 {"narration": "That night, flour covers the floor to catch the thief.", "scene": "x", "sfx": "footsteps", "cast": []},
 {"narration": "Before you judge, ask what you do not know. Who do you think did it?", "scene": "x", "owl": True, "sfx": "ding", "cast": []}]}
wd = tempfile.mkdtemp()
print("seconds", media.render(story, wd, "dev_test.mp4"))
