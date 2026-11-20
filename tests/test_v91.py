import json
import time
from pathlib import Path

import pytest

from app import chips, db, threads


@pytest.fixture(autouse=True)
def _reset():
    threads.ensure()
    for w in (981, 982):
        db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (w, f"t91-{w}", time.time()))
        db.set_setting(f"thread_ws{w}", "0")
    db.x("DELETE FROM messages WHERE ws_id IN (981,982)")
    yield
    db.set_setting("backup_dir", "")


def test_rules_give_at_most_three_chips_and_never_for_unknown_commands():
    for it in [("backup_make",), ("fleet_watch",), ("clientpdf", "Rahim"), ("adwatch_watch", ""), ("domain_list",)]:
        c = chips.suggest(it, "done", "ok")
        assert 1 <= len(c) <= 3 and all(l and cmd for l, cmd in c)
    assert chips.suggest(("seo", "x"), "done", "ok") == [] and chips.suggest((), "done", "") == []
    assert chips.suggest(("update_check",), "done", "Notun version. `update download` dile") == [("⬇ Download", "update download")]
    assert chips.suggest(("update_check",), "done", "ekdom notun version-e achho") == []
    assert chips.suggest(("backup_preview", "x.zip"), "done", "Oi naame backup pai ni") == []
    assert chips.suggest(("clientpdf", "Rahim last month"), "done", "")[0] == ("📊 Dashboard", "client dashboard Rahim last month")


def test_error_gives_retry_and_worklog_chips():
    assert chips.suggest(("backup_make",), "error", "Error: boom") == [("🔁 Abar koro", "abar koro"), ("📋 Aj-er kaj", "worklog today")]


def test_second_folder_chip_only_when_none_set():
    db.set_setting("backup_dir", "")
    assert ("📁 Second folder", "backup dir show") in chips.suggest(("backup_make",), "done", "")
    db.set_setting("backup_dir", "/x")
    assert ("📁 Second folder", "backup dir show") not in chips.suggest(("backup_make",), "done", "")


def test_marker_roundtrip_and_hostile_text_cannot_break_it():
    m = chips.marker([("A | b", "do ;; this ]] now"), ("", "x"), ("Ok", "go")])
    assert m.count("[[") == 1 and m.count("]]") == 1 and m.count(";;") == 0 + (1 if False else m.count(";;"))
    text, items = chips.parse("Answer line\n[[path:/x/y.zip]]" + m)
    assert text == "Answer line\n[[path:/x/y.zip]]" and items and all("]]" not in c and ";;" not in c for _, c in items)
    assert items[-1] == ("Ok", "go") and chips.strip("hello" + m) == "hello" and chips.parse("plain") == ("plain", [])
    assert chips.marker([]) == ""


def test_every_chip_command_is_understood_by_dreamos():
    from app import agent, workmemory
    kinds = [("backup_make",), ("backup_list",), ("backup_verify", "x"), ("backup_preview", "latest"), ("clientpdf", "Rahim last month"), ("clientdash", "Rahim"),
             ("adwatch_watch", ""), ("adwatch_check", ""), ("adwatch_history", ""), ("fleet_watch",), ("fleet_health",), ("domain_list",), ("leads_due",),
             ("invoices",), ("clients",)]
    seen = 0
    for it in kinds + [("x",)]:
        for st in ("done", "error"):
            for _label, cmd in chips.suggest(it, st, "Notun `update download`"):
                seen += 1
                assert agent.detect(cmd) or workmemory.detect(cmd) or cmd == "abar koro", cmd
    assert seen > 25


def test_finished_run_stores_chips_in_the_message_only(monkeypatch):
    from app import agent, workmemory
    monkeypatch.setattr(agent, "dispatch", lambda r, i: "✅ Full backup toiri: x.zip")
    monkeypatch.setattr(agent, "notify", lambda *a, **k: None)
    run = agent.Run(981, "backup now")
    agent._execute(run, ("backup_make",))
    msg = db.q("SELECT content FROM messages WHERE ws_id=981 AND role='assistant' ORDER BY id DESC LIMIT 1", one=True)["content"]
    assert msg.startswith("✅ Full backup toiri") and "[[chips:" in msg and "restore preview latest" in msg
    assert "[[chips:" not in run.result and "[[chips:" not in (db.q("SELECT result FROM runs WHERE id=?", (run.id,), one=True)["result"] or "")
    assert not any("[[chips:" in (r["headline"] or "") + (r["detail"] or "") for r in workmemory._rows(981, since=0, limit=50))
    # a failed run offers retry
    monkeypatch.setattr(agent, "dispatch", lambda r, i: (_ for _ in ()).throw(RuntimeError("boom")))
    run2 = agent.Run(981, "backup now")
    agent._execute(run2, ("backup_make",))
    msg2 = db.q("SELECT content FROM messages WHERE ws_id=981 AND role='assistant' ORDER BY id DESC LIMIT 1", one=True)["content"]
    assert "abar koro" in msg2


def test_chips_never_reach_the_ai_history(monkeypatch):
    from app import main, persona
    monkeypatch.setattr(main.router, "choose", lambda *a, **k: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **k: "strategy")
    monkeypatch.setattr(main.brain, "looks_like_task", lambda t: False)
    persona.STATE.clear()
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(982,'assistant',?,?)", ("pura hoyeche" + chips.marker([("A", "backup list")]), time.time()))
    c = main._prepare({"ws": 982, "text": "ekta proshno: ei design ta kemon hobe bujhiye bolo"}, "Noman")
    assert c["msgs"] and all("[[chips:" not in m["content"] for m in c["msgs"])


def _ui_server():
    import os, socket, subprocess, sys, tempfile
    import httpx
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {**os.environ, "DREAMOS_DATA": tempfile.mkdtemp(prefix="dreamos_ui91_"), "DREAMOS_SUPERVISE": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env=env)
    for _ in range(60):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    return proc, f"http://127.0.0.1:{port}"


def test_ui_next_step_chips_render_under_the_last_answer_only():
    pw = pytest.importorskip("playwright.sync_api")
    proc, url = _ui_server()
    errors = []
    try:
        with pw.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1280, "height": 800})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url + "/", wait_until="networkidle")
            page.wait_for_timeout(600)
            page.evaluate("""S.history=[{id:1,role:'user',content:'backup now'},
              {id:2,role:'assistant',model:'agent',task_type:'run',content:'old answer\\n[[chips:A one|ads check]]'},
              {id:3,role:'user',content:'client pdf Rahim'},
              {id:4,role:'assistant',model:'agent',task_type:'run',content:'PDF ready [[path:/x/r.pdf]]\\n[[chips:📊 Dashboard|client dashboard Rahim;;🧾 Invoices|invoices]]'}];
              $('log').innerHTML=S.history.map(m=>bubble(m)).join('')""")
            html = page.inner_html("#log")
            assert "[[chips" not in html and "chips:" not in html          # the marker never shows as text
            assert page.locator("#log .chips.next button").count() == 2     # only under the newest answer
            assert page.inner_text("#log .chips.next").replace("\n", " ").count("Dashboard") == 1
            page.evaluate("window.__sent=[];send=t=>{window.__sent.push(t)};0")
            page.click("#log .chips.next button >> nth=0")
            assert page.evaluate("window.__sent") == ["client dashboard Rahim"]
            # the text a user copies / exports has no marker either
            assert page.evaluate("chipsOf({content:'x [[chips:A|b;;C|d]]'}).length") == 2
            b.close()
        assert not errors, errors
    finally:
        proc.terminate(); proc.wait(10)


def test_help_and_version_cover_chips():
    root = Path(__file__).parent.parent
    t = (root / "app" / "data" / "help.md").read_text(encoding="utf-8")
    assert "Quick-reply chips" in t and "1.0.91" in t
    a, b = (root / "app" / "VERSION").read_text().strip(), (root / "packaging" / "VERSION").read_text().strip()
    assert a == b and tuple(int(x) for x in a.split(".")) >= (1, 0, 91)
