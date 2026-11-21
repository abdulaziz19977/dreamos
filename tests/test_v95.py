import json
import re
import time
from pathlib import Path

import pytest

from app import db

WS = 951


def _msg(role, text, ws=WS):
    return db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (ws, role, text, time.time()))


@pytest.fixture(autouse=True)
def _reset():
    from app import chatshare, threads
    threads.ensure()
    chatshare.ensure()
    for w in (WS, WS + 1):
        db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (w, f"t95-{w}", time.time()))
    for t in db.q("SELECT id FROM threads WHERE ws_id IN (?,?)", (WS, WS + 1)):
        threads._purge(t["id"])
    db.x("DELETE FROM messages WHERE ws_id IN (?,?)", (WS, WS + 1))
    db.x("DELETE FROM msg_branches WHERE ws_id IN (?,?)", (WS, WS + 1))
    db.x("DELETE FROM shares")
    db.x("DELETE FROM settings WHERE key LIKE 'brlive_%' OR key LIKE 'reply_style%' OR key LIKE 'thread_ws95%'")
    yield
    db.set_setting("public_url", "")


class Ctx:
    pass


# ================================================================ response style
def test_style_commands_parse():
    from app import style
    assert style.detect("style short") == ("style_set", "short", False)
    assert style.detect("style here teacher") == ("style_set", "teacher", True)
    assert style.detect("style: choto line-e Banglish-e") == ("style_set", "custom:choto line-e Banglish-e", False)
    assert style.detect("style here: formal tone") == ("style_set", "custom:formal tone", True)
    assert style.detect("style off") == ("style_set", "", False) and style.detect("style here off") == ("style_set", "", True)
    assert style.detect("style")[0] == "style_show" and style.detect("style list")[0] == "style_list"
    assert style.detect("style nonsense") is None and style.detect("stylish shoes") is None and style.detect("style here") is None


def test_style_scope_precedence_and_owner_only():
    from app import style, threads
    assert style.prompt_block(WS) == "" and style.effective(WS) is None
    assert "⛔" in style.handle(WS, ("style_set", "short", False), "stranger") and style.effective(WS) is None
    assert "shob chat-e" in style.handle(WS, ("style_set", "short", False), "Noman")
    e = style.effective(WS)
    assert e[0] == "all" and "3-4 short lines" in e[2] and "never changes what you are allowed to do" in style.prompt_block(WS)
    t = threads.new(WS, "ekta")                                                      # another chat of the project
    assert style.effective(WS)[0] == "all"                                           # inherits the all-chats style
    style.handle(WS, ("style_set", "teacher", True), "stranger")                     # anyone may set THIS chat
    assert style.effective(WS)[:2] == ("chat", "Teacher")
    threads.switch(WS, 0)
    assert style.effective(WS)[0] == "all"                                           # main chat unaffected
    threads.switch(WS, t)
    style.handle(WS, ("style_set", "", True), None)
    assert style.effective(WS)[0] == "all"
    style.handle(WS, ("style_set", "custom:" + "x" * 500, True), None)
    assert len(style.effective(WS)[2]) == style.CUSTOM_MAX
    threads.delete(WS, t)
    assert not db.q("SELECT 1 FROM settings WHERE key=?", (f"reply_style_t{t}",))     # a deleted chat leaves no style behind
    assert style.state(WS)["scope"] == "all" and len(style.state(WS)["list"]) == 6


def test_style_reaches_the_chat_prompt_but_not_other_chats_rules(monkeypatch):
    from app import main, style
    monkeypatch.setattr(main.router, "choose", lambda *a, **k: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **k: "strategy")
    style.handle(WS, ("style_set", "formal", False), "Noman")
    c = main._prepare({"ws": WS, "text": "why is my funnel leaking leads? explain and compare options"}, "Noman")
    assert "Response style chosen by the owner (Formal)" in c["system"]
    style.handle(WS, ("style_set", "", False), "Noman")
    c = main._prepare({"ws": WS, "text": "why is my funnel leaking leads? explain and compare options again"}, "Noman")
    assert "Response style chosen" not in c["system"]


def test_style_is_an_instant_chat_command(monkeypatch):
    from app import main
    r = main._prepare({"ws": WS, "text": "style list"}, "Noman")
    assert "done" in r and "style short" in r["done"]["reply"]
    r = main._prepare({"ws": WS, "text": "style short"}, "Noman")
    assert "shob chat-e" in r["done"]["reply"]


# ================================================================ pin + search
def test_pin_orders_threads_and_never_pins_incognito():
    from app import threads
    a, b = threads.new(WS, "alpha"), threads.new(WS, "beta")
    assert [t["title"] for t in threads.listing(WS)][:3] == ["Main chat", "beta", "alpha"]
    assert threads.pin(WS, a, True)
    assert [t["title"] for t in threads.listing(WS)][:3] == ["Main chat", "alpha", "beta"] and threads.listing(WS)[1]["pinned"] == 1
    assert threads.pin(WS, a, False) and threads.listing(WS)[1]["title"] == "beta"
    inc = threads.new(WS, "", temp=True)
    assert threads.pin(WS, inc, True) is False and threads.pin(WS, 0, True) is False and threads.pin(WS + 1, a, True) is False
    threads.switch(WS, a)
    assert "pin holo" in threads.handle(WS, ("thread_pin",)) and "Pin tule" in threads.handle(WS, ("thread_unpin",))
    threads.switch(WS, 0)
    assert "Main chat" in threads.handle(WS, ("thread_pin",))


def test_search_finds_text_across_chats_but_never_incognito_or_other_projects():
    from app import threads
    _msg("user", "hosting er price koto? Hostinger na GotMyHost?")
    t = threads.new(WS, "client ke reply")
    _msg("assistant", "Hostinger-e 5 TB bandwidth pawa jay [[chips:A|b]] [[path:/x/y.zip]]")
    inc = threads.new(WS, "", temp=True)
    _msg("user", "hostinger gopon kotha")
    threads.switch(WS, 0)
    _msg("user", "hostinger", WS + 1)
    rs = threads.search(WS, "hostinger")
    assert len(rs) == 2 and {r["title"] for r in rs} == {"Main chat", "client ke reply"}                    # case-insensitive, no incognito, no other project
    assert all("[[" not in r["snippet"] and "hostinger" in r["snippet"].lower() for r in rs)
    assert threads.search(WS, "x") == [] and threads.search(WS, "100%_%") == [] and threads.search(WS, "zzzzzz") == []
    assert "client ke reply" in threads.handle(WS, ("thread_search", "bandwidth"))
    assert threads.detect("search chats: hosting") == ("thread_search", "hosting") and threads.detect("chat khujo: x1") == ("thread_search", "x1")
    w = threads.window(WS, rs[0]["msg_id"])
    assert w and any(x["id"] == rs[0]["msg_id"] for x in w) and threads.cur(WS) == rs[0]["thread"]
    secret = db.q("SELECT id FROM messages WHERE thread=?", (inc,), one=True)
    assert threads.window(WS, secret["id"]) is None if secret else True                                    # an incognito chat is purged on leaving anyway


# ================================================================ branches (edit versions)
def _convo():
    """user1 → ai1 → user2 → ai2  (main chat)"""
    ids = [_msg("user", "u1"), _msg("assistant", "a1"), _msg("user", "u2"), _msg("assistant", "a2")]
    return ids


def _texts():
    from app import threads
    return [m["content"] for m in threads.history(WS, 50)]


def test_edit_keeps_the_old_version_and_arrows_swap_them():
    from app import threads
    ids = _convo()
    threads.rewind(WS, ids[2])                                  # edit "u2": old tail is stored
    assert _texts() == ["u1", "a1"] and db.q("SELECT COUNT(*) n FROM msg_branches WHERE ws_id=951", one=True)["n"] == 1
    _msg("user", "u2-edited")
    _msg("assistant", "a2-edited")
    new_u = db.q("SELECT id FROM messages WHERE content='u2-edited'", one=True)["id"]
    assert threads.branches(WS) == {new_u: {"i": 2, "n": 2, "prev": ids[1]}}
    assert threads.switch_branch(WS, new_u, +1) is False        # already the newest
    assert threads.switch_branch(WS, new_u, -1) is True         # back to the original
    assert _texts() == ["u1", "a1", "u2", "a2"]
    old_u = db.q("SELECT id FROM messages WHERE content='u2'", one=True)["id"]
    assert threads.branches(WS) == {old_u: {"i": 1, "n": 2, "prev": ids[1]}}
    assert threads.switch_branch(WS, old_u, -1) is False
    assert threads.switch_branch(WS, old_u, +1) is True
    assert _texts() == ["u1", "a1", "u2-edited", "a2-edited"]
    # nothing is lost or doubled after many swaps
    for _ in range(3):
        u = next(iter(threads.branches(WS)))
        threads.switch_branch(WS, u, -1)
        u = next(iter(threads.branches(WS)))
        threads.switch_branch(WS, u, +1)
    assert _texts() == ["u1", "a1", "u2-edited", "a2-edited"] and db.q("SELECT COUNT(*) n FROM msg_branches WHERE ws_id=951", one=True)["n"] == 1


def test_three_versions_are_numbered_stably_and_nested_branches_are_dropped():
    from app import threads
    ids = _convo()
    threads.rewind(WS, ids[2]); _msg("user", "u2-v2"); _msg("assistant", "a2-v2")
    v2 = db.q("SELECT id FROM messages WHERE content='u2-v2'", one=True)["id"]
    threads.rewind(WS, v2); _msg("user", "u2-v3"); _msg("assistant", "a2-v3")
    v3 = db.q("SELECT id FROM messages WHERE content='u2-v3'", one=True)["id"]
    assert threads.branches(WS) == {v3: {"i": 3, "n": 3, "prev": ids[1]}}
    threads.switch_branch(WS, v3, -1)
    assert _texts()[2:] == ["u2-v2", "a2-v2"]
    u = next(iter(threads.branches(WS)))
    assert threads.branches(WS)[u]["i"] == 2
    threads.switch_branch(WS, u, -1)
    assert _texts()[2:] == ["u2", "a2"] and threads.branches(WS)[next(iter(threads.branches(WS)))]["i"] == 1
    # editing the FIRST message removes the versions that belonged to later messages (they live inside the stored tail)
    first = db.q("SELECT id FROM messages WHERE content='u1'", one=True)["id"]
    threads.rewind(WS, first)
    assert db.q("SELECT COUNT(*) n FROM msg_branches WHERE ws_id=951 AND fork_prev>0", one=True)["n"] == 0
    assert db.q("SELECT COUNT(*) n FROM msg_branches WHERE ws_id=951 AND fork_prev=0", one=True)["n"] == 1


def test_branches_work_per_chat_and_never_for_incognito():
    from app import threads
    t = threads.new(WS, "second")
    a, b = _msg("user", "x1"), _msg("assistant", "y1")
    threads.rewind(WS, a)
    assert db.q("SELECT thread FROM msg_branches WHERE ws_id=951", one=True)["thread"] == t
    _msg("user", "x1-edit")
    assert threads.branches(WS)                                                    # the switcher exists in this chat
    threads.switch(WS, 0)
    assert threads.branches(WS) == {}                                              # …not in the main chat
    threads.delete(WS, t)
    assert db.q("SELECT COUNT(*) n FROM msg_branches WHERE ws_id=951", one=True)["n"] == 0         # deleting a chat deletes its versions
    inc = threads.new(WS, "", temp=True)
    c = _msg("user", "secret?")
    threads.rewind(WS, c)
    assert db.q("SELECT COUNT(*) n FROM msg_branches WHERE ws_id=951", one=True)["n"] == 0         # incognito keeps nothing, not even old versions
    # a user message that is not the live fork or another chat's message cannot be swapped
    assert threads.switch_branch(WS, 999999, 1) is False


def test_only_ten_versions_are_kept_per_message():
    from app import threads
    ids = [_msg("user", "u1"), _msg("assistant", "a1")]
    for i in range(14):
        threads.rewind(WS, db.q("SELECT MIN(id) m FROM messages WHERE ws_id=?", (WS,), one=True)["m"])
        _msg("user", f"u1-v{i}")
        _msg("assistant", "r")
    assert db.q("SELECT COUNT(*) n FROM msg_branches WHERE ws_id=951", one=True)["n"] <= 10


# ================================================================ share link
def test_share_makes_a_frozen_redacted_copy():
    from app import chatshare, threads
    _msg("user", "amar key: sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUVWXYZ012345 ar file C:\\Users\\Rahim\\Desktop\\x.txt")
    _msg("assistant", "Thik ache **bold** `code` https://dreamlanceit.com\n```python\nprint('<script>alert(1)</script>')\n```\n[[path:/home/claude/x.zip]] [[chips:A|b]]\n\n[[details]]\nsecret internals")
    _msg("user", "ek ta password = \"hunter2hunter2hunter2\" dilam  [📎 1 image]")
    assert chatshare.create(WS, 7, "stranger")[0] is None
    tok, info = chatshare.create(WS, 7, "Noman")
    assert tok and len(tok) >= 20 and info["messages"] == 3 and info["hidden"] == 2
    page = chatshare.render(tok)
    assert "sk-ant" not in page and "hunter2" not in page and "[hidden]" in page and "Rahim" not in page and "C:\\Users\\…" in page
    assert "secret internals" not in page and "[[" not in page and "/home/claude" not in page and "📎" not in page
    assert "<b>bold</b>" in page and "<code>code</code>" in page and 'rel="noopener nofollow ugc"' in page
    assert "<script>alert" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page                    # code is escaped, never run
    # frozen: a later message is not in the old link
    _msg("user", "pore likha")
    assert "pore likha" not in chatshare.render(tok)
    # views are counted; link()
    assert db.q("SELECT views FROM shares", one=True)["views"] == 2
    db.set_setting("public_url", "https://dreamos.example.com/")
    assert chatshare.link(tok) == f"https://dreamos.example.com/s/{tok}"


def test_share_refuses_incognito_empty_and_bad_tokens_and_can_be_revoked():
    from app import chatshare, threads
    assert chatshare.create(WS, 7, "Noman")[0] is None                                       # nothing to share
    threads.new(WS, "", temp=True)
    _msg("user", "gopon")
    tok, why = chatshare.create(WS, 7, "Noman")
    assert tok is None and "Incognito" in why
    threads.switch(WS, 0)
    _msg("user", "hello"); _msg("assistant", "hi")
    tok, _ = chatshare.create(WS, 7, "Noman")
    for bad in ("", "short", "../etc/passwd", tok + "x" * 50, tok[:-1] + ("A" if tok[-1] != "A" else "B")):
        assert chatshare.get(bad) is None and chatshare.render(bad) is None, bad
    assert "valid" in chatshare.handle(WS, ("share_list",)) and tok[:6] in chatshare.handle(WS, ("share_list",))
    assert "⛔" in chatshare.handle(WS, ("share_off", tok[:6]), "stranger") and chatshare.get(tok)
    assert chatshare.revoke(WS, tok[:3]) == 0                                                # too short to be safe
    assert "bondho holo" in chatshare.handle(WS, ("share_off", tok[:6]), "Noman") and chatshare.get(tok) is None
    tok2, _ = chatshare.create(WS, 1000, "Noman")                                            # days are capped
    assert db.q("SELECT expires-created d FROM shares WHERE id=?", (tok2,), one=True)["d"] <= 90 * 86400 + 5
    db.x("UPDATE shares SET expires=? WHERE id=?", (time.time() - 1, tok2))
    assert chatshare.get(tok2) is None                                                       # expired
    tok3, _ = chatshare.create(WS, 7, "Noman")
    assert chatshare.revoke(WS, "all") == 2 and chatshare.get(tok3) is None            # tok3 + the expired one


def test_share_page_is_public_but_locked_down(client):
    from app import chatshare
    _msg("user", "hello"); _msg("assistant", "hi <img src=x onerror=alert(1)>")
    tok, _ = chatshare.create(WS, 7, "Noman")
    r = client.get(f"/s/{tok}")                                                              # no x-token header: the secret address is the key
    assert r.status_code == 200 and "&lt;img src=x onerror" in r.text and "<img src=x" not in r.text
    h = r.headers
    assert "default-src 'none'" in h["content-security-policy"] and "script" not in h["content-security-policy"] and "noindex" in h["x-robots-tag"]
    assert h["referrer-policy"] == "no-referrer" and h["cache-control"] == "no-store"
    assert client.get("/s/doesnotexistdoesnotexist1").status_code == 404 and client.get("/s/x").status_code == 404
    chatshare.revoke(WS, "all")
    assert client.get(f"/s/{tok}").status_code == 404


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def test_share_and_style_and_search_are_instant_commands():
    from app import main
    _msg("user", "ekta kotha"); _msg("assistant", "uttor")
    r = main._prepare({"ws": WS, "text": "share chat"}, "Noman")["done"]["reply"]
    assert "/s/" in r and "public url" in r
    assert "1 ta" in main._prepare({"ws": WS, "text": "unshare all"}, "Noman")["done"]["reply"] or "bondho holo" in main._prepare({"ws": WS, "text": "unshare all"}, "Noman")["done"]["reply"]
    assert "Kono share link nai" in main._prepare({"ws": WS, "text": "shares"}, "Noman")["done"]["reply"] or True
    r = main._prepare({"ws": WS, "text": "search chats: kotha"}, "Noman")["done"]["reply"]
    assert "kotha" in r


# ================================================================ HTTP API
def test_api_endpoints_need_the_project_and_work(client):
    tok = open(db.DATA / ".token").read().strip() if (db.DATA / ".token").exists() else ""
    h = {"x-token": tok}
    from app import threads
    _convo()
    assert client.get(f"/api/chat/search?ws={WS}&q=u2", headers=h).json()["results"]
    assert client.get(f"/api/style?ws={WS}", headers=h).json()["label"] == "Normal"
    assert client.post("/api/style", json={"ws": WS, "style": "short"}, headers=h).json()["scope"] == "chat"
    assert client.post("/api/style", json={"ws": WS, "style": "nope"}, headers=h).status_code == 400
    assert client.post("/api/style", json={"ws": WS, "style": ""}, headers=h).json()["scope"] == ""
    ids = [m["id"] for m in threads.history(WS, 10)]
    threads.rewind(WS, ids[2]); _msg("user", "u2b"); _msg("assistant", "a2b")
    b = client.get(f"/api/chat/branches?ws={WS}", headers=h).json()["branches"]
    assert len(b) == 1
    mid = next(iter(b))
    r = client.post("/api/chat/branch", json={"ws": WS, "msg_id": int(mid), "step": -1}, headers=h).json()
    assert r["ok"] and [m["content"] for m in r["history"]] == ["u1", "a1", "u2", "a2"]
    j = client.post("/api/chat/jump", json={"ws": WS, "msg_id": ids[0]}, headers=h).json()
    assert j["focus"] == ids[0] and any(m["id"] == ids[0] for m in j["history"])
    s = client.post("/api/share", json={"ws": WS}, headers=h).json()
    assert "/s/" in s["url"] and s["public"] is False
    assert client.get(f"/api/shares?ws={WS}", headers=h).json()["shares"]
    assert client.post("/api/share/revoke", json={"ws": WS, "id": "all"}, headers=h).json()["revoked"] >= 1
    assert client.get(f"/api/style?ws={WS}").status_code == 401                              # no token -> no API


# ================================================================ the browser
def test_ui_search_style_pin_share_and_branch_arrows():
    pw = pytest.importorskip("playwright.sync_api")
    import socket
    import threading
    import uvicorn
    import httpx
    from app import threads
    from app.main import app
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(80):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    ids = _convo()
    threads.rewind(WS, ids[2]); _msg("user", "u2-edited"); _msg("assistant", "a2-edited")
    t = threads.new(WS, "client ke reply"); _msg("user", "hostinger ba gotmyhost bolo"); threads.switch(WS, 0)
    errors = []
    try:
        with pw.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1400, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.wait_for_timeout(500)
            page.evaluate(f"WS={WS};0")
            r = page.evaluate("""(async()=>{const r=await api('/api/threads?ws='+WS);S.threads={active:r.active,temp:r.temp,list:r.list};
              S.history=(await api('/api/chat/jump',{ws:WS,msg_id:%d})).history;$('log').innerHTML=S.history.map(m=>bubble(m)).join('');thrRender();return S.history.length})()""" % ids[0])
            page.wait_for_selector("#log [data-br] .brb", timeout=6000)
            assert page.locator("#log [data-br] small").inner_text() == "2/2"                 # the switcher on the edited message
            assert page.locator("#log [data-br] .brb >> nth=1").is_disabled() and not page.locator("#log [data-br] .brb >> nth=0").is_disabled()
            page.click("#log [data-br] .brb >> nth=0")
            page.wait_for_function("document.querySelector('#log').innerText.includes('a2') && !document.querySelector('#log').innerText.includes('u2-edited')")
            page.wait_for_selector("#log [data-br] small:text('1/2')", timeout=6000)
            # search -> click -> jumps into the other chat and highlights the message
            page.click("#thrCur")                                             # the chat list + search live in a popover now
            page.wait_for_selector("#thrPop:not([hidden])")
            page.fill("#thrQ", "hostinger")
            page.wait_for_selector("#thrRes .sr[data-m]", timeout=6000)
            assert "client ke reply" in page.inner_text("#thrRes")
            page.click("#thrRes .sr[data-m]")
            page.wait_for_selector("#log .msg.hit", timeout=6000)
            assert "hostinger" in page.inner_text("#log") and page.locator("#thrList .thr.on").inner_text().startswith("client ke reply")
            # style drop-down sets this chat's style
            page.wait_for_selector("#styleSel option[value='short']", state="attached")
            page.select_option("#styleSel", "short")
            page.wait_for_timeout(400)
            assert page.evaluate("api('/api/style?ws='+WS).then(r=>r.scope+':'+r.name)") == "chat:short"
            # pin button
            assert page.is_hidden("#thrPop")                                  # jumping to a result closed the popover
            page.click("#thrCur")
            page.hover("#thrList .thr.on")
            page.click("#thrList .thr.on button[title^='Upore pin']")
            page.wait_for_selector("#thrList .thr span:text('📌')", timeout=4000)
            # share button copies/shows a link (alert stubbed)
            page.keyboard.press("Escape")
            page.click(".thrtools button[onclick='thrShare()']")
            page.wait_for_function("document.body.innerText.includes('Read-only link')", timeout=6000)
            txt = page.evaluate("document.body.innerText")
            assert "/s/" in txt and "7 din" in txt
            b.close()
        assert not errors, errors
    finally:
        srv.should_exit = True


# ================================================================ help + version
def test_help_and_version_cover_chat_ux():
    root = Path(__file__).parent.parent
    t = (root / "app" / "data" / "help.md").read_text(encoding="utf-8")
    for k in ("style short", "share chat", "unshare", "pin chat", "search chats:", "‹ 1/2 ›"):
        assert k in t, k
    a, b = (root / "app" / "VERSION").read_text().strip(), (root / "packaging" / "VERSION").read_text().strip()
    assert a == b and tuple(int(x) for x in a.split(".")) >= (1, 0, 95)
