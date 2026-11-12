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
    assert r.status_code == 200 and r.content == b"ID3fakeaudio" and calls == ["bn-BD-PradeepNeural"]
    c.post("/api/tts", json={"text": "salam test unique 1", "lang": "bn-BD"})
    assert len(calls) == 1   # cached
    monkeypatch.setattr(voice, "_has", lambda m: False)
    assert c.post("/api/tts", json={"text": "x", "lang": "en-US"}).status_code == 501


def test_bangla_spoken_like_a_bangladeshi():
    from app import bn_speech
    n = bn_speech.normalize
    assert n("২, client meeting, 4:30 PM।") == "দুই, client meeting, বিকাল সাড়ে চারটা।"
    assert n("কাল 4tay meeting, ৩টা কাজ") == "কাল চারটায় meeting, তিনটা কাজ"
    assert n("#2 Backup — 10:45 PM") == "দুই নম্বর Backup, রাত পৌনে এগারোটা"
    assert n("১১ নভেম্বর ২০২৬") == "এগারো নভেম্বর দুই হাজার ছাব্বিশ"
    assert n("৳1,500 আর 50%") == "এক হাজার পাঁচশো টাকা আর পঞ্চাশ পার্সেন্ট"
    assert n("1:30 PM") == "দুপুর দেড়টা" and bn_speech.words(125000) == "এক লাখ পঁচিশ হাজার"


def test_voice_text_has_no_latin_or_digits(monkeypatch):
    monkeypatch.setattr(voice, "_fast_ai", lambda t, ws=0: None)
    out = voice.bn_for_voice("আজ তোমার ১টা কাজ আছে। ১, Backup check, 10:00 PM।", 1)
    assert out == "আজ তোমার একটা কাজ আছে। এক, ব্যাকআপ চেক, রাত দশটা।"


def test_gemini_voice_wav_and_edge_fallback(monkeypatch):
    import base64 as b64
    c = client()
    db.set_setting("key_gemini", "G"); db.set_setting("tts_engine_bn", "gemini")
    monkeypatch.setattr(voice, "_has", lambda m: m == "edge_tts")
    monkeypatch.setattr(voice, "_fast_ai", lambda t, ws=0: None)
    seen = {}
    class R:
        def raise_for_status(self): pass
        def json(self): return {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": b64.b64encode(b"\0\0" * 50).decode()}}]}}]}
    def post(url, json=None, headers=None, timeout=None):
        seen["url"], seen["text"] = url, json["contents"][0]["parts"][0]["text"]; return R()
    monkeypatch.setattr(voice.httpx, "post", post)
    try:
        r = c.post("/api/tts", json={"text": "ami valo achi gemini unique", "lang": "bn-BD"})
        assert r.status_code == 200 and r.content[:4] == b"RIFF" and r.headers["content-type"] == "audio/wav"
        assert "tts" in seen["url"] and "Bangladeshi" in seen["text"] and "আমি ভালো আছি" in seen["text"]
        def bad(*a, **k): raise RuntimeError("429")
        monkeypatch.setattr(voice.httpx, "post", bad)
        async def fake(text, v, rate): return b"ID3edge"
        monkeypatch.setattr(voice, "_edge", fake)
        assert c.post("/api/tts", json={"text": "fallback unique kaj", "lang": "bn-BD"}).content == b"ID3edge"
    finally:
        db.set_setting("tts_engine_bn", "edge"); db.x("DELETE FROM settings WHERE key='key_gemini'")


def test_english_words_said_the_bangladeshi_way():
    from app import banglish
    b = banglish.to_bangla
    assert b("Ei software ta download kore install koro") == "এই সফটওয়্যার টা ডাউনলোড করে ইনস্টল করো"
    assert b("PDF invoice, CEO meeting") == "পিডিএফ ইনভয়েস, সিইও মিটিং"
    w = banglish.word
    assert w("marketing") == "মার্কেটিং" and w("doctor") == "ডক্টর" and w("class") == "ক্লাস" and w("quality") == "কোয়ালিটি"
    assert w("payment") == "পেমেন্ট" and w("application") == "অ্যাপ্লিকেশন" and w("customer") == "কাস্টমার"
    assert w("kal") == "কাল" and w("rat") == "রাত"          # Banglish still wins over English look-alikes


def test_stt_moves_to_next_gemini_model_when_busy(monkeypatch):
    db.set_setting("key_gemini", "G")
    urls = []
    class R:
        def __init__(self, code): self.status_code = code
        def raise_for_status(self): pass
        def json(self): return {"candidates": [{"content": {"parts": [{"text": "আমি ভালো আছি"}]}}]}
    def post(url, timeout=None, headers=None, json=None):
        urls.append(url); return R(503 if len(urls) == 1 else 200)
    monkeypatch.setattr(voice.httpx, "post", post)
    try:
        assert voice._gemini_stt(b"ID3xxxx", "bn-BD", 1) == "আমি ভালো আছি" and len(urls) == 2
        assert voice.audio_mime(b"ID3x") == "audio/mpeg" and voice.audio_mime(b"RIFFxxxx") == "audio/wav"
    finally:
        db.x("DELETE FROM settings WHERE key='key_gemini'")


def test_voice_accent_check(monkeypatch):
    c = client()
    db.set_setting("key_gemini", "G")
    monkeypatch.setattr(voice, "_fast_ai", lambda t, ws=0: None)
    monkeypatch.setattr(voice, "synth", lambda t, l, ws=0: (b"ID3a", "edge"))
    monkeypatch.setattr(voice, "_gemini_stt", lambda a, l, ws, mime=None, prompt=None: '{"heard":"আজ","accent_score":8,"english_words_score":7,"wrong":["meeting -> মিটিন"]}')
    try:
        r = c.post("/api/voice/check", json={"ws": 1}).json()["results"]
        assert len(r) == 3 and r[0]["accent_score"] == 8 and "চারটা" in r[0]["spoken"] and r[0]["wrong"]
    finally:
        db.x("DELETE FROM settings WHERE key='key_gemini'")


def test_voice_streams_while_it_is_made(monkeypatch):
    import sys, types
    c = client()
    monkeypatch.setattr(voice, "_has", lambda m: m == "edge_tts")
    made = []
    class Comm:
        def __init__(self, text, v, rate=None): made.append(text)
        async def stream(self):
            for part in (b"ID3a", b"bb", b"cc"):
                yield {"type": "audio", "data": part}
    monkeypatch.setitem(sys.modules, "edge_tts", types.SimpleNamespace(Communicate=Comm))
    j = c.post("/api/tts/prep", json={"text": "ami valo achi stream unique", "lang": "bn-BD"}).json()
    assert j["spoken"].startswith("আমি ভালো আছি") and j["url"].startswith("/voice/stream/") and not j["cached"]
    r = c.get(j["url"])          # no token needed: one-off id
    assert r.status_code == 200 and r.content == b"ID3abbcc" and r.headers["content-type"] == "audio/mpeg"
    j2 = c.post("/api/tts/prep", json={"text": "ami valo achi stream unique", "lang": "bn-BD"}).json()
    assert j2["cached"] and c.get(j2["url"]).content == b"ID3abbcc" and len(made) == 1
    assert c.get("/voice/stream/" + "0" * 32).status_code == 404 and c.get("/voice/stream/xyz").status_code == 404
