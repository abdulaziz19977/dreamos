"""Fast chat: streaming words, Gemini model fallback, no extra AI call for plain questions."""
import json
from app import db, providers, streaming, brain


def test_plain_questions_skip_understand():
    assert not brain.looks_like_task("seo ki?")
    assert not brain.looks_like_task("ami kivabe facebook ads banabo?")
    assert brain.looks_like_task("amar site er seo koro")
    assert brain.looks_like_task("~/Projects/shop e bug fix koro")


def test_gemini_model_chain_fast_first():
    m = streaming.gemini_models("simple")
    assert m[0] == "gemini-3.5-flash-lite" and "gemini-3.8-flash" in m and "gemini-3.6-flash" in m
    assert streaming.gemini_models("code")[0] == providers.model_for("gemini", "code")


def test_picked_gemini_model_is_used_for_quick_chat_too():
    old = (db.get_setting("main_provider", "auto"), db.get_setting("model_gemini", "gemini-3.8-flash"))
    db.set_setting("main_provider", "gemini"); db.set_setting("model_gemini", "antigravity-preview-x")
    try:
        assert streaming.gemini_models("simple")[0] == "antigravity-preview-x"
    finally:
        db.set_setting("main_provider", old[0]); db.set_setting("model_gemini", old[1])


def test_stream_falls_back_before_first_word(monkeypatch):
    db.set_setting("key_gemini", "G"); db.set_setting("key_openai", "O")
    def fake(p, system, messages, ws_id=0, task=None):
        if p == "gemini":
            def bad():
                raise RuntimeError("HTTP 503")
                yield ""
            return bad()
        return iter(["Hello ", "Noman"])
    monkeypatch.setattr(streaming, "stream", fake)
    try:
        st = {}
        out = "".join(streaming.stream_with_fallback("gemini", "s", [{"role": "user", "content": "hi"}], status=st))
        assert out == "Hello Noman" and st["provider"] != "gemini" and "503" in st["notes"][0]
    finally:
        db.x("DELETE FROM settings WHERE key IN ('key_gemini','key_openai')")


def test_chat_stream_endpoint(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as m
    db.set_setting("key_gemini", "G")
    monkeypatch.setattr(streaming, "stream", lambda p, s, msgs, ws_id=0, task=None: iter(["DreamLance ", "IT ", "zindabad"]))
    try:
        r = TestClient(m.app).post("/api/chat/stream", json={"ws": 1, "text": "dreamlance ki?"}, headers={"x-token": m.TOKEN})
        evs = [json.loads(l[5:]) for l in r.text.splitlines() if l.startswith("data:")]
        assert [e["d"] for e in evs if e["t"] == "c"] == ["DreamLance ", "IT ", "zindabad"]
        done = evs[-1]
        assert done["t"] == "done" and done["reply"] == "DreamLance IT zindabad" and done["id"]
        row = db.q("SELECT content FROM messages WHERE id=?", (done["id"],), one=True)
        assert row["content"] == "DreamLance IT zindabad"
        r2 = TestClient(m.app).post("/api/chat/stream", json={"ws": 1, "text": "mone rakho test fact"}, headers={"x-token": m.TOKEN})
        e2 = [json.loads(l[5:]) for l in r2.text.splitlines() if l.startswith("data:")]
        assert len(e2) == 1 and e2[0]["t"] == "done" and e2[0]["task_type"] == "memory"
    finally:
        db.x("DELETE FROM settings WHERE key='key_gemini'")
        db.x("DELETE FROM cache")


def test_gemini_sse_parse_and_busy_model_skip(monkeypatch):
    import contextlib, httpx
    calls = []

    class R:
        def __init__(self, code, lines): self.status_code, self._l = code, lines
        def read(self): return b""
        def iter_lines(self): return iter(self._l)

    @contextlib.contextmanager
    def fake_stream(method, url, **kw):
        calls.append(url.split("/models/")[1].split(":")[0])
        if len(calls) == 1:
            yield R(503, [])
        else:
            yield R(200, ['data: {"candidates":[{"content":{"parts":[{"text":"thinking","thought":true},{"text":"Assalamu "}]}}]}', "",
                          'data: {"candidates":[{"content":{"parts":[{"text":"alaikum"}]}}]}'])
    monkeypatch.setattr(httpx, "stream", fake_stream)
    db.set_setting("key_gemini", "G")
    try:
        out = "".join(streaming.stream("gemini", "s", [{"role": "user", "content": "salam"}], 0, "simple"))
        assert out == "Assalamu alaikum" and len(calls) == 2 and calls[0] != calls[1]
    finally:
        db.x("DELETE FROM settings WHERE key='key_gemini'")


def test_gemini_slow_model_switches_and_no_repeat(monkeypatch):
    import contextlib, httpx
    calls = []

    class R:
        status_code = 200
        def __init__(self, lines): self._l = lines
        def read(self): return b""
        def iter_lines(self):
            for l in self._l:
                if l == "TIMEOUT":
                    raise httpx.ReadTimeout("The read operation timed out")
                yield l

    @contextlib.contextmanager
    def fake_stream(method, url, **kw):
        calls.append(url)
        assert kw["timeout"].read <= 30          # first word must come fast, else next model
        yield R(["TIMEOUT"] if len(calls) == 1 else ['data: {"candidates":[{"content":{"parts":[{"text":"ok"}]}}]}'])
    monkeypatch.setattr(httpx, "stream", fake_stream)
    db.set_setting("key_gemini", "G")
    try:
        assert "".join(streaming.stream("gemini", "s", [{"role": "user", "content": "x"}], 0, "code")) == "ok" and len(calls) == 2

        @contextlib.contextmanager
        def mid_fail(method, url, **kw):
            calls.append(url)
            yield R(['data: {"candidates":[{"content":{"parts":[{"text":"half"}]}}]}', "TIMEOUT"])
        monkeypatch.setattr(httpx, "stream", mid_fail)
        calls.clear(); got = []
        try:
            for t in streaming.stream("gemini", "s", [{"role": "user", "content": "x"}], 0, "simple"):
                got.append(t)
        except RuntimeError:
            pass
        assert got == ["half"] and len(calls) == 1     # no second model, no repeated text
    finally:
        db.x("DELETE FROM settings WHERE key='key_gemini'")


def test_help_is_instant_and_lists_everything():
    from fastapi.testclient import TestClient
    import app.main as m
    c = TestClient(m.app)
    for q in ("help", "tmi ki ki korte paro?", "tumi ki ki kaj korte paro", "what can you do"):
        r = c.post("/api/chat", json={"ws": 1, "text": q}, headers={"x-token": m.TOKEN}).json()
        assert r["model"] == "system" and r["task_type"] == "help", q
        for k in ("seo auto", "ship", "google ad", "monitor add", "Telegram", "make my model", "PAUSED"):
            assert k in r["reply"], k
    assert not m.HELP_RE.match("ki ki korte paro amar site e")       # longer sentences still go to the AI
    assert c.get("/api/help", headers={"x-token": m.TOKEN}).json()["text"].startswith("# DreamOS")


def test_agent_catalog_search_and_command():
    from app import agent
    from app.tools import agentfinder
    total, runnable = agentfinder.count()
    assert total >= 120 and runnable >= 20
    top = agentfinder.search("customer support", 3)
    assert any("support" in h["name"].lower() for h in top)
    assert any(h["framework"] == "CrewAI" for h in agentfinder.search("lead score", 3))
    assert agent.detect("agent: customer support") == ("agents", "customer support")
    assert agent.detect("agents - lead score") == ("agents", "lead score")
    assert agent.detect("agent khujo: email") == ("agents", "email")
    out = agent.flow_agents(agent.Run(1, "x"), "xyzqq")
    assert "Kichu pai nai" in out
    assert "MIT" in (agentfinder.SRC.parent / "agents-catalog.NOTICE").read_text()


def test_dreamlance_skills_match_and_writing_jobs_use_them():
    from app import skills, router
    assert [i["name"] for i in skills.match("customer delivery late reply likho", 1)] == ["customer-support-reply"]
    assert skills.match("lead follow up message", 1)[0]["name"] == "lead-followup"
    assert skills.match("product description likho for panjabi", 1)[0]["name"] == "ecom-product-description"
    assert skills.match("customer phone number cloud ai te pathano jabe", 1)[0]["name"] == "customer-data-privacy"
    assert router.classify("meeting notes banao") == "write" and router.classify("hello") == "simple"
