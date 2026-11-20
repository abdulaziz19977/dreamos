import json
import time
import zipfile
from pathlib import Path

import pytest

from app import db, threads


@pytest.fixture(autouse=True)
def _reset():
    threads.ensure()
    for w in (971, 972, 973, 974, 975):
        db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (w, f"t90-{w}", time.time()))
        db.set_setting(f"thread_ws{w}", "0")
    yield
    for w in (971, 972, 973, 974, 975):
        db.set_setting(f"thread_ws{w}", "0")
    db.set_setting("backup_dir", "")
    db.set_setting("update_pubkey", "")
    db.set_setting("update_url", "")


class Ctx:
    def __init__(self, ws_id=1, allow=True):
        self.ws_id, self.unattended, self.allow, self.asked, self.user = ws_id, False, allow, [], "Noman"
        self.logs = []

    def need(self, scope, target, why=""):
        self.asked.append((scope, target, why))
        return self.allow

    def log(self, m):
        self.logs.append(m)


# ---------------------------------------------------------------- Google Ads pull
def test_google_account_ids_are_normalised():
    from app import adwatch
    assert adwatch._acct("123-456-7890") == "gads_1234567890"            # the dashed form is how Google shows a customer id
    assert adwatch._acct("gads_123-456-7890") == "gads_1234567890" and adwatch._acct("gads 1234567890") == "gads_1234567890"
    assert adwatch._acct("act_12345") == "act_12345" and adwatch.is_google("gads_1234567890") and not adwatch.is_google("act_1")


def test_pull_google_parses_search_stream(monkeypatch):
    from app import adwatch
    from app.tools import connect, gads
    adwatch.ensure()
    db.x("DELETE FROM ad_daily WHERE ws_id=971")
    monkeypatch.setattr(gads, "find_preset", lambda ws, p: {"name": "gads-main"})
    seen = {}
    body = [{"results": [{"segments": {"date": "2026-11-18"}, "metrics": {"costMicros": "12500000", "clicks": "40", "impressions": "900", "conversions": 3.5}},
                         {"segments": {"date": "2026-11-19"}, "metrics": {"costMicros": "9000000", "clicks": "31", "impressions": "700", "conversions": 0}}]}]

    def fake(ctx, name, method, path, params=None, b=None):
        seen.update(name=name, method=method, path=path, q=b["query"])
        return "HTTP 200\n" + json.dumps(body)
    monkeypatch.setattr(connect, "call", fake)
    n, err = adwatch.pull_google(Ctx(971), "gads_1234567890")
    assert (n, err) == (2, "") and seen["path"] == "/customers/1234567890/googleAds:searchStream" and "cost_micros" in seen["q"] and seen["method"] == "POST"
    rows = adwatch.series(971, "gads_1234567890")
    assert [r["day"] for r in rows] == ["2026-11-18", "2026-11-19"] and rows[0]["spend"] == 12.5 and rows[0]["conversions"] == 3.5 and rows[0]["clicks"] == 40
    monkeypatch.setattr(connect, "call", lambda *a, **k: "HTTP 403\n{\"error\":\"nope\"}")
    n, err = adwatch.pull_google(Ctx(971), "gads_1234567890")
    assert n == 0 and "Google Ads error" in err
    monkeypatch.setattr(gads, "find_preset", lambda ws, p: None)
    assert "connector nai" in adwatch.pull_google(Ctx(971), "gads_1234567890")[1]


def test_ads_watch_routes_google_accounts_to_the_connector(monkeypatch):
    from app import adwatch
    calls = []
    monkeypatch.setattr(adwatch, "pull_google", lambda ctx, a, days=7: (calls.append(a) or (3, "")))
    monkeypatch.setattr(adwatch, "pull_meta", lambda ws, a: (_ for _ in ()).throw(AssertionError("Meta must not be asked for a Google account")))
    from app import agent
    assert agent.detect("ads add gads_123-456-7890 300 40 3") == ("adwatch_add", "gads_123-456-7890", [300.0, 40.0, 3.0], "")
    res = adwatch.run(Ctx(972), agent.detect("ads add gads_123-456-7890 300 40 3 2026-11-01"))
    assert "gads_1234567890" in res and adwatch.series(972, "gads_1234567890")


# ---------------------------------------------------------------- client dashboard
def test_client_dashboard_html_is_self_contained_and_honest():
    from app import adwatch, agent, clientdash, clients
    ws = 973
    clients.ensure()
    adwatch.ensure()
    db.x("DELETE FROM clients WHERE ws_id=?", (ws,))
    db.x("DELETE FROM ad_daily WHERE ws_id=?", (ws,))
    out = clients.client_add(ws, "Rahim <b>Fashion</b> | site: rahimfashion.com | ad: act_9730001")
    assert out
    for d in range(1, 6):
        adwatch.save(ws, "act_9730001", f"2026-10-{d:02d}", 100 + d * 10, 20 + d, d % 3)
    assert agent.detect("client dashboard Rahim last month")[0] == "clientdash"
    c = Ctx(ws)
    r = clientdash.run(c, "Rahim 2026-10")
    assert "dashboard ready" in r and "[[path:" in r
    path = Path(r.split("[[path:")[1].split("]]")[0])
    h = path.read_text(encoding="utf-8")
    assert "<svg" in h and "Daily ad spend and results" in h and "Noman" in h and "dreamlanceit@gmail.com" in h
    assert "<script" not in h and "http://" not in h and "https://" not in h.replace("https://www.w3.org", "")      # no scripts, no outside resources
    assert "<b>Fashion</b>" not in h and "&lt;b&gt;Fashion" in h                                                  # client name is escaped
    assert "Ei maashe ei client-er kono kaj" in h                                                                  # nothing recorded -> says so
    h2 = clientdash.build_html({"name": "X", "site": "", "ad_account": ""}, 2026, 9, {"work": [], "invoices": [], "projects": [], "ads": None}, [])
    assert "ad account set kora nai" in h2 and "<svg" not in h2
    assert "nai" in clientdash.run(c, "Nobody 2026-10")


# ---------------------------------------------------------------- backup extras
def test_restore_preview_changes_nothing_and_shows_differences():
    from app import backup
    db.x("CREATE TABLE IF NOT EXISTS pv_probe(a)")
    db.x("DELETE FROM pv_probe")
    for i in range(3):
        db.x("INSERT INTO pv_probe(a) VALUES(?)", (i,))
    r = backup.make("pv")
    db.x("INSERT INTO pv_probe(a) VALUES(99)")
    db.x("INSERT INTO pv_probe(a) VALUES(98)")
    (db.DATA / "ws1" / "pv_new.txt").parent.mkdir(parents=True, exist_ok=True)
    (db.DATA / "ws1" / "pv_old.txt").write_text("old")
    r = backup.make("pv")
    (db.DATA / "ws1" / "pv_old.txt").write_text("changed after backup")
    (db.DATA / "ws1" / "pv_new.txt").write_text("exists only now")
    n_before = db.q("SELECT COUNT(*) n FROM pv_probe", one=True)["n"]
    out = backup.preview(Path(r["path"]).name)
    assert "Restore preview" in out and "ferot ashbe" in out and "bodlabe" in out and "ws1/pv_old.txt" in out
    assert "kichu bodlayni" in out.lower() and "zip-e nai" in out
    assert db.q("SELECT COUNT(*) n FROM pv_probe", one=True)["n"] == n_before and (db.DATA / "ws1" / "pv_old.txt").read_text() == "changed after backup"
    # the preview of an OLDER zip shows the table that changed
    r0 = backup.make("pv0")
    db.x("DELETE FROM pv_probe WHERE a>=90")
    assert "pv_probe" in backup.preview(Path(r0["path"]).name)
    assert "pai ni" in backup.preview("no-such-backup")


def test_backup_second_folder_command_and_copies(tmp_path):
    from app import agent, backup
    assert agent.detect("backup dir " + str(tmp_path)) == ("backup_dir", str(tmp_path)) and agent.detect("restore preview")[0] == "backup_preview"
    out = backup.second_dir(str(tmp_path / "Google Drive" / "dreamos"))
    assert "Google Drive" in out and "cloud" in out.lower() and db.get_setting("backup_dir")
    r = backup.make("cp")
    assert len(r["copies"]) == 2 and Path(r["copies"][1]).exists() and Path(r["copies"][1]).parent == tmp_path / "Google Drive" / "dreamos"
    assert str(tmp_path) in backup.second_dir("show")
    assert "bondho" in backup.second_dir("off") and not db.get_setting("backup_dir")
    assert "lekha jay na" in backup.second_dir("/proc/definitely/not/writable/x")


def test_nightly_backup_tick(monkeypatch):
    import datetime as dt
    from app import backup
    notes, made = [], []
    monkeypatch.setattr(backup, "make", lambda label="": (made.append(label) or {"copies": ["a"], "path": "a"}))
    class FakeDT(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 21, 3, 40, tzinfo=tz)
    monkeypatch.setattr(backup.dt, "datetime", FakeDT)
    db.set_setting("last_backup_zip", "")
    db.set_setting("backup_zip", "on")
    backup.tick(lambda *a: notes.append(a))
    backup.tick(lambda *a: notes.append(a))                      # same night: only once
    assert made == ["auto"] and not notes
    db.set_setting("last_backup_zip", "")
    db.set_setting("backup_zip", "off")
    backup.tick(lambda *a: None)
    assert made == ["auto"]
    db.set_setting("backup_zip", "on")
    db.set_setting("last_backup_zip", "")
    db.set_setting("backup_dir", "/somewhere")                   # a second folder is set but make() returned 1 copy -> warn
    backup.tick(lambda *a: notes.append(a))
    assert notes and "second folder" in notes[0][0]
    db.set_setting("last_backup_zip", "")


def test_backup_never_contains_update_private_key():
    from app import backup
    k = db.DATA / "update_private.key"
    k.write_text("PRIVATE")
    try:
        r = backup.make("k")
        with zipfile.ZipFile(r["path"]) as z:
            assert not any("update_private" in n for n in z.namelist())
    finally:
        k.unlink()


# ---------------------------------------------------------------- signed updates
def test_update_signing_roundtrip_and_tamper(tmp_path):
    from app import updatecheck as uc
    k = db.DATA / "update_private.key"
    if k.exists():
        k.unlink()
    try:
        c = Ctx()
        out = uc.run(c, ("update_keygen", ""))
        assert "Public key" in out and k.exists() and db.get_setting("update_pubkey") and "BEGIN" not in out
        pub = db.get_setting("update_pubkey")
        inst = tmp_path / "DreamOS-Setup-9.9.9.exe"
        inst.write_bytes(b"MZ-installer-bytes")
        out = uc.run(c, ("update_sign", f"9.9.9 {inst} https://updates.example/DreamOS-Setup-9.9.9.exe"))
        assert "Signed manifest" in out and c.asked[0][0] == "files.read"
        m = json.loads((db.DATA / "updates" / "update.json").read_text())
        assert m["version"] == "9.9.9" and len(m["sha256"]) == 64 and m["sig"]
        assert uc.verify_sig(pub, m["version"], m["url"], m["sha256"], m["sig"])
        # a manifest edited after signing (different url or hash) fails
        assert not uc.verify_sig(pub, m["version"], "https://evil.example/x.exe", m["sha256"], m["sig"])
        assert not uc.verify_sig(pub, m["version"], m["url"], "0" * 64, m["sig"])
        assert not uc.verify_sig(pub, "9.9.8", m["url"], m["sha256"], m["sig"])
        db.set_setting("update_url", "https://updates.example/update.json")
        good = uc.check(fetch=lambda u: m)
        assert good["ok"] and good["newer"] and good["signed"] is True and "Signature thik" in uc.render(good)
        bad = uc.check(fetch=lambda u: {**m, "url": "https://evil.example/x.exe"})
        assert not bad["ok"] and "signature" in bad["error"].lower()
        assert not uc.check(fetch=lambda u: {k2: v for k2, v in m.items() if k2 != "sig"})["ok"]            # unsigned is refused once a key is set
        assert not uc.check(fetch=lambda u: {"tag_name": "v99.0.0", "assets": [{"name": "a.exe", "browser_download_url": "https://x/a.exe", "digest": "sha256:" + "a" * 64}]})["ok"]
        # without a public key behaviour is the old SHA-256-only one
        db.set_setting("update_pubkey", "")
        r = uc.check(fetch=lambda u: {k2: v for k2, v in m.items() if k2 != "sig"})
        assert r["ok"] and r["signed"] is None
        # keygen is idempotent: same key again
        assert pub in uc.run(c, ("update_keygen", ""))
    finally:
        if k.exists():
            k.unlink()


def test_update_pubkey_commands_and_owner_only():
    from app import agent, updatecheck as uc
    assert agent.detect("update keygen")[0] == "update_keygen" and agent.detect("update sign 1.0.90 C:/x/a.exe")[0] == "update_sign" and agent.detect("update pubkey")[0] == "update_pubkey"
    c = Ctx()
    assert "nai" in uc.run(c, ("update_pubkey", ""))
    assert "64" in uc.run(c, ("update_pubkey", "zz"))
    uc.run(c, ("update_pubkey", "ab" * 32))
    assert db.get_setting("update_pubkey") == "ab" * 32 and "CHALU" in uc.run(c, ("update_pubkey", ""))
    uc.run(c, ("update_pubkey", "off"))
    assert db.get_setting("update_pubkey") == ""
    other = Ctx()
    other.user = "someone-else"
    for it in (("update_keygen", ""), ("update_sign", "1.0.0 x"), ("update_pubkey", "off")):
        assert "admin" in uc.run(other, it)


# ---------------------------------------------------------------- incognito: private agent runs
def test_incognito_agent_run_leaves_no_record(monkeypatch):
    from app import agent, workmemory
    threads.new(974, temp=True)
    run = agent.Run(974, "secret client ke invoice pathao")
    assert run.private
    row = db.q("SELECT text FROM runs WHERE id=?", (run.id,), one=True)
    assert row["text"] == "🕶️ incognito run"
    monkeypatch.setattr(agent, "dispatch", lambda r, i: "TOP-SECRET-RESULT")
    monkeypatch.setattr(agent, "notify", lambda *a, **k: None)
    before = len(workmemory._rows(974, since=0, limit=500))
    agent._execute(run, ("think", "x"))
    row = db.q("SELECT status, result FROM runs WHERE id=?", (run.id,), one=True)
    assert row["status"] == "done" and row["result"] == ""                                       # the stored copy has no content
    assert len(workmemory._rows(974, since=0, limit=500)) == before                              # no work-log line
    assert not (db.DATA / "runs" / f"{run.id}.json").exists()
    assert run.result == "TOP-SECRET-RESULT"                                                     # you still see it live
    # a normal chat run is recorded as before
    threads.switch(974, 0)
    n = agent.Run(974, "normal kaj")
    assert not n.private and db.q("SELECT text FROM runs WHERE id=?", (n.id,), one=True)["text"] == "normal kaj"
    # a scheduled/unattended run is never 'private', even while an incognito chat is open
    threads.new(974, temp=True)
    assert not agent.Run(974, "scheduled", unattended=True).private
    threads.switch(974, 0)


def test_incognito_run_answer_does_not_leak_into_main_chat_after_leaving(monkeypatch):
    from app import agent
    threads.new(975, temp=True)
    run = agent.Run(975, "private kaj")
    threads.switch(975, 0)                                                                       # you left before it finished
    monkeypatch.setattr(agent, "dispatch", lambda r, i: "LEAK-CANARY-123")
    monkeypatch.setattr(agent, "notify", lambda *a, **k: None)
    agent._execute(run, ("think", "x"))
    assert not db.q("SELECT 1 FROM messages WHERE ws_id=975 AND content LIKE '%LEAK-CANARY-123%'")


# ---------------------------------------------------------------- UI: voice
def _ui_server():
    import os, socket, subprocess, sys, tempfile
    import httpx
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {**os.environ, "DREAMOS_DATA": tempfile.mkdtemp(prefix="dreamos_ui90_"), "DREAMOS_SUPERVISE": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env=env)
    for _ in range(60):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    return proc, f"http://127.0.0.1:{port}"


def test_ui_voice_pronunciation_and_barge_in():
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
            v = lambda s: page.evaluate("vclean(%s)" % json.dumps(s))
            bn = v("মোট খরচ ৳1,500 হয়েছে, বিক্রি 25% বেড়েছে — rahim.com এ")
            assert "১৫০০ টাকা" in bn and "শতাংশ" in bn and "ডট কম" in bn and "," not in bn.split("হয়েছে")[0] and "—" not in bn and "%" not in bn
            assert v("Total BDT 2,500 & 10% off") == "Total 2500 taka and 10 percent off"
            assert v("**bold** `code` [[path:/x]] https://a.b/c ok") == "bold code ok"
            assert v("a / b …") == "a b ." or v("a / b …").startswith("a b")
            # barge-in: the stop pill shows only while speaking, Esc / button / typing all stop it
            assert not page.is_visible("#spkStop")
            page.evaluate("setMode('speaking')")
            assert page.is_visible("#spkStop")
            page.keyboard.press("Escape")                                  # nothing is audible in a headless test -> voiceBusy false -> Esc ignored
            page.evaluate("curAudio=new Audio();VQ.busy=1")
            page.keyboard.press("Escape")
            page.wait_for_timeout(100)
            assert page.evaluate("mode") == "idle" and not page.is_visible("#spkStop") and page.evaluate("curAudio") is None
            page.evaluate("setMode('speaking');curAudio=new Audio()")
            page.click("#spkStop")
            assert page.evaluate("mode") == "idle"
            page.evaluate("setMode('speaking');curAudio=new Audio();VQ.busy=1")
            page.focus("#inp")
            page.keyboard.type("h")
            assert page.evaluate("mode") == "idle"
            b.close()
        assert not errors, errors
    finally:
        proc.terminate(); proc.wait(10)


def test_help_and_version_cover_wave3():
    root = Path(__file__).parent.parent
    t = (root / "app" / "data" / "help.md").read_text(encoding="utf-8")
    for k in ("client dashboard", "gads_", "restore preview", "backup dir", "update keygen", "update sign", "update pubkey", "Esc", "incognito"):
        assert k in t, k
    a, b = (root / "app" / "VERSION").read_text().strip(), (root / "packaging" / "VERSION").read_text().strip()
    assert a == b and tuple(int(x) for x in a.split(".")) >= (1, 0, 90)
