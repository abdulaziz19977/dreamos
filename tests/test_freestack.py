"""Free AI stack: Groq / Z.ai / Cloudflare / OpenRouter slots picked by task, daily free limits, busy providers skipped, Groq Whisper."""
import httpx
import pytest
from app import db, providers, router, cloudslots, voice


@pytest.fixture
def stack():
    for k in ("key_cloud", "cloud_base", "cloud_slots", "cloud_slot_order", "cloud_usage", "key_claude", "key_anthropic", "key_openai", "main_provider"):
        db.x("DELETE FROM settings WHERE key=?", (k,))
    cloudslots._cool.clear(); cloudslots._use.clear(); providers._busy.clear()
    db.set_setting("key_gemini", "G")
    cloudslots.save({"name": "groq", "preset": "groq", "key": "gk"})
    cloudslots.save({"name": "zai", "preset": "zai", "key": "zk"})
    cloudslots.save({"name": "cloudflare", "preset": "cloudflare", "key": "ck", "account": "a" * 32})
    yield
    for k in ("cloud_slots", "cloud_usage", "key_gemini"):
        db.x("DELETE FROM settings WHERE key=?", (k,))
    for n in ("groq", "zai", "cloudflare"):
        db.x("DELETE FROM settings WHERE key=?", (f"key_cloudslot_{n}",))
    cloudslots._cool.clear(); cloudslots._use.clear(); providers._busy.clear()


def test_presets_fill_model_and_cloudflare_account(stack):
    ss = {s["name"]: s for s in cloudslots.slots()}
    assert ss["groq"]["model"] == "openai/gpt-oss-120b" and ss["zai"]["model"] == "glm-4.7-flash"
    assert ss["cloudflare"]["base"] == "https://api.cloudflare.com/client/v4/accounts/" + "a" * 32 + "/ai/v1"
    with pytest.raises(ValueError):
        cloudslots.save({"name": "cf2", "preset": "cloudflare", "key": "x", "account": "nope"})
    assert cloudslots.free_only()


def test_slots_ordered_by_task(stack):
    assert [s["name"] for s in cloudslots.ordered(0, "code")][0] == "zai"
    assert [s["name"] for s in cloudslots.ordered(0, "simple")][0] == "groq"


def test_router_free_coder_first_gemini_for_bangla(stack):
    assert router.choose("code", 0)[0] == "cloud"          # Z.ai codes, Gemini's free quota kept for chat
    assert router.choose("write", 0)[0] == "gemini"        # Gemini writes the best Bangla
    providers._busy["gemini"] = 9e18
    assert router.choose("write", 0)[0] == "cloud"         # Gemini busy -> straight to the free stack


def test_daily_limit_skips_slot_and_429_retry_after(stack, monkeypatch):
    calls = []
    def fake(s, model, system, msgs):
        calls.append(s["name"])
        if s["name"] == "zai":
            raise httpx.HTTPStatusError("429", request=httpx.Request("POST", "https://x"),
                                        response=httpx.Response(429, headers={"retry-after": "30"}, text="limit"))
        return ("ok", 10, 5)
    monkeypatch.setattr(cloudslots, "_post", fake)
    assert cloudslots.call("s", [{"role": "user", "content": "x"}], 0, task="code")[0] == "ok"
    assert calls[:2] == ["zai", "groq"] and 25 <= cloudslots._cool["zai"] - __import__("time").time() <= 31
    assert cloudslots.public_usage()["groq"]["req"] == 1 and cloudslots.public_usage()["groq"]["tok"] == 15
    cloudslots._usage()["slots"]["groq"] = {"req": 1000, "tok": 0}
    calls.clear(); cloudslots._cool.clear()
    cloudslots.call("s", [{"role": "user", "content": "x"}], 0, task="simple")
    assert calls[0] == "cloudflare"                        # Groq's free requests for today are used up


def test_busy_provider_tried_last(stack, monkeypatch):
    seen = []
    def fake_call(p, system, messages, ws_id=0, task=None, model=None):
        seen.append(p)
        if p == "gemini":
            raise RuntimeError("Gemini x: HTTP 503")
        return ("hi", 1, 1)
    monkeypatch.setattr(providers, "call", fake_call)
    providers.call_with_fallback("gemini", "s", [{"role": "user", "content": "x"}], 0, "write")
    assert seen == ["gemini", "cloud"] and providers.is_busy("gemini")
    seen.clear()
    providers.call_with_fallback("gemini", "s", [{"role": "user", "content": "x"}], 0, "write")
    assert seen == ["cloud"]                                # no second wait on the busy Gemini


def test_groq_whisper_listens(stack, monkeypatch):
    sent = {}
    class R:
        def raise_for_status(self): pass
        def json(self): return {"text": "আজ কাল মিটিং"}
    def post(url, timeout=None, headers=None, data=None, files=None):
        sent.update(url=url, auth=headers["Authorization"], lang=data["language"], name=files["file"][0]); return R()
    monkeypatch.setattr(voice, "_has", lambda m: False)
    monkeypatch.setattr(voice.httpx, "post", post)
    assert voice.transcribe(b"ID3audio", "bn-BD", 0) == ("আজ কাল মিটিং", "groq")
    assert sent == {"url": "https://api.groq.com/openai/v1/audio/transcriptions", "auth": "Bearer gk", "lang": "bn", "name": "speech.mp3"}
