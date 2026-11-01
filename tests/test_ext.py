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
