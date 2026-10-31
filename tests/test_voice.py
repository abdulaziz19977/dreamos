import asyncio
from fastapi.testclient import TestClient
from app import main, voice, db


def client():
    c = TestClient(main.app)
    c.headers["x-token"] = (db.DATA / ".token").read_text().strip() if (db.DATA / ".token").exists() else ""
    return c


def test_stt_engine_and_errors(monkeypatch):
    c = client()
    monkeypatch.setattr(voice, "transcribe", lambda a, l, w: ("ami bhalo achi", "whisper"))
    r = c.post("/api/stt?lang=bn-BD", content=b"x" * 2000)
    assert r.status_code == 200 and r.json()["text"] == "ami bhalo achi"
    assert c.post("/api/stt", content=b"x").json()["text"] == ""
    def boom(a, l, w): raise RuntimeError("no engine")
    monkeypatch.setattr(voice, "transcribe", boom)
    assert c.post("/api/stt", content=b"x" * 2000).status_code == 503


def test_transcribe_falls_back_to_cloud(monkeypatch):
    monkeypatch.setattr(voice, "_has", lambda m: False)
    db.set_setting("key_gemini", "k")
    monkeypatch.setattr(voice, "_gemini_stt", lambda a, l, w: "hello")
    try:
        assert voice.transcribe(b"1", "en-US", 0) == ("hello", "gemini")
    finally:
        db.x("DELETE FROM settings WHERE key='key_gemini'")
    try:
        voice.transcribe(b"1", "en-US", 0); assert False
    except RuntimeError as e:
        assert "speech-to-text" in str(e)


def test_tts_edge_cache_and_browser_fallback(monkeypatch):
    c = client()
    calls = []
    async def fake(text, voice_, rate):
        calls.append(voice_); return b"ID3fakeaudio"
    monkeypatch.setattr(voice, "_has", lambda m: m == "edge_tts")
    monkeypatch.setattr(voice, "_edge", fake)
    r = c.post("/api/tts", json={"text": "salam test unique 1", "lang": "bn-BD"})
    assert r.status_code == 200 and r.content == b"ID3fakeaudio" and calls == ["bn-BD-NabanitaNeural"]
    c.post("/api/tts", json={"text": "salam test unique 1", "lang": "bn-BD"})
    assert len(calls) == 1   # cached
    monkeypatch.setattr(voice, "_has", lambda m: False)
    assert c.post("/api/tts", json={"text": "x", "lang": "en-US"}).status_code == 501
