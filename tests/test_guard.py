"""Gopon data guard: secrets never leave, customer details masked for free AIs, private work only to safe AIs."""
import pytest
from app import db, providers, guard, cloudslots, router


@pytest.fixture
def env():
    for k in ("key_cloud", "cloud_base", "cloud_slots", "cloud_usage", "key_openai", "key_anthropic", "gemini_paid", "privacy_guard", "ws_private_1", "main_provider"):
        db.x("DELETE FROM settings WHERE key=?", (k,))
    cloudslots._cool.clear(); cloudslots._use.clear(); providers._busy.clear()
    db.set_setting("key_gemini", "G")
    yield
    for k in ("cloud_slots", "key_gemini", "ws_private_1", "gemini_paid", "privacy_guard"):
        db.x("DELETE FROM settings WHERE key=?", (k,))
    for n in ("groq", "zai"):
        db.x("DELETE FROM settings WHERE key=?", (f"key_cloudslot_{n}",))
    providers._busy.clear()


def capture(monkeypatch):
    sent = []
    def raw(p, system, messages, ws_id=0, task=None, model=None):
        sent.append((p, system, [m["content"] for m in messages], cloudslots.SAFE_ONLY.get()))
        return ("Thik ache, [PHONE-1] e call korbo", 1, 1)
    monkeypatch.setattr(providers, "_raw_call", raw)
    return sent


def test_secrets_never_leave_and_customer_details_masked(env, monkeypatch):
    sent = capture(monkeypatch)
    msg = "Rahim er number 01712345678. Amar woo key sk-live-ABCDEFGHIJKLMNOP1234 ar password: hunter2xyz"
    text, _, _ = providers.call("gemini", "sys", [{"role": "user", "content": msg}], 0)
    p, _, contents, _ = sent[0]
    assert "01712345678" not in contents[0] and "sk-live" not in contents[0] and "hunter2xyz" not in contents[0]
    assert "[PHONE-1]" in contents[0] and "[SECRET-" in contents[0]
    assert text == "Thik ache, 01712345678 e call korbo"           # the answer gets the real number back
    def echo(p, system, messages, ws_id=0, task=None, model=None):
        return (messages[-1]["content"].replace("password", "PASSWORD"), 1, 1)
    monkeypatch.setattr(providers, "_raw_call", echo)
    back, _, _ = providers.call("gemini", "sys", [{"role": "user", "content": "API_KEY=abc123secretvalue\nDEBUG=1"}], 0)
    assert back.startswith("API_KEY=abc123secretvalue")          # rewritten code keeps the real value (AI only saw [SECRET-1])
    sent.clear()
    monkeypatch.setattr(providers, "_raw_call", lambda p, s_, m, *a, **k: (sent.append((p, s_, [x["content"] for x in m], None)) or ("ok", 1, 1)))
    providers.call("local", "sys", [{"role": "user", "content": msg}], 0)
    assert "hunter2xyz" in sent[0][2][0]                            # the local AI on this PC sees everything


def test_private_work_only_to_safe_ai(env, monkeypatch):
    sent = capture(monkeypatch)
    with pytest.raises(guard.Blocked):
        providers.call("gemini", "s", [{"role": "user", "content": "gopon: client er contract details"}], 0)
    db.set_setting("ws_private_1", "1")
    with pytest.raises(guard.Blocked):
        providers.call("gemini", "s", [{"role": "user", "content": "ei project er plan"}], 1)
    db.set_setting("gemini_paid", "1")
    providers.call("gemini", "s", [{"role": "user", "content": "ei project er plan"}], 1)
    assert sent and sent[-1][0] == "gemini"


def test_customer_list_counts_as_private(env):
    rows = "\n".join(f"Customer {i}: 0171234567{i}" for i in range(4))
    assert guard.level([{"role": "user", "content": rows}]) == "private"
    assert guard.level([{"role": "user", "content": "SEO ki?"}]) == "normal"


def test_private_goes_to_trusted_cloud_slot_only(env, monkeypatch):
    sent = capture(monkeypatch)
    cloudslots.save({"name": "groq", "preset": "groq", "key": "gk"})
    cloudslots.save({"name": "zai", "preset": "zai", "key": "zk"})
    providers.call("cloud", "s", [{"role": "user", "content": "gopon: salary sheet"}], 0)
    assert sent[-1][3] is True                                         # SAFE_ONLY was on during the call
    tok = cloudslots.SAFE_ONLY.set(True)
    try:
        assert [s["name"] for s in cloudslots.ordered(0, "code")] == ["groq"]     # Z.ai is not trusted
    finally:
        cloudslots.SAFE_ONLY.reset(tok)
    cloudslots.set_trusted("zai", True)
    assert guard.slot_trusted(next(s for s in cloudslots.slots() if s["name"] == "zai"))


def test_nothing_safe_gives_clear_message(env, monkeypatch):
    capture(monkeypatch)
    with pytest.raises(RuntimeError) as e:
        providers.call_with_fallback("gemini", "s", [{"role": "user", "content": "gopon: amar bank er tottho"}], 0, "write")
    assert "safe ai" in str(e.value).lower() and "Groq" in str(e.value)


def test_guard_can_be_turned_off(env, monkeypatch):
    sent = capture(monkeypatch)
    db.set_setting("privacy_guard", "0")
    providers.call("gemini", "s", [{"role": "user", "content": "password: hunter2xyz"}], 0)
    assert "hunter2xyz" in sent[-1][2][0]


def test_streaming_chat_is_guarded(env, monkeypatch):
    from app import streaming
    seen = {}
    def fake_stream(p, system, messages, ws_id=0, task=None):
        seen["text"] = messages[-1]["content"]
        yield "Ok, [PHO"
        yield "NE-1] e call dibo"
    monkeypatch.setattr(streaming, "stream", fake_stream)
    st = {}
    out = "".join(streaming.stream_with_fallback("gemini", "s", [{"role": "user", "content": "01812345678 e call dao"}], 0, "simple", status=st))
    assert "01812345678" not in seen["text"] and out == "Ok, 01812345678 e call dibo" and "lukiye" in st["guard"]
