"""Checks which Gemini models work with your key. Run: python3 test_gemini.py"""
import os, requests
for line in open("settings.env", encoding="utf-8"):
    if line.startswith("GEMINI_API_KEY="):
        key = line.split("=", 1)[1].strip()
print("Key length:", len(key), "| starts with:", key[:3] if key else "EMPTY")
for m in ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.7-flash", "gemini-2.5-flash", "gemini-3.5-flash-lite"]:
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                          params={"key": key}, timeout=60,
                          json={"contents": [{"parts": [{"text": "Say hi"}]}]})
        print(m, "->", r.status_code, r.text[:160].replace("\n", " "))
    except Exception as e:
        print(m, "->", type(e).__name__)
