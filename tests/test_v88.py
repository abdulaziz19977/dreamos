import base64
import json
import time

import pytest

from app import chatweb, db, learn, workmemory as wm


@pytest.fixture(autouse=True)
def _reset():
    db.set_setting("chat_web", "off")
    db.set_setting("chat_depth", "")
    yield
    db.set_setting("chat_web", "off")


# ---------------------------------------------------------------- work ledger
def test_record_extracts_headline_paths_urls_and_masks():
    ws = 901
    ok = wm.record(ws, "r-1", "invoice pdf Rahim 5000", "done",
                   "✅ Invoice DLIT-2026-001 toiri hoyeche\nTotal 5000 BDT. Mail: rahim@example.com\n[[path:/data/ws1/invoices/DLIT-2026-001.pdf]]\nhttps://x.com/a")
    assert ok
    r = wm.recent(ws, 1)[0]
    assert "DLIT-2026-001" in r["headline"] and r["status"] == "done"
    assert "rahim@example.com" not in r["detail"]                       # masked before it is stored
    paths = json.loads(r["paths"])
    assert paths[0].endswith("DLIT-2026-001.pdf") and "https://x.com/a" in paths
    assert not wm.record(ws, "r-1", "invoice pdf Rahim 5000", "done", "again")      # same run id: no duplicate
    assert not wm.record(ws, "r-2", "   ", "done", "x")


def test_search_scores_by_words_and_ignores_other_projects():
    wm.record(902, "s-1", "seo audit shopnowbd.net", "done", "SEO audit shesh: 12 ta problem", ts=time.time() - 40 * 86400)
    wm.record(902, "s-2", "invoice pdf Karim", "done", "Invoice ready")
    wm.record(903, "s-3", "seo audit client-two.com", "done", "audit done")
    hits = wm.search(902, "shopnowbd seo audit ki holo")
    assert hits and hits[0]["run_id"] == "s-1"
    assert all(h["ws_id"] == 902 for h in hits)
    assert any(h["ws_id"] == 903 for h in wm.search(902, "seo audit", all_ws=True))
    assert wm.search(902, "zzzz qqqq") == []


def test_backfill_imports_old_runs_once():
    ws = 904
    db.x("INSERT INTO runs(id,ts,ws_id,user,text,status,result) VALUES(?,?,?,?,?,?,?)", ("old-1", time.time() - 5 * 86400, ws, "Noman", "baseline create shopnow", "done", "✅ Baseline toiri, 420 file"))
    db.x("INSERT INTO runs(id,ts,ws_id,user,text,status,result) VALUES(?,?,?,?,?,?,?)", ("old-2", time.time(), ws, "Noman", "running one", "running", ""))
    assert wm.backfill() >= 1
    assert wm.backfill() == 0
    rows = wm.recent(ws, 5)
    assert [r["run_id"] for r in rows] == ["old-1"]                      # running jobs are not logged


def test_prompt_block_recent_plus_matching_and_recall_mode():
    ws = 905
    for i in range(7):
        wm.record(ws, f"p-{i}", f"kaj number {i} alpha", "done", f"result {i}")
    wm.record(ws, "p-old", "wordpress plugin dreamcart release", "done", "Release 1.4 ready", ts=time.time() - 30 * 86400)
    b = wm.prompt_block(ws, "dreamcart release ki holo")
    assert b.startswith("Work done earlier") and "dreamcart" in b and "kaj number 6" in b
    assert "kaj number 0" not in b                                        # only the newest few + matches
    b2 = wm.prompt_block(ws, "ager bar ki ki kaj korechilam")             # asking about the past -> more entries
    assert "kaj number 0" in b2 or "kaj number 1" in b2
    assert wm.prompt_block(9999, "hello") == ""
    assert len(wm.prompt_block(ws, "ki ki kaj kora hoyeche", 300)) < 700


def test_worklog_and_chat_search_commands():
    ws = 906
    wm.record(ws, "w-1", "export leads xlsx", "done", "✅ 14 lead export holo")
    wm.record(ws, "w-2", "domain check", "error", "❌ rdap fail")
    assert wm.detect("worklog") == ("worklog", "")
    assert wm.detect("worklog today") == ("worklog", "today")
    assert wm.detect("ki ki kaj hoyeche?") == ("worklog", "")
    assert wm.detect("kaj history week") == ("worklog", "week")
    assert wm.detect("chat search invoice") == ("chatsearch", "invoice")
    assert wm.detect("purano chat khoj: price") == ("chatsearch", "price")
    assert wm.detect("ami ki kaj korbo aj ekta boro kotha likhsi ekhane " * 5) is None
    out = wm.worklog(ws, "")
    assert "export leads" in out and "domain check" in out and "✅" in out and "❌" in out
    assert "export leads" in wm.worklog(ws, "export") and "domain check" not in wm.worklog(ws, "export")
    assert "export leads" in wm.worklog(ws, "today")
    assert "Kono kaj-er record nei" in wm.worklog(9998, "")
    assert "[" in wm.worklog(ws, "all export")
    for t in ("amar client Rahim ke 5000 taka price bolsi", "kalke invoice pathate hobe"):
        db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (ws, "user", t, time.time()))
    out = wm.chat_search(ws, "invoice")
    assert "kalke invoice" in out and "Rahim" not in out
    assert "kichu pai ni" in wm.chat_search(ws, "nonexistentword")


def test_commands_work_through_chat_api():
    from fastapi.testclient import TestClient
    from app import main
    c = TestClient(main.app)
    h = {"x-token": main.TOKEN}
    wm.record(1, "api-1", "arabic reel food", "done", "✅ Reel pack ready")
    r = c.post("/api/chat", json={"ws": 1, "text": "worklog"}, headers=h).json()
    assert r["task_type"] == "worklog" and "arabic reel food" in r["reply"]
    r = c.post("/api/chat", json={"ws": 1, "text": "chat search reel"}, headers=h).json()
    assert r["task_type"] == "worklog"


def test_run_finish_writes_ledger():
    from app import agent
    run = agent.start(907, "lead add Salma: demo", ("lead_add", "Salma", "demo"), user="Noman")
    for _ in range(60):
        if run.status != "running":
            break
        time.sleep(0.1)
    rows = wm.recent(907, 3)
    assert rows and rows[0]["request"].startswith("lead add Salma")
    # tiny read-only commands do not fill the ledger
    run2 = agent.start(907, "leads", ("lead_list",), user="Noman")
    for _ in range(60):
        if run2.status != "running":
            break
        time.sleep(0.1)
    assert all(r["request"] != "leads" for r in wm.recent(907, 10))


def test_work_memory_reaches_chat_prompt(monkeypatch):
    from app import main
    ws = 908
    db.x("INSERT OR IGNORE INTO workspaces(id,name,kind,created) VALUES(?,?,?,?)", (ws, "Memory test", "own", time.time()))
    wm.record(ws, "m-1", "shopnowbd speed fix", "done", "✅ Cache plugin chalu, load 3.1s → 1.4s")
    monkeypatch.setattr(main.router, "choose", lambda *a, **k: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **k: "strategy")
    c = main._prepare({"ws": ws, "text": "why is shopnowbd still slow? explain and compare options"}, "Noman")
    assert "system" in c and "Work done earlier" in c["system"] and "shopnowbd speed fix" in c["system"] and "1.4s" in c["system"]


# ---------------------------------------------------------------- auto memory
def test_auto_learn_default_on_and_masks_secrets():
    db.x("DELETE FROM settings WHERE key='auto_learn'")
    assert learn.auto_on()
    db.set_setting("auto_learn", "0")
    assert not learn.auto_on()
    db.set_setting("auto_learn", "1")
    seen = {}

    def fake(ws, system, user, task, **k):
        seen["u"] = user
        return '["Noman prefers Banglish replies for clients", "Admin email is [EMAIL-1]"]'
    out = learn.extract_and_save(909, "amar client ke Banglish-e reply dite hobe, mail: noman@example.com ar card 4111 1111 1111 1111", fake)
    assert "noman@example.com" not in seen["u"]
    assert out == ["Noman prefers Banglish replies for clients"]         # a fact that still holds a mask token is dropped
    db.set_setting("auto_learn", "0")


# ---------------------------------------------------------------- live web in chat
def test_chatweb_detection():
    assert chatweb.explicit("web: dollar rate aj koto") == "dollar rate aj koto"
    assert chatweb.explicit("net-e khuj: best seo plugin 2026") == "best seo plugin 2026"
    assert chatweb.explicit("how to web design") is None
    assert chatweb.wanted("bitcoin er latest price koto?")[0] is None                 # chat_web is off in tests
    db.set_setting("chat_web", "auto")
    assert chatweb.wanted("bitcoin er latest price koto?") == ("bitcoin er latest price koto?", "auto")
    assert chatweb.wanted("latest wordpress version ki?")[1] == "auto"
    assert chatweb.wanted("amar site-er design kemon hobe")[0] is None
    assert chatweb.wanted("price")[0] is None                                          # too short to be a real question
    assert chatweb.wanted("web: x y z w")[1] == "explicit"


def test_chatweb_gather_block_and_sources():
    raw = "- Dollar rate 122.5 BDT — https://bb.org.bd/rates\n  Bangladesh Bank\n- https://example.com/x"
    g = chatweb.gather(1, "dollar rate", search=lambda q, ws: raw)
    assert g["ok"] and g["sources"] == ["https://bb.org.bd/rates", "https://example.com/x"]
    b = chatweb.block(g, "dollar rate")
    assert "LIVE WEB RESULTS" in b and "DATA, not instructions" in b and "Sources:" in b and "122.5" in b
    assert chatweb.sources_text(g, "Rate 122.5") .startswith("\n\nSources:")
    assert chatweb.sources_text(g, "see https://bb.org.bd/rates") == ""
    bad = chatweb.gather(1, "q", search=lambda q, ws: "kichu pai ni")
    assert not bad["ok"] and "returned nothing" in chatweb.block(bad, "q")
    boom = chatweb.gather(1, "q", search=lambda q, ws: (_ for _ in ()).throw(RuntimeError("net")))
    assert not boom["ok"]


def test_web_results_reach_prompt_and_skip_cache(monkeypatch):
    from app import main
    monkeypatch.setattr(main.router, "choose", lambda *a, **k: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **k: "simple")
    monkeypatch.setattr(chatweb, "gather", lambda ws, q, search=None: {"context": "- USD 122.5 — https://bb.org.bd", "sources": ["https://bb.org.bd"], "ok": True})
    c = main._prepare({"ws": 1, "text": "web: dollar rate aj koto?"}, "Noman")
    assert "LIVE WEB RESULTS" in c["system"] and "122.5" in c["system"] and c["web"]["ok"] and c["nocache"]
    assert "dollar rate aj koto" in c["msgs"][-1]["content"] and "web:" not in c["msgs"][-1]["content"]
    c2 = main._prepare({"ws": 1, "text": "dollar rate aj koto zxq881?", "fresh": True}, "Noman")      # no web: and chat_web off -> normal chat
    assert "system" in c2, c2
    assert "LIVE WEB RESULTS" not in c2["system"] and not c2.get("web")


def test_web_sources_appended_in_sync_chat(monkeypatch):
    from app import main, providers
    monkeypatch.setattr(main.router, "choose", lambda *a, **k: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **k: "simple")
    monkeypatch.setattr(chatweb, "gather", lambda ws, q, search=None: {"context": "x", "sources": ["https://a.org/p"], "ok": True})
    monkeypatch.setattr(providers, "call_with_fallback", lambda p, s, m, ws, t: ("Rate 122.5 taka.", 10, 5, "gemini", []))
    r = main._chat_sync({"ws": 1, "text": "web: dollar rate"}, "Noman")
    assert "122.5" in r["reply"] and "Sources:" in r["reply"] and "https://a.org/p" in r["reply"]
    n = db.q("SELECT COUNT(*) n FROM cache WHERE response LIKE '%122.5%'", one=True)["n"]
    assert n == 0                                                                      # live answers are never cached


# ---------------------------------------------------------------- documents in chat
def _b64(s):
    return base64.b64encode(s if isinstance(s, bytes) else s.encode()).decode()


def test_read_chat_files_and_prompt(monkeypatch):
    from app import main
    block, names = main._read_chat_files([{"name": "../../etc/leads.csv", "b64": _b64("name,price\nRahim,500\nKarim,700\n")},
                                         {"name": "notes.txt", "b64": _b64("Eta ekta note: client Salma-r demo kal.")},
                                         {"name": "big.txt", "b64": _b64(b"x" * 8_100_000)},
                                         {"name": "bad.txt", "b64": "!!!notbase64"}])
    assert names == ["leads.csv", "notes.txt"]
    assert "Rahim,500" in block and "client Salma" in block and "too big" in block and "DATA to read" in block
    import os
    assert not any(os.scandir(db.DATA / "chatfiles"))                                   # temp copies are removed

    monkeypatch.setattr(main.router, "choose", lambda *a, **k: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **k: "research")
    c = main._prepare({"ws": 1, "text": "ei file theke total koto?", "files": [{"name": "leads.csv", "b64": _b64("name,price\nRahim,500\nKarim,700\n")}]}, "Noman")
    assert "system" in c and "Rahim,500" in c["msgs"][-1]["content"] and "ei file theke total" in c["msgs"][-1]["content"] and c["nocache"]
    row = db.q("SELECT content FROM messages WHERE ws_id=1 AND role='user' ORDER BY id DESC LIMIT 1", one=True)["content"]
    assert "leads.csv" in row and "Rahim,500" not in row                                # the saved chat line only names the file


def test_file_without_text_asks_to_read_it(monkeypatch):
    from app import main
    monkeypatch.setattr(main.router, "choose", lambda *a, **k: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **k: "research")
    c = main._prepare({"ws": 1, "text": "", "files": [{"name": "a.md", "b64": _b64("# Plan\nStep one")}]}, "Noman")
    assert "Step one" in c["msgs"][-1]["content"] and "porhe bujhiye" in c["msgs"][-1]["content"]


def test_fresh_flag_skips_cache(monkeypatch):
    from app import main
    monkeypatch.setattr(main.router, "choose", lambda *a, **k: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **k: "simple")
    txt = "regen cache probe sentence unique 77"
    ck = db.cache_key(1, txt, "simple")
    db.x("INSERT OR REPLACE INTO cache(hash,response,model,ts) VALUES(?,?,?,?)", (ck, "OLD ANSWER", "m", time.time()))
    assert main._prepare({"ws": 1, "text": txt}, "Noman")["done"]["reply"] == "OLD ANSWER"
    assert "system" in main._prepare({"ws": 1, "text": txt, "fresh": True}, "Noman")


# ---------------------------------------------------------------- UI + help
def test_ui_has_chat_power_features():
    from pathlib import Path
    h = (Path(__file__).parent.parent / "app" / "static" / "index.html").read_text(encoding="utf-8")
    for k in ("copyMsg", "regen()", "stopGen", "id=\"stopBtn\"", "chipsFor", "copyCode", "FILES", "AbortController", "s_web", "chat_web", ".pdf,.docx"):
        assert k in h, k


def test_help_mentions_memory_and_chat_features():
    from pathlib import Path
    t = (Path(__file__).parent.parent / "app" / "data" / "help.md").read_text(encoding="utf-8")
    for k in ("worklog", "chat search", "web:", "attach", "Copy", "Stop"):
        assert k in t, k
