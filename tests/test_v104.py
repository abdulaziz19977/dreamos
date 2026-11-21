import json
import sqlite3
import time

import pytest

from app import db

WS = 1041


@pytest.fixture(autouse=True)
def _reset():
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (WS, "t104", time.time()))
    from app import bugreport
    bugreport.ensure()
    db.x("DELETE FROM crashes")
    db.x("DELETE FROM connectors WHERE ws_id=?", (WS,))
    for k in ("eval_auto", "eval_auto_last"):
        db.x("DELETE FROM settings WHERE key=?", (k,))
    yield
    db.x("DELETE FROM connectors WHERE ws_id=?", (WS,))


class Ctx:
    ws_id, unattended, user = WS, False, "Noman"

    def need(self, *a):
        return True

    def log(self, m):
        pass


# ------------------------------------------------------------------ real self-test
def test_model_strength_labels():
    from app.selftest import model_strength as m
    for n in ("gemini-2.5-flash-lite", "gpt-4o-mini", "claude-haiku-4-5", "llama-3.1-8b-instant", "gpt-5-nano", "gemini-1.5-flash-8b"):
        assert m(n) == "small", n
    for n in ("claude-opus-5-5", "claude-sonnet-5-5", "gpt-5", "gemini-2.5-pro", "deepseek-reasoner", "o3", "llama-3.3-70b-versatile"):
        assert m(n) == "strong", n
    assert m("gemini-2.5-flash") == "medium" and m("") == "medium"


def test_engine_and_tools_checks_really_run():
    from app import selftest as s
    rows = []
    s._engine(rows); s._tools(rows)
    d = {n: (st, msg) for n, st, msg in rows}
    assert d["Python"][0] == s.OK and d["DreamOS code ei Python-e compile hoy"][0] == s.OK
    assert d["Analysis sandbox (real run)"][0] == s.OK and "protection layer" in d["Analysis sandbox (real run)"][1]      # a real script really ran
    assert d["Exact hishab engine"][0] == s.OK and d["Push notification key"][0] == s.OK
    assert "git" in d and any(k.startswith("OCR") for k in d) and any(k.startswith("Docker") for k in d) and any(k.startswith("Voice") for k in d)


def test_accounts_checks_use_real_read_only_calls_and_hide_secrets(tmp_path, monkeypatch):
    from app import selftest as s
    from app.tools import connect
    f = tmp_path / "ok.sqlite"
    sqlite3.connect(f).close()
    connect.add(WS, "db-ok", "sqlite", "", {"database": str(f)})
    connect.add(WS, "db-gone", "sqlite", "", {"database": str(tmp_path / "missing.sqlite")})
    connect.add(WS, "notion", "notion", "", {"token": "secret_NOTIONTOKEN12345678901234567"})
    connect.add(WS, "figma", "figma", "", {"token": "figd_BADTOKEN123456789"})
    connect.add(WS, "slack", "slack", "", {"token": "https://hooks.slack.com/services/T/B/xyz"})
    connect.add(WS, "slack-bot", "slack", "", {"token": "xoxb-123-abc"})
    connect.add(WS, "discord", "discord", "", {"token": "https://discord.com/api/webhooks/1/tokSECRET"})
    calls = []

    class R:
        def __init__(self, st, d):
            self.status_code, self._d = st, d

        def json(self):
            return self._d

    def fake_get(url, headers=None, timeout=None, follow_redirects=None):
        calls.append(("GET", url))
        if "notion.com" in url:
            return R(200, {"name": "DreamOS bot"})
        if "figma.com" in url:
            return R(403, {"err": "Invalid token figd_BADTOKEN123456789"})
        if "slack.com/api/auth.test" in url:
            return R(200, {"ok": True, "team": "DreamLance"})
        if "discord.com" in url:
            return R(200, {"name": "alerts"})
        return R(404, {})
    import httpx
    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("self-test must never POST")))
    rows = []
    s._accounts(Ctx(), rows)
    d = {n: (st, msg) for n, st, msg in rows}
    assert d["Database db-ok (sqlite)"][0] == s.OK and d["Connector db-gone"][0] == s.BAD
    assert d["Connector notion (Notion)"] == (s.OK, "DreamOS bot") and d["Connector figma (Figma)"][0] == s.BAD
    assert d["Connector slack-bot (Slack bot)"][0] == s.OK and d["Connector discord (Discord webhook)"][0] == s.OK and "pathano hoy ni" in d["Connector discord (Discord webhook)"][1]
    assert d["Connector slack (Slack webhook)"][0] == s.WARN and "pathano chhaRa test hoy na" in d["Connector slack (Slack webhook)"][1]
    assert not any("hooks.slack.com" in u for _, u in calls)                         # the Slack webhook was never called
    blob = json.dumps(rows)
    assert "tokSECRET" not in blob and "NOTIONTOKEN" not in blob and "xoxb-123" not in blob


def test_loopback_checks_against_a_live_server(monkeypatch):
    import socket
    import threading
    import httpx
    import uvicorn
    from app import selftest as s
    from app.main import app
    sk = socket.socket(); sk.bind(("127.0.0.1", 0)); port = sk.getsockname()[1]; sk.close()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(80):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.2)
    monkeypatch.setenv("DREAMOS_PORT", str(port))
    try:
        rows = []
        s._loopback(rows)
        d = {n: st for n, st, _ in rows}
        for k in ("Webhook endpoint /hook", "MCP server endpoint /mcp", "Messenger webhook /fb/webhook", "2FA endpoint /auth/otp"):
            assert d[k] == s.OK, (k, rows)
        monkeypatch.setenv("DREAMOS_PORT", "1")
        rows = []
        s._loopback(rows)
        assert rows[0][1] == s.WARN and "pouchate pari ni" in rows[0][2]
    finally:
        srv.should_exit = True
        from app import main
        main.FAILS.clear()


def test_selftest_text_orders_problems_first_and_doctor_includes_it(monkeypatch):
    from app import selftest as s, doctor
    rows = [("A", s.OK, "x"), ("B", s.BAD, "broken"), ("C", s.WARN, "meh"), ("D", s.NA, "n/a")]
    t = s.text(rows)
    assert t.index("❌ B") < t.index("⚠️ C") < t.index("✅ A") < t.index("— D") and "bug report" in t and "❌ 1" in t
    monkeypatch.setattr(s, "collect", lambda ctx: [("Fake real check", s.BAD, "boom")])
    for part in ("_ai", "_speed", "_deps", "_telegram", "_ssh", "_connectors"):
        monkeypatch.setattr(doctor, part, lambda *a: None)
    out = doctor.run(Ctx())
    assert "Fake real check: boom" in out and json.loads(db.get_setting("selftest_last"))["bad"] == 1
    assert s.detect("selftest") == ("selftest",) and s.detect("self test") == ("selftest",) and s.detect("test koro") is None


def test_windows_part_is_skipped_elsewhere_and_tray_block_is_extractable():
    import os
    import re
    from app import selftest as s
    rows = []
    s._windows(rows)
    if os.name != "nt":
        assert rows == [("Tray + Ctrl+Alt+D hotkey", s.NA, "shudhu Windows-e")]
    src = open("packaging/windows/tray.ps1", encoding="utf-8").read()
    m = re.search(r'-TypeDefinition @"\r?\n(.*?)\r?\n"@', src, re.S)
    assert m and "class DreamHotkey" in m.group(1) and "RegisterHotKey" in m.group(1)       # what the Windows check compiles


# ------------------------------------------------------------------ crash log + bug report
def _boom(msg="bad value 123"):
    try:
        raise ValueError(msg)
    except ValueError as e:
        return e


def test_capture_groups_scrubs_and_lists():
    from app import bugreport as b
    from pathlib import Path
    a = b.capture("run", _boom(f"cannot read {Path.home()}/secret/file for noman@x.com token=abc123SECRETabc 01712345678"), "bughunt")
    again = b.capture("run", _boom(f"cannot read {Path.home()}/secret/file for noman@x.com token=abc123SECRETabc 01712345678"), "bughunt")
    assert a and a == again and db.q("SELECT n FROM crashes WHERE id=?", (a,), one=True)["n"] == 2
    r = db.q("SELECT * FROM crashes WHERE id=?", (a,), one=True)
    blob = r["msg"] + r["trace"]
    for leak in (str(Path.home()) + "/secret", "noman@x.com", "abc123SECRETabc", "01712345678"):
        assert leak not in blob, leak
    assert "ValueError" in r["trace"] and "test_v104.py" in r["msg"] and "~" in blob
    assert "×2" in b.listing() and "ValueError" in b.show(a) and "nai" in b.show(9999)
    assert b.detect("errors") == ("bugreport", "list", "") and b.detect("error 3") == ("bugreport", "show", "3") and b.detect("bug report")[1] == "report"
    assert b.detect("error handling ki") is None
    assert "muchlam" in b.run(Ctx(), "clear", "") and "Kono error" in b.listing()


def test_bug_report_file_has_no_chat_or_secrets(monkeypatch):
    from app import bugreport as b, selftest
    monkeypatch.setattr(selftest, "collect", lambda ctx: [("Docker sandbox", selftest.WARN, "nai"), ("git", selftest.OK, "ok"), ("DB x", selftest.BAD, "password=TopSecret99 fail")])
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (WS, "user", "GOPON-CHAT-LEKHA customer Rahim", time.time()))
    b.capture("http", _boom("x"), "GET /api/state")
    out = b.run(Ctx(), "report", "")
    assert "[[path:" in out and "Bug report ready" in out
    import re
    from pathlib import Path
    text = Path(re.search(r"\[\[path:(.+?)\]\]", out).group(1)).read_text(encoding="utf-8")
    assert "DreamOS:" in text and "Python:" in text and "ValueError" in text and "❌ DB x" in text and "✅ 1 ta check thik" in text
    assert "GOPON-CHAT-LEKHA" not in text and "TopSecret99" not in text


def test_server_errors_are_captured_and_answered_cleanly(monkeypatch):
    from starlette.testclient import TestClient
    from app import main, webpush
    monkeypatch.setattr(webpush, "public_key", lambda: (_ for _ in ()).throw(RuntimeError("vapid broke")))
    cl = TestClient(main.app, client=("127.0.0.1", 1), raise_server_exceptions=False)
    r = cl.get("/api/push/key", headers={"x-token": main.TOKEN})
    assert r.status_code == 500 and r.json()["error"] == "server error" and "vapid broke" in r.json()["detail"] and r.json()["crash_id"]
    row = db.q("SELECT * FROM crashes WHERE id=?", (r.json()["crash_id"],), one=True)
    assert row["kind"] == "RuntimeError" and "GET /api/push/key" in row["origin"]


def test_run_error_message_points_to_the_trace():
    src = open("app/agent.py", encoding="utf-8").read()
    i = src.index('bugreport.capture("run", e')
    assert "error_hint(e)" in src[i:i + 600] and "`bug report`" in src[i:i + 600]


# ------------------------------------------------------------------ weekly eval (opt-in)
def test_eval_auto_is_off_by_default_and_runs_weekly_when_on(monkeypatch):
    from app import evals, agent
    notes, runs = [], []
    monkeypatch.setattr(evals, "run_all", lambda ctx, llm: runs.append(1) or (6.5, [{"id": 1, "kind": "write", "score": 4}, {"id": 2, "kind": "code", "score": 9}], "fake"))
    evals.ensure()
    db.x("DELETE FROM eval_runs")
    db.x("INSERT INTO eval_runs(ts,label,total,judge,details) VALUES(?,?,?,?,?)", (time.time(), "current", 8.0, "fake", "[]"))
    nt = lambda t, b: notes.append(b)
    assert evals.tick(nt, lambda *a, **k: "", now=1e9) is False                       # off by default: no AI money spent
    assert "ON" in evals.auto_cmd("on")
    assert evals.tick(nt, None, now=1e9) is False                                     # no AI connected
    assert evals.tick(nt, lambda *a, **k: "", now=1e9) is True
    for _ in range(40):
        if notes:
            break
        time.sleep(0.05)
    assert runs == [1] and "6.5/10 (-1.5)" in notes[0] and "KOMECHE" in notes[0] and "#1 write 4/10" in notes[0]
    assert evals.tick(nt, lambda *a, **k: "", now=1e9 + 3 * 86400) is False           # at most once a week
    assert evals.tick(nt, lambda *a, **k: "", now=1e9 + 8 * 86400) is True
    assert "off" in evals.auto_cmd("off")
    assert agent.detect("eval auto on") == ("eval_auto", "on") and agent.detect("eval")[0] == "eval_run"


def test_routes():
    from app import agent
    for t, k in [("selftest", "selftest"), ("errors", "bugreport"), ("bug report", "bugreport"), ("doctor", "doctor")]:
        assert agent.detect(t)[0] == k, t
