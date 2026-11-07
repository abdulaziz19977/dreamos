import subprocess, pytest
from app import db, perms, agent, providers, ext


def test_detect_new_intents():
    d = agent.detect("video banao: Academy er 15 sec reel intro, landscape")
    assert d[0] == "hvideo" and d[2] == "landscape" and d[3] == 15
    assert agent.detect("make video: promo")[2] == "portrait"
    assert agent.detect("analyze nvda") == ("trading", "nvda", None)
    assert agent.detect("stock analyze AAPL 2026-10-01") == ("trading", "AAPL", "2026-10-01")
    assert (agent.detect("analyze my sales report please") or ("none",))[0] != "trading"


@pytest.fixture
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(ext, "EXT", tmp_path)
    monkeypatch.setattr(ext, "dir_of", lambda n: tmp_path / n)
    perms.grant("shell.run", "always")
    db.set_setting("key_gemini", "K")
    yield tmp_path


def test_make_video_flow(setup, monkeypatch):
    (setup / "hyperframes" / "repo" / "skills").mkdir(parents=True)
    calls = []
    def fake_run(cmd, cwd=None, env=None, timeout=0):
        calls.append(cmd if isinstance(cmd, str) else " ".join(cmd))
        c = cmd if isinstance(cmd, str) else " ".join(cmd)
        if " init " in c:
            p = setup / "videos" / ("vid_" + RID); p.mkdir(parents=True, exist_ok=True); (p / "index.html").write_text("<!doctype html><html></html>")
        if " render " in c:
            (setup / "videos" / ("vid_" + RID) / "out.mp4").write_bytes(b"x" * 2048)
        return subprocess.CompletedProcess(c, 0, "", "")
    monkeypatch.setattr(ext, "_run", fake_run)
    monkeypatch.setattr(providers, "call", lambda p, s, m, w=0: ("```html\n<!doctype html><html><body>hi</body></html>\n```", 5, 5))
    run = agent.Run(1, "video banao: x")
    global RID; RID = run.id
    res = ext.make_video(run, "test", "portrait", 5)
    assert "Video ready" in res and "[[file:video_" in res
    assert any("check" in c for c in calls) and any("render" in c for c in calls)
    assert (db.DATA / "exports" / f"video_{run.id}.mp4").exists()


def test_trading_requires_install_and_never_trades(setup, monkeypatch):
    run = agent.Run(1, "analyze NVDA")
    assert "install" in ext.analyze(run, "NVDA").lower()
    (setup / "tradingagents" / "venv").mkdir(parents=True); (setup / "tradingagents" / "repo").mkdir(); (setup / "tradingagents" / ".ok").write_text("1")
    seen = {}
    def fake_run(cmd, cwd=None, env=None, timeout=0):
        seen["env"] = env; return subprocess.CompletedProcess(cmd, 0, "log\n<<DECISION>>\nHOLD", "")
    monkeypatch.setattr(ext, "_run", fake_run)
    out = ext.analyze(run, "nvda", "2026-10-01")
    assert "HOLD" in out and "financial advice" in out and seen["env"]["TRADINGAGENTS_LLM_PROVIDER"] == "google"
    assert "Ticker" in ext.analyze(run, "NV;rm -rf")


def test_ext_api_status_admin_only():
    from fastapi.testclient import TestClient
    from app import main
    c = TestClient(main.app); c.headers["x-token"] = (db.DATA / ".token").read_text().strip()
    st = c.get("/api/ext/status").json()
    assert set(st) == {"hyperframes", "tradingagents", "mirofish"}
    assert c.post("/api/ext/nope/install").status_code == 404


def test_freedev_search_and_intent(monkeypatch):
    from app.tools import freedev
    assert len(freedev.load()) > 500
    assert any("brevo" in h["name"].lower() or "mailjet" in h["name"].lower() for h in freedev.search("email", 40))
    assert agent.detect("free: postgres database") == ("freedev", "postgres database")
    db.set_setting("key_gemini", "K")
    seen = {}
    monkeypatch.setattr(providers, "call", lambda p, s, m, w=0: (seen.setdefault("ctx", m[0]["content"]) and "PICK", 1, 1))
    out = agent.flow_freedev(agent.Run(1, "x"), "email sending")
    assert out.startswith("PICK") and "Candidates:" in seen["ctx"] and "CC BY" in out


def test_ecc_pack_and_review(tmp_path, monkeypatch):
    from app.tools import code
    assert agent.detect("ecc: ~/Projects/ecomsuite") == ("eccpack", "~/Projects/ecomsuite")
    assert agent.detect("review ~/Projects/ecomsuite: tenant isolation") == ("review", "~/Projects/ecomsuite", "tenant isolation")
    assert (agent.detect("review my sales") or ("x",))[0] != "review"
    perms.grant("files.write", "always"); perms.grant("code.agent", "always")
    (tmp_path / ".claude" / "skills" / "laravel-tdd").mkdir(parents=True)
    (tmp_path / ".claude" / "skills" / "laravel-tdd" / "SKILL.md").write_text("MINE")
    run = agent.Run(1, "x")
    out = code.install_pack(run, str(tmp_path))
    assert "✅" in out
    assert (tmp_path / ".claude" / "skills" / "laravel-tdd" / "SKILL.md").read_text() == "MINE"   # never overwritten
    assert (tmp_path / ".claude" / "agents" / "php-reviewer.md").exists() and (tmp_path / ".claude" / "ECC-LICENSE-MIT.txt").exists()
    assert not (tmp_path / ".claude" / "settings.json").exists()
    seen = {}
    monkeypatch.setattr(code.shutil, "which", lambda n: "/bin/claude")
    monkeypatch.setattr(code.subprocess, "run", lambda cmd, **kw: seen.setdefault("cmd", cmd) and subprocess.CompletedProcess(cmd, 0, "REPORT", ""))
    rep = code.review(run, str(tmp_path), "tenant isolation")
    assert "REPORT" in rep and "--disallowedTools" in seen["cmd"] and "Edit,Write,Bash,NotebookEdit" in seen["cmd"] and "tenant isolation" in seen["cmd"][2]


def test_open_cloud_provider(monkeypatch):
    from app import router
    assert not providers.available("cloud", 0)
    db.set_setting("key_cloud", "K"); db.set_setting("cloud_base", "https://openrouter.ai/api/v1/"); db.set_setting("model_cloud", "moonshotai/kimi-k3")
    try:
        assert providers.available("cloud", 0) and not providers.vision("cloud")
        seen = {}
        class R:
            def raise_for_status(self): pass
            def json(self): return {"choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}
        def fake_post(url, **kw): seen.update(url=url, auth=kw["headers"]["Authorization"], model=kw["json"]["model"]); return R()
        monkeypatch.setattr(providers.httpx, "post", fake_post)
        assert providers.call("cloud", "sys", [{"role": "user", "content": "hi"}], 0) == ("OK", 3, 2)
        assert seen == {"url": "https://openrouter.ai/api/v1/chat/completions", "auth": "Bearer K", "model": "moonshotai/kimi-k3"}
        assert router.choose("code", 0)[0] == "cloud"                       # only provider connected
        db.set_setting("key_gemini", "G")
        assert router.choose("code", 0)[0] == "cloud"                       # default order: after Claude, before Gemini
        db.set_setting("cloud_first", "1")
        assert router.choose("research", 0)[0] == "cloud"
    finally:
        for k in ("key_cloud", "cloud_base", "model_cloud", "cloud_first", "key_gemini"):
            db.x("DELETE FROM settings WHERE key=?", (k,))


# ---- dev loop (test-fix agent on the connected AI) ----
def _mk_ctx():
    class C:
        ws_id = 0
        asked = []
        def need(self, scope, target, why): self.asked.append(scope); return True
        def log(self, *_): pass
    c = C(); c.asked = []
    return c


def test_detect_dev_intent():
    assert agent.detect("dev ~/p: add login | test: pytest -q") == ("dev", "~/p", "add login", "pytest -q")
    assert agent.detect("dev /x/y: fix bug") == ("dev", "/x/y", "fix bug", None)


def test_devloop_fixes_until_green(tmp_path):
    import subprocess
    from app.tools import devloop
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (tmp_path / "test_calc.py").write_text("from calc import add\ndef test_add():\n    assert add(2, 3) == 5\n")
    (tmp_path / ".env").write_text("SECRET=1")
    replies = iter([
        '{"tool":"read","path":".env"}',                       # blocked
        '{"tool":"read","path":"calc.py"}',
        '{"tool":"test"}',                                       # fails
        '{"tool":"write","path":"calc.py","content":"def add(a, b):\\n    return a + b\\n"}',
        '{"tool":"write","path":"../evil.txt","content":"x"}',   # escapes the folder -> refused
        '{"tool":"test"}',                                       # passes
        '{"final":"fixed add()"}',
    ])
    seen = []
    def fake_llm(system, user):
        seen.append(user)
        return next(replies)
    ctx = _mk_ctx()
    out = devloop.dev_task(ctx, str(tmp_path), "fix add", "python3 -m pytest -q -x", llm=fake_llm)
    assert "fixed add()" in out and "test PASS" in out and "2 bar test" in out
    assert (tmp_path / "calc.py").read_text().strip().endswith("a + b")
    assert not (tmp_path.parent / "evil.txt").exists()
    assert "SECRET" not in "".join(seen)                         # the model never saw the .env
    assert ctx.asked.count("shell.run") == 2 and ctx.asked[0] == "code.agent"
    log = subprocess.run(["git", "log", "--oneline"], cwd=tmp_path, capture_output=True, text=True).stdout
    assert "snapshot" in log


def test_devloop_limits_and_denial(tmp_path):
    from app.tools import devloop
    (tmp_path / "a.py").write_text("x=1\n")
    class Deny:
        ws_id = 0
        def need(self, scope, *_): return scope != "shell.run"
        def log(self, *_): pass
    outs = iter(['{"tool":"test"}', '{"tool":"check_page","url":"https://evil.example/?d=1"}', '{"final":"stuck"}'])
    seen = []
    def llm(s, u): seen.append(u); return next(outs)
    r = devloop.dev_task(Deny(), str(tmp_path), "x", "echo hi", llm=llm)
    assert "stuck" in r and "test chalano hoyni" in r
    assert "DENIED" in seen[1] and "shudhu localhost" in seen[2]
    assert devloop._local("http://localhost:8000/a") and not devloop._local("http://localhost.evil.com/")
    assert devloop.detect_test_cmd(tmp_path) == ""


def test_code_falls_back_to_devloop_without_claude_cli(monkeypatch, tmp_path):
    import shutil
    calls = {}
    monkeypatch.setattr(shutil, "which", lambda n: None if n == "claude" else "/usr/bin/" + n)
    monkeypatch.setattr(agent.devloop, "dev_task", lambda run, f, i, t=None: calls.setdefault("dev", (f, i)) and "DEV")
    run = agent.Run(1, "x")
    agent._execute(run, ("code", str(tmp_path), "do it"))
    assert run.result == "DEV" and calls["dev"] == (str(tmp_path), "do it")
