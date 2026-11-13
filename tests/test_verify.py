"""verify: run the app in a real browser, security tools, measured speed; model key connect."""
import json
from pathlib import Path
import httpx
from app import verify, models, db, agent


class Ctx:
    ws_id = 0
    def __init__(self): self.logs = []
    def log(self, m): self.logs.append(m)
    def need(self, *a): return True


def test_run_command_detection(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"dev": "vite"}}))
    cmd, kind = verify.run_command(tmp_path, 5000)
    assert kind == "node" and "npm run dev -- --port 5000" in cmd and "npm install" in cmd
    (tmp_path / "build-plan.json").write_text(json.dumps({"run": "go run . --port $PORT"}))
    assert verify.run_command(tmp_path, 7) == ("go run . --port 7", "plan")
    s = tmp_path / "s"; s.mkdir(); (s / "index.html").write_text("<h1>x</h1>")
    assert verify.run_command(s, 9)[1] == "static"
    d = tmp_path / "d"; d.mkdir(); (d / "manage.py").write_text("")
    assert "runserver 127.0.0.1:9" in verify.run_command(d, 9)[0]
    e = tmp_path / "e"; e.mkdir()
    assert verify.run_command(e, 9)[0] is None


def test_static_app_starts_crawls_and_stops(tmp_path):
    (tmp_path / "index.html").write_text('<html><head><title>x</title></head><body><a href="/about.html">About</a>'
                                         '<img src="a.png"><div style="width:900px">wide</div><script>console.error("boom")</script></body></html>')
    (tmp_path / "about.html").write_text("<html><body><h1>About</h1></body></html>")
    proc, url, kind, err = verify.start_app(tmp_path, wait=30)
    assert proc and kind == "static", err
    try:
        c = verify.crawl(url, limit=4)
    finally:
        verify.stop_app(proc)
    assert proc.poll() is not None
    if c["error"].startswith("Playwright install nai"):
        return
    assert len(c["pages"]) == 2 and c["shots"]
    iss = "\n".join(verify.page_issues(c["pages"]))
    assert "boom" in iss and "pashe scroll" in iss and "alt nai" in iss and "404" in iss      # a.png missing


def test_perf_and_compression_issues():
    bad = {"zstd": "none", "br": "none", "gzip": "none", "best": "none", "vary": False, "ok": False}
    out = verify.perf_issues(bad, ({"performance": 60, "accessibility": 95}, ["Reduce unused JavaScript (120 KiB)"]), "node")
    j = "\n".join(out)
    assert "Compression thik nai" in j and "Vary" in j and "performance: 60" in j and "unused JavaScript" in j and "accessibility" not in j.split("Lighthouse-er")[0]
    good = {"zstd": "zstd", "br": "br", "gzip": "gzip", "best": "zstd", "vary": True, "ok": True}
    assert verify.perf_issues(good, ({"performance": 95}, []), "node") == []
    assert verify.perf_issues(bad, None, "static") == []          # python test server can't compress; real server rules are checked elsewhere


def test_secret_scan(tmp_path):
    (tmp_path / "config.js").write_text('const API_KEY = "sk-live-abcdefghijklmnopqrstuvwx1234";\nconst ok = process.env.API_KEY;\n')
    (tmp_path / "safe.js").write_text("const key = process.env.STRIPE_KEY;\n")
    (tmp_path / ".env").write_text("DB_PASSWORD=hunter2hunter2\n")
    f = verify.secret_scan(tmp_path)
    files = [x["file"] for x in f]
    assert any(x.startswith("config.js:1") for x in files) and ".env" in files and not any(x.startswith("safe.js") for x in files)
    (tmp_path / ".gitignore").write_text(".env\n")
    assert ".env" not in [x["file"] for x in verify.secret_scan(tmp_path)]


def test_run_all_fixes_once_and_measures_again(tmp_path, monkeypatch):
    base = {"started": True, "kind": "node", "url": "http://x", "pages": [], "vision": (9, []), "e2e": (True, True, ""), "lh": ({"performance": 95}, []),
            "comp": {"zstd": "zstd", "br": "br", "gzip": "gzip", "best": "zstd", "vary": True, "ok": True}, "sec": [], "tools": ["dreamos secret scan"], "notes": []}
    bad = dict(base, lh=({"performance": 50}, ["Largest Contentful Paint (4.1 s)"]),
               sec=[{"tool": "semgrep", "severity": "high", "file": "a.js:3", "problem": "sql injection"}])
    seq = [bad, base]
    monkeypatch.setattr(verify, "measure", lambda ctx, t, llm, with_security=True: seq.pop(0))
    calls = []
    def runner(ctx, t, instr, test):
        calls.append(instr); return "✅ test PASS"
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "09-verify.md").write_text("old\n## False positives\n- a.js:9 semgrep: not reachable\n")
    out = verify.run_all(Ctx(), tmp_path, lambda *a, **k: "", runner)
    assert len(calls) == 1 and "performance: 50" in calls[0] and "sql injection" in calls[0] and "regression test" in calls[0]
    assert out.startswith("✅ Verify pass") and "3 → 0" in out
    rep = (tmp_path / "docs" / "09-verify.md").read_text()
    assert "prothom map" in rep and "fix-er por" in rep and "not reachable" in rep          # false positives kept


def test_run_all_report_only(tmp_path, monkeypatch):
    bad = {"started": False, "kind": None, "url": None, "pages": [], "vision": (None, []), "e2e": (False, True, ""), "lh": None, "comp": None,
           "sec": [], "tools": [], "notes": ["port-e shara dey ni"]}
    monkeypatch.setattr(verify, "measure", lambda *a, **k: dict(bad))
    out = verify.run_all(Ctx(), tmp_path, lambda *a, **k: "", runner=False, fix=False)
    assert "⚠️ Verify" in out and "chalu hoy na" in out


def test_detect():
    assert verify.detect("verify ~/Projects/shop") == ("verify", "~/Projects/shop")
    assert verify.detect("verify my mood") is None
    assert agent.detect("verify /home/noman/x")[0] == "verify"


class R:
    def __init__(self, code, data): self.status_code, self._d = code, data
    def json(self): return self._d


def test_model_key_connect(monkeypatch):
    db.set_setting("key_gemini", "")
    monkeypatch.setattr(models.httpx, "get", lambda *a, **k: R(400, {}))
    r = models.connect("gemini", "AIza" + "x" * 35)
    assert not r["ok"] and "key thik na" in r["error"] and not db.get_setting("key_gemini")
    monkeypatch.setattr(models.httpx, "get", lambda *a, **k: R(200, {"models": [{"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]}]}))
    r = models.connect("gemini", " AIza" + "y" * 35 + "\n")
    assert r["ok"] and r["models"] == 1 and "AIza" not in json.dumps(r) and db.get_setting("key_gemini") == "AIza" + "y" * 35
    def boom(*a, **k): raise httpx.ConnectError("x")
    monkeypatch.setattr(models.httpx, "get", boom)
    r = models.connect("claude", "sk-ant-" + "z" * 30)
    assert r["ok"] and r["checked"] is False and db.get_setting("key_anthropic")
    assert models.connect("local", "x" * 30)["ok"] is False and models.connect("openai", "short")["ok"] is False
    models.disconnect("claude"); models.disconnect("gemini")
    assert not db.get_setting("key_anthropic") and not db.get_setting("key_gemini")


def test_muse_preset_routing(monkeypatch):
    from app import cloudslots, router, providers
    p = cloudslots.PRESETS["muse"]
    assert p["base"] == "https://api.meta.ai/v1" and p["trains"] is False and "muse" in cloudslots.FEATURED
    slot = {"name": "muse", "preset": "muse", "base": p["base"], "model": p["model"], "key": "k", "vision": False}
    monkeypatch.setattr(cloudslots, "slots", lambda ws_id=0, include_cooling=True: [slot])
    monkeypatch.setattr(providers, "available", lambda prov, ws_id=0: prov in ("gemini", "cloud"))
    db.set_setting("main_provider", "auto"); db.set_setting("quality_mode", "off")
    assert router.choose("code", 0)[0] == "cloud"          # Muse codes
    assert router.choose("write", 0)[0] == "gemini"        # chat / voice stays on fast Gemini
    from app import guard
    assert guard.slot_trusted(slot)                        # API mode does not train -> gopon kaj allowed
