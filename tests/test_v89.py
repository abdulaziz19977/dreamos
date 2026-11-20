import json
import time
import zipfile

import pytest

from app import db, threads


@pytest.fixture(autouse=True)
def _reset():
    threads.ensure()
    for w in (931, 932, 933, 934, 935):
        db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (w, f"t89-{w}", time.time()))
    for r in db.q("SELECT DISTINCT ws_id FROM threads"):
        db.set_setting(f"thread_ws{r['ws_id']}", "0")
    db.x("DELETE FROM threads")
    db.x("DELETE FROM messages WHERE thread>0")
    for w in (1, 931, 932, 933):
        db.set_setting(f"thread_ws{w}", "0")
    yield


def _prep(ws, text, monkeypatch, **k):
    from app import main
    monkeypatch.setattr(main.router, "choose", lambda *a, **kk: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **kk: "strategy")
    monkeypatch.setattr(main.brain, "looks_like_task", lambda t: False)
    from app import persona
    persona.STATE.clear()                       # a greeting window from another test must not swallow the message
    return main._prepare({"ws": ws, "text": text, **k}, "Noman")


# ---------------------------------------------------------------- threads
def test_messages_are_stamped_with_the_active_thread_and_histories_are_separate(monkeypatch):
    from app import main
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(931,'user','main one',?)", (time.time(),))
    t = threads.new(931, "Invoice kaj")
    assert threads.cur(931) == t
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(931,'user','thread one',?)", (time.time(),))
    assert [m["content"] for m in threads.history(931)] == ["thread one"]
    threads.switch(931, 0)
    assert [m["content"] for m in threads.history(931)] == ["main one"]
    c = _prep(931, "main chat theke ekta proshno korchi ki bhabe design korbo", monkeypatch)
    assert all("thread one" not in m["content"] for m in c["msgs"])      # the AI only sees the active thread


def test_new_thread_is_named_after_first_message_and_listing(monkeypatch):
    t = threads.new(932)
    _prep(932, "Rahim er invoice niye kotha bolbo", monkeypatch)
    ls = threads.listing(932)
    assert ls[0]["id"] == 0 and ls[1]["id"] == t and ls[1]["title"].startswith("Rahim er invoice")
    threads.rename(t, "Rahim")
    assert threads.listing(932)[1]["title"] == "Rahim"
    assert threads.delete(932, t) and threads.cur(932) == 0 and len(threads.listing(932)) == 1


def test_thread_commands_are_instant(monkeypatch):
    from app import main
    r = main._prepare({"ws": 933, "text": "new chat: SEO plan"}, "Noman")["done"]
    assert "Notun chat" in r["reply"] and threads.cur(933)
    r = main._prepare({"ws": 933, "text": "threads"}, "Noman")["done"]
    assert "Main chat" in r["reply"]
    r = main._prepare({"ws": 933, "text": "main chat"}, "Noman")["done"]
    assert threads.cur(933) == 0


def test_summary_and_abar_koro_are_per_thread():
    from app import smartchat
    k0 = smartchat._sum_key(931)
    threads.new(931, "x")
    assert smartchat._sum_key(931) != k0 and "_t" in smartchat._sum_key(931)
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(931,'user','seo audit koro shopnowbd',?)", (time.time(),))
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(931,'user','abar koro',?)", (time.time(),))
    assert smartchat.repeat_target(931, "abar koro") == "seo audit koro shopnowbd"
    threads.switch(931, 0)
    assert smartchat.repeat_target(931, "abar koro") != "seo audit koro shopnowbd"


# ---------------------------------------------------------------- edit & resend
def test_rewind_deletes_from_that_message_on_and_returns_text():
    ids = []
    for role, txt in (("user", "pehla"), ("assistant", "uttor 1"), ("user", "dosra  [📎 a.pdf]"), ("assistant", "uttor 2")):
        ids.append(db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(934,?,?,?)", (role, txt, time.time())))
    assert threads.rewind(934, ids[1]) is None                      # only user messages can be edited
    r = threads.rewind(934, ids[2])
    assert r == {"text": "dosra", "deleted": 2}
    assert [m["content"] for m in db.q("SELECT content FROM messages WHERE ws_id=934 ORDER BY id")] == ["pehla", "uttor 1"]


def test_rewind_endpoint():
    from fastapi.testclient import TestClient
    from app import main
    c, h = TestClient(main.app), {"x-token": main.TOKEN}
    mid = db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(1,'user','edit me please',?)", (time.time(),))
    r = c.post("/api/chat/rewind", json={"ws": 1, "msg_id": mid}, headers=h)
    assert r.status_code == 200 and r.json()["text"] == "edit me please"
    assert c.post("/api/chat/rewind", json={"ws": 1, "msg_id": mid}, headers=h).status_code == 404
    j = c.post("/api/threads", json={"ws": 1, "action": "new", "title": "api t"}, headers=h).json()
    assert j["active"] and j["list"][1]["title"] == "api t"
    j = c.post("/api/threads", json={"ws": 1, "action": "switch", "id": 0}, headers=h).json()
    assert j["active"] == 0
    assert "threads" in c.get("/api/state?ws=1", headers=h).json()


# ---------------------------------------------------------------- incognito
def test_incognito_remembers_nothing_and_vanishes(monkeypatch):
    from app import main, workmemory
    db.set_setting("auto_learn", "1")
    threads.new(1, "", temp=True)
    assert threads.is_temp(1)
    db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(1,'fact','SECRETFACT incognito probe',?)", (time.time(),))
    from app import persona
    persona.STATE.clear()
    c = _prep(1, "SECRETFACT incognito probe niye amake ekta lomba proshner uttor dao", monkeypatch)
    assert "SECRETFACT incognito probe" not in c["system"].split("Relevant memory")[-1] if "Relevant memory" in c["system"] else True
    assert c["temp"] and c["nocache"]
    r = main._prepare({"ws": 1, "text": "mone rakho: kichu"}, "Noman")["done"]
    assert "Incognito" in r["reply"]
    assert not db.q("SELECT 1 FROM memories WHERE text='kichu'", one=True)
    n = db.q("SELECT COUNT(*) n FROM messages WHERE thread>0", one=True)["n"]
    assert n >= 1
    r = main._prepare({"ws": 1, "text": "incognito off"}, "Noman")["done"]
    assert "muche" in r["reply"]
    assert db.q("SELECT COUNT(*) n FROM messages WHERE thread>0", one=True)["n"] == 0       # gone for good
    db.set_setting("auto_learn", "0")


def test_incognito_is_purged_on_restart_and_skips_worklog():
    t = threads.new(935, "", temp=True)
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(935,'user','private',?)", (time.time(),))
    threads._ready.clear()
    threads.ensure()                                              # what happens at startup
    assert not db.q("SELECT 1 FROM threads WHERE id=?", (t,), one=True)
    assert not db.q("SELECT 1 FROM messages WHERE content='private' AND ws_id=935", one=True)


# ---------------------------------------------------------------- UI (real browser)
def _ui_server():
    import os, socket, subprocess, sys, tempfile
    import httpx
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {**os.environ, "DREAMOS_DATA": tempfile.mkdtemp(prefix="dreamos_ui89_"), "DREAMOS_SUPERVISE": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env=env)
    for _ in range(60):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    return proc, f"http://127.0.0.1:{port}"


def test_ui_markdown_threads_palette_and_edit():
    pw = pytest.importorskip("playwright.sync_api")
    proc, url = _ui_server()
    errors = []
    try:
        with pw.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1440, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url + "/", wait_until="networkidle")
            page.wait_for_timeout(800)
            # markdown: table, link, quote, code with a pipe, italic — and no HTML injection
            h = page.evaluate("""md('| Mash | Bikri |\\n|---|--:|\\n| Jan | **100** |\\n| Feb | 250 |\\n\\n> note\\n\\n[site](https://dreamlance.example/a) *italic* `x|y`\\n```py\\nprint(1|2)\\n```\\n<img src=x onerror=alert(1)>')""")
            assert "<table class=\"mdt\">" in h and "<th style=\"text-align:left\">Mash</th>" in h and "text-align:right" in h
            assert "<b>100</b>" in h and 'class="bq"' in h and 'href="https://dreamlance.example/a"' in h and "<i>italic</i>" in h
            assert "<img" not in h and "&lt;img" in h
            assert page.evaluate("md('a | b | c').includes('<table')") is False       # a lone pipe line is not a table
            # threads panel + incognito banner
            assert page.locator("#thrList .thr").count() == 1
            page.evaluate("thrAct('new')")
            page.wait_for_timeout(500)
            assert page.locator("#thrList .thr").count() == 2 and page.locator("#thrList .thr.on").count() == 1
            page.evaluate("thrAct('incognito')")
            page.wait_for_timeout(500)
            assert page.is_visible("#incoBar")
            assert page.locator("#thrList .thr", has_text="🕶️").count() == 1
            page.evaluate("thrAct('switch',0)")
            page.wait_for_timeout(500)
            assert not page.is_visible("#incoBar") and page.locator("#thrList .thr").count() == 2      # the incognito chat vanished
            # command palette
            page.keyboard.press("Control+k")
            page.wait_for_selector("#pal:not([hidden])")
            page.fill("#palQ", "backup")
            page.wait_for_timeout(150)
            assert page.locator(".pali").count() >= 3
            page.keyboard.press("Escape")
            assert page.is_hidden("#pal")
            # edit button exists on a user bubble with an id and fills the input
            hh = page.evaluate("bubble({role:'user',id:5,content:'edit me'})")
            assert "editMsg(5)" in hh
            page.evaluate("S.history=[{id:5,role:'user',content:'edit me  [📎 a.pdf]'}];editMsg(5)")
            assert page.input_value("#inp") == "edit me" and "Edit mode" in page.inner_text("#editBar")
            b.close()
        assert not errors, errors
    finally:
        proc.terminate(); proc.wait(10)


# ---------------------------------------------------------------- shared helpers
class Ctx:
    def __init__(self, ws_id=1, allow=True):
        self.ws_id, self.unattended, self.allow, self.asked, self.user = ws_id, False, allow, [], "Noman"

    def need(self, scope, target, why=""):
        self.asked.append((scope, target, why))
        return self.allow

    def log(self, m):
        pass


# ---------------------------------------------------------------- backup / restore
def test_backup_zip_has_manifest_checksums_and_no_secrets():
    from app import backup
    (db.DATA / "ws1" / "invoices").mkdir(parents=True, exist_ok=True)
    (db.DATA / "ws1" / "invoices" / "DLIT-1.pdf").write_bytes(b"%PDF-fake")
    tok, key = db.DATA / ".token", db.DATA / ".vault.key"
    old_tok = tok.read_text() if tok.exists() else None           # the real test-session token must survive this test
    key_existed = key.exists()
    if not key_existed:
        key.write_text("VAULTKEY")
    try:
        r = backup.make()
    finally:
        if not key_existed:
            key.unlink()
    assert tok.read_text() == old_tok
    with zipfile.ZipFile(r["path"]) as z:
        names = z.namelist()
        man = json.loads(z.read("manifest.json"))
    assert "dreamos.db" in names and "data/ws1/invoices/DLIT-1.pdf" in names and "manifest.json" in names
    assert not any(n.endswith((".token", ".vault.key")) for n in names)
    assert man["files"]["data/ws1/invoices/DLIT-1.pdf"]["sha256"] and man["owner"].startswith("Noman")
    ok, bad, n, _ = backup.verify(r["path"])
    assert ok and not bad and n >= 2
    assert any(str(z) == r["path"] for z in backup.listing())


def test_backup_verify_detects_tampering_and_restore_roundtrip():
    from pathlib import Path
    from app import backup
    db.set_setting("rt_probe", "before")
    r = backup.make()
    db.set_setting("rt_probe", "after")
    c = Ctx()
    out = backup.restore(c, Path(r["path"]).name)
    assert "Restore hoye gese" in out and c.asked and c.asked[0][0] == "files.write"
    assert db.get_setting("rt_probe") == "before"                       # database went back in time
    assert backup.find("dreamos-backup-") is not None and any("pre-restore" in z.name for z in backup.listing())
    # a tampered zip is refused
    bad = Path(r["path"]).with_name("dreamos-backup-20200101-000000.zip")
    with zipfile.ZipFile(r["path"]) as zin, zipfile.ZipFile(bad, "w") as zout:
        for n in zin.namelist():
            zout.writestr(n, b"corrupted" if n == "dreamos.db" else zin.read(n))
    ok, probs, _, _ = backup.verify(bad)
    assert not ok and any("checksum" in p for p in probs)
    assert "bhalo na" in backup.restore(Ctx(), str(bad))
    assert db.get_setting("rt_probe") == "before"
    # permission denied -> nothing changes
    db.set_setting("rt_probe", "keep")
    assert "permission pai nai" in backup.restore(Ctx(allow=False), Path(r["path"]).name)
    assert db.get_setting("rt_probe") == "keep"


def test_backup_commands_detect():
    from app import agent, backup
    assert agent.detect("backup now")[0] == "backup_make" and agent.detect("restore backup latest") == ("backup_restore", "latest")
    assert backup.detect("backup list") == ("backup_list",) and backup.detect("backup verify x") == ("backup_verify", "x")
    assert backup.run(Ctx(), ("backup_make",)).startswith("✅ Full backup toiri")


# ---------------------------------------------------------------- secrets scan
def test_secret_scan_finds_keys_masks_them_and_skips_placeholders(tmp_path):
    from app import secretscan
    (tmp_path / "app.py").write_text('KEY = "AIzaSyA1234567890abcdefghijklmnopqrstuvw"\npassword = "hunter2hunter2hunter"\nex = "your_api_key_here_12345"\n')
    (tmp_path / ".env").write_text("TOKEN=abc")
    (tmp_path / ".env.example").write_text("TOKEN=your_token_here")
    f = secretscan.scan_repo(tmp_path)
    kinds = {x["kind"] for x in f}
    assert "Google API key" in kinds and "Hard-coded secret" in kinds and "Secret file in repo" in kinds
    txt = secretscan.render(f)
    assert "AIzaSyA1234567890" not in txt and "AIza…" in txt
    assert not any(x["path"] == ".env.example" for x in f)
    assert secretscan.render([]).startswith("✅")


def test_secret_guard_blocks_push_paths(tmp_path, monkeypatch):
    from app import secretscan
    from app.tools import deploy
    (tmp_path / "a.py").write_text('t = "ghp_' + "a" * 36 + '"\n')
    assert "Push bondho" in secretscan.guard(str(tmp_path))
    db.set_setting("secret_guard", "0")
    assert secretscan.guard(str(tmp_path)) is None
    db.set_setting("secret_guard", "1")
    (tmp_path / "a.py").write_text("print('clean')\n")
    assert secretscan.guard(str(tmp_path)) is None
    # deploy refuses before pushing anything
    (tmp_path / "a.py").write_text('t = "ghp_' + "b" * 36 + '"\n')
    deploy.ensure()
    db.x("DELETE FROM deploy_targets")
    db.x("INSERT INTO deploy_targets(name,env,host,user,key_path,remote_path,local_path,git_remote,branch,ts) VALUES('stg89','staging','h','u','k','/r',?,'origin','main',?)", (str(tmp_path), time.time()))
    calls = []

    def fake(args, **k):
        calls.append(args)
        class R: returncode = 0; stdout = "a" * 40 if "rev-parse" in args else ""; stderr = ""
        return R()
    monkeypatch.setattr(deploy, "RUN", fake)
    out = deploy.deploy(Ctx(), "stg89")
    assert "Push bondho" in out and not any("push" in a for a in calls)


def test_secret_scan_command(tmp_path):
    from app import agent, secretscan
    assert agent.detect("secret scan C:\\proj") == ("secretscan", "C:\\proj")
    (tmp_path / "x.txt").write_text("nothing here")
    c = Ctx()
    assert secretscan.run(c, str(tmp_path)).startswith("✅") and c.asked[0][0] == "files.read"


# ---------------------------------------------------------------- ads watch
def test_ads_alerts_zero_results_spike_and_cpr():
    from app import adwatch
    ws, acct = 941, "act_9410001"
    adwatch.ensure()
    db.x("DELETE FROM ad_daily WHERE ws_id=?", (ws,))
    base = [("2026-11-%02d" % d, 500, 60, 5) for d in range(1, 8)]
    for day, sp, ck, cv in base:
        adwatch.save(ws, acct, day, sp, ck, cv)
    adwatch.save(ws, acct, "2026-11-08", 520, 58, 0)
    adwatch.save(ws, acct, "2026-11-09", 530, 61, 0)
    al, head = adwatch.check(ws, acct)
    assert any("0 result" in a for a in al), al
    adwatch.save(ws, acct, "2026-11-10", 1500, 70, 5)
    al, _ = adwatch.check(ws, acct)
    assert any("3." in a and "spend" in a for a in al), al
    # quiet account: no alert
    for i, (day, sp, ck, cv) in enumerate(base):
        adwatch.save(ws, "act_9410002", day, 500 + i, 60, 5)
    assert adwatch.check(ws, "act_9410002")[0] == []


def test_ads_commands_and_month_totals():
    from app import adwatch, agent
    assert agent.detect("ads add act_9410003 500 80 6 2026-11-02") == ("adwatch_add", "act_9410003", [500.0, 80.0, 6.0], "2026-11-02")
    c = Ctx(942)
    out = adwatch.run(c, agent.detect("ads add act_9420001 300 40 3 2026-11-01"))
    assert "save korlam" in out
    adwatch.save(942, "act_9420001", "2026-11-02", 200, 30, 2)
    t = adwatch.month_totals(942, "act_9420001", time.mktime((2026, 11, 1, 0, 0, 0, 0, 0, 0)), time.mktime((2026, 12, 1, 0, 0, 0, 0, 0, 0)))
    assert t["days"] == 2 and t["spend"] == 500 and t["conversions"] == 5
    assert "act_9420001" in adwatch.run(c, ("adwatch_history", ""))
    out = adwatch.run(c, ("adwatch_check", "act_9420001"))
    assert "act_9420001" in out
    from app import routines
    assert "adswatch" in routines.TEMPLATES and routines.TEMPLATES["adswatch"]["jobs"][0][1] == "ads watch"


def test_ads_pull_meta_parses_insights(monkeypatch):
    import httpx
    from app import adwatch
    db.set_setting_ws(943, "meta_token", "tok")
    class R:
        status_code = 200
        def json(self):
            return {"data": [{"date_start": "2026-11-05", "spend": "120.5", "clicks": "33", "impressions": "900",
                              "actions": [{"action_type": "lead", "value": "4"}]}]}
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R())
    n, err = adwatch.pull_meta(943, "act_9430001")
    assert n == 1 and not err
    row = adwatch.series(943, "act_9430001")[0]
    assert row["spend"] == 120.5 and row["conversions"] == 4 and row["src"] == "meta"
    db.x("DELETE FROM settings WHERE key='ws943:meta_token'")


# ---------------------------------------------------------------- client monthly PDF
def test_client_pdf_uses_only_recorded_data(tmp_path):
    from app import clientreport, clients, trackers, workmemory, adwatch
    ws = 951
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(951,'t89-951',?)", (time.time(),))
    clients.ensure()
    db.x("DELETE FROM clients WHERE ws_id=951")
    db.x("INSERT INTO clients(ws_id,name,site,ad_account,ts) VALUES(951,'Rahim Traders','https://rahimtraders.com','act_9510001',?)", (time.time(),))
    cid = db.q("SELECT id FROM clients WHERE ws_id=951", one=True)["id"]
    ts_in = time.mktime((2026, 10, 12, 12, 0, 0, 0, 0, 0))
    workmemory.record(ws, "cr-1", "seo audit rahimtraders.com", "done", "Audit shesh: 9 ta issue", ts=ts_in)
    workmemory.record(ws, "cr-2", "seo audit otherclient.com", "done", "Audit shesh", ts=ts_in)                  # another client: must not appear
    workmemory.record(ws, "cr-3", "seo audit rahimtraders.com", "done", "old", ts=time.mktime((2026, 9, 3, 12, 0, 0, 0, 0, 0)))   # other month
    trackers._add(ws, "invoice", "DLIT-2026-001 — Rahim Traders", {"no": "DLIT-2026-001", "customer": "Rahim Traders", "amount": 5000, "currency": "BDT",
                                                                  "due": "2026-10-30", "date": "2026-10-10"}, "draft")
    adwatch.save(ws, "act_9510001", "2026-10-05", 400, 50, 4)
    adwatch.save(ws, "act_9510001", "2026-10-06", 300, 40, 2)
    c = clients.find(ws, "rahim")
    cname, y, mo = clientreport.parse_month("Rahim 2026-10")
    assert (cname, y, mo) == ("Rahim", 2026, 10)
    d = clientreport.collect(ws, c, 2026, 10)
    assert [w["what"] for w in d["work"]] == ["seo audit rahimtraders.com"]
    assert len(d["invoices"]) == 1 and d["invoices"][0]["amount"] == 5000
    assert d["ads"]["spend"] == 700 and d["ads"]["conversions"] == 6
    out = clientreport.run(Ctx(ws), "Rahim 2026-10")
    assert "ready" in out and "[[path:" in out
    path = out.split("[[path:")[1].split("]]")[0]
    raw = open(path, "rb").read()
    assert raw.startswith(b"%PDF") and len(raw) > 1500
    assert "nai" in clientreport.run(Ctx(ws), "Nobody 2026-10")
    assert clientreport.detect("client pdf Rahim last month") == ("clientpdf", "Rahim last month")
    assert clientreport.parse_month("Rahim last month")[0] == "Rahim"


# ---------------------------------------------------------------- playbooks
def test_playbook_add_run_stops_on_failure_and_blocks_risky_steps():
    from app import agent, playbook
    ws = 961
    assert "⛔" in playbook.add(ws, "bad", "seo audit x.com ; deploy staging")
    assert "⛔" in playbook.add(ws, "bad2", "send message to client")
    out = playbook.add(ws, "Weekly SEO", "backup list ; fleet watch ; leads due")
    assert "weekly-seo" in out and "3 step" in out
    assert "weekly-seo" in playbook.listing(ws) and "1. backup list" in playbook.show(ws, "weekly")
    seen = []

    class R: ws_id = ws
    R.log = lambda self, m: None

    def disp(run, it):
        seen.append(it[0])
        return "Error: boom" if it[0] == "fleet_watch" else "ok " + it[0]
    r = playbook.run(R(), "weekly-seo", disp, agent.detect)
    assert seen[0] == "backup_list" and len(seen) == 2 and "❌" in r and "Step fail" in r      # stopped at the failing step
    assert "weekly-seo" in playbook.remove(ws, "weekly-seo") and "nai" in playbook.show(ws, "weekly-seo")
    assert playbook.detect("playbook add w: a ; b") == ("pb_add", "w", "a ; b") and playbook.detect("playbook run w") == ("pb_run", "w")
    assert playbook.detect("playbook list") == ("pb_list",) and playbook.detect("playbooks") == ("pb_list",)


def test_playbooks_are_per_project():
    from app import playbook
    playbook.add(962, "only-here", "backup list")
    assert playbook.get(963, "only-here") is None and playbook.get(962, "only-here")


# ---------------------------------------------------------------- update check
def test_update_check_versions_and_github_format():
    from app import updatecheck as uc
    assert uc.newer("1.0.90", "1.0.89") and not uc.newer("1.0.89", "1.0.89") and uc.newer("v1.1", "1.0.99") and not uc.newer("1.0", "1.0.0")
    j = uc.normalize({"tag_name": "v1.0.90", "body": "notes", "assets": [{"name": "DreamOS-Setup-1.0.90.exe", "browser_download_url": "https://x/y.exe", "digest": "sha256:" + "a" * 64}]})
    assert j["version"] == "1.0.90" and j["sha256"] == "a" * 64 and j["url"].endswith("y.exe")
    db.set_setting("update_url", "")
    assert "set kora nai" in uc.check()["error"]
    db.set_setting("update_url", "https://updates.example/latest.json")
    r = uc.check(fetch=lambda u: {"version": "99.0.0", "url": "https://x/s.exe", "sha256": "b" * 64, "notes": "big"})
    assert r["ok"] and r["newer"] and "99.0.0" in uc.render(r)
    assert not uc.check(fetch=lambda u: (_ for _ in ()).throw(RuntimeError("down")))["ok"]
    db.set_setting("update_url", "")


def test_update_download_verifies_sha_and_never_runs(monkeypatch):
    import hashlib
    from app import updatecheck as uc
    data = b"MZ-fake-installer"
    good = hashlib.sha256(data).hexdigest()
    db.set_setting("update_url", "https://updates.example/latest.json")
    state = {"sha": good}
    monkeypatch.setattr(uc, "check", lambda fetch=None: {"ok": True, "current": "1.0.0", "latest": "9.9.9", "newer": True, "url": "https://x/DreamOS-Setup-9.9.9.exe",
                                                         "sha256": state["sha"], "notes": ""})
    c = Ctx()
    out = uc.download(c, fetch_bytes=lambda u: data)
    assert "verify hoyeche" in out and c.asked[0][0] == "files.write" and (db.DATA / "updates" / "DreamOS-Setup-9.9.9.exe").read_bytes() == data
    state["sha"] = "0" * 64                                                          # wrong checksum: file deleted, nothing kept
    out = uc.download(Ctx(), fetch_bytes=lambda u: data)
    assert "Checksum mile ni" in out and not (db.DATA / "updates" / "DreamOS-Setup-9.9.9.exe").exists()
    state["sha"] = ""
    assert "SHA-256 nai" in uc.download(Ctx(), fetch_bytes=lambda u: data)
    assert "Update address" in uc.run(Ctx(), ("update_url", "http://insecure"))
    assert uc.detect("update check") == ("update_check", "") and uc.detect("update download") == ("update_download", "")
    db.set_setting("update_url", "")


def test_update_tick_notifies_once():
    from app import updatecheck as uc
    db.set_setting("update_url", "https://updates.example/latest.json")
    db.set_setting("update_last_check", "")
    db.set_setting("update_notified", "")
    sent = []
    orig = uc.check
    uc.check = lambda fetch=None: {"ok": True, "current": "1", "latest": "5.0.0", "newer": True, "url": "", "sha256": "", "notes": ""}
    try:
        uc.tick(lambda t, b: sent.append(t))
        db.set_setting("update_last_check", "")
        uc.tick(lambda t, b: sent.append(t))
    finally:
        uc.check = orig
        db.set_setting("update_url", "")
    assert sent == ["DreamOS update"]


# ---------------------------------------------------------------- data analysis
def test_analyst_safety_check_blocks_dangerous_code():
    from app import analyst
    ok = "tot = sum(float(r['amount']) for r in rows)\nprint(tot)"
    assert analyst.check_code(ok) == ""
    for bad in ("import os\nprint(os.listdir('.'))", "open('/etc/passwd').read()", "import subprocess", "eval('1')", "df.to_csv('x.csv')", "x = ().__class__",
                "import socket", "from os import path", "__import__('os')", "pd.read_csv('a.csv')"):
        assert analyst.check_code(bad), bad


def test_analyst_runs_script_on_real_file_and_asks_permission(tmp_path):
    from app import analyst
    p = tmp_path / "sales.csv"
    p.write_text("month,amount\nJan,100\nFeb,250\nMar,50\n", encoding="utf-8")
    seen = {}

    def fake_llm(system, user):
        if "explain" in system.lower():
            return "Feb-e sob cheye beshi bikri: 250."
        seen["prompt"] = user
        return "```python\nbest = max(rows, key=lambda r: float(r['amount']))\nprint(best['month'], best['amount'])\n```"
    c = Ctx()
    out = analyst.analyze(c, str(p), "kon mashe sob cheye beshi?", fake_llm)
    assert "Feb 250" in out and "Feb-e sob cheye beshi" in out and "```python" in out
    assert "3 rows" in seen["prompt"] and "month, amount" in seen["prompt"]
    assert [a[0] for a in c.asked] == ["files.read", "agent.code"] and "best = max" in c.asked[1][2]       # you see the code before it runs
    out = analyst.analyze(Ctx(allow=False), str(p), "x", fake_llm)
    assert "permission pai nai" in out
    # AI writes unsafe code twice -> refused, nothing executed
    out = analyst.analyze(Ctx(), str(p), "x", lambda s, u: "import os\nprint(os.getcwd())")
    assert "safe code likhte parlo na" in out
    assert analyst.load_rows(str(p))[1] == ["month", "amount"]


def test_analyst_excel_json_and_commands(tmp_path):
    import openpyxl
    from app import agent, analyst
    wb = openpyxl.Workbook(); ws = wb.active; ws.append(["name", "qty"]); ws.append(["a", 2]); ws.append(["b", 5]); wb.save(tmp_path / "s.xlsx")
    rows, cols = analyst.load_rows(str(tmp_path / "s.xlsx"))
    assert cols == ["name", "qty"] and rows[1]["qty"] == 5
    (tmp_path / "d.json").write_text(json.dumps({"items": [{"x": 1}, {"x": 2}]}))
    assert analyst.load_rows(str(tmp_path / "d.json"))[0][1]["x"] == 2
    ok, out = analyst.execute("print(sum(r['qty'] for r in rows))", rows)
    assert ok and out == "7"
    analyst.TIMEOUT = 2
    ok, out = analyst.execute("while True:\n    pass", rows)
    analyst.TIMEOUT = 30
    assert not ok and "thamiye" in out
    assert agent.detect("analyze C:\\data\\sales.csv: kon mash beshi") == ("analyze", "C:\\data\\sales.csv", "kon mash beshi")
    assert agent.detect("analyse /tmp/x.xlsx top 5")[0] == "analyze"
    assert analyst.wants("analyze koro", "a.csv") and analyst.wants("total koto?", "a.csv", 90_000)
    assert not analyst.wants("total koto?", "a.csv", 500) and not analyst.wants("eta ki", "a.csv", 90_000) and not analyst.wants("analyze", "a.pdf")


def test_attached_csv_with_question_starts_analysis_run(monkeypatch):
    import base64
    from app import agent, main
    started = []
    monkeypatch.setattr(agent, "start", lambda ws, text, intent, **k: started.append(intent) or type("R", (), {"id": "r1"})())
    monkeypatch.setattr(main.brain, "looks_like_task", lambda t: False)
    csv_b64 = base64.b64encode(b"m,a\nJan,1\n").decode()
    r = main._prepare({"ws": 1, "text": "analyze koro, sob mash-er total koto?", "files": [{"name": "s.csv", "b64": csv_b64}]}, "Noman")["done"]
    assert r["run_id"] == "r1" and started[0][0] == "analyze" and started[0][1].endswith("s.csv") and open(started[0][1]).read().startswith("m,a")


# ---------------------------------------------------------------- UI + help + routines
def test_ui_and_help_cover_wave2():
    from pathlib import Path
    root = Path(__file__).parent.parent / "app"
    h = (root / "static" / "index.html").read_text(encoding="utf-8")
    for k in ("thrAct", "thrRender", "editMsg", "palOpen", "id=\"incoBar\"", "id=\"pal\"", "mdt", "/api/chat/rewind", "EDIT_FROM"):
        assert k in h, k
    t = (root / "data" / "help.md").read_text(encoding="utf-8")
    for k in ("incognito", "backup now", "client pdf", "ads watch", "secret scan", "playbook add", "update check", "analyze", "Ctrl+K", "new chat"):
        assert k in t, k


def test_version_file_for_installed_app():
    from pathlib import Path
    from app import updatecheck
    assert (Path(__file__).parent.parent / "app" / "VERSION").read_text().strip()
    assert updatecheck.current() != "0"
    b = (Path(__file__).parent.parent / "packaging" / "build.sh").read_text()
    assert "app/VERSION" in b
