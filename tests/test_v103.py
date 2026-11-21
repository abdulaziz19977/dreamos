import time

import pytest

from app import db

WS = 1


def _serve():
    import socket
    import threading
    import httpx
    import uvicorn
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
    return srv, port


@pytest.mark.parametrize("height", [900, 620])
def test_many_chats_never_move_the_panels_below(height):
    """Noman's report: after adding many chats the panels under the Chat box (Memory, Usage) got squeezed. The list is a floating popover now."""
    pw = pytest.importorskip("playwright.sync_api")
    from app import threads
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (WS, "main", time.time()))
    threads.ensure()
    srv, port = _serve()
    errors = []
    made = []
    try:
        with pw.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1400, "height": height})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.wait_for_selector("#thrCur")
            box = lambda sel: page.evaluate("s=>{const r=document.querySelector(s).getBoundingClientRect();return [Math.round(r.top),Math.round(r.height)]}", sel)
            before = {k: box(k) for k in ("#thrBox", "#mem", "#usage")}
            for i in range(40):
                made.append(threads.new(WS, f"Client chat number {i} with a fairly long title"))
            threads.switch(WS, 0)
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#thrCur")
            assert page.locator("#thrList .thr").count() >= 41
            after = {k: box(k) for k in ("#thrBox", "#mem", "#usage")}
            assert after == before, (before, after)                                   # 40 more chats: nothing below moved or shrank
            assert page.is_hidden("#thrPop") and "Main chat" in page.inner_text("#thrCurT")
            # open: floats over the page, fully inside the window, scrolls inside itself
            page.click("#thrCur")
            page.wait_for_selector("#thrPop:not([hidden])")
            r = page.evaluate("(()=>{const r=document.querySelector('#thrPop').getBoundingClientRect();return [r.left,r.top,r.right,r.bottom,innerWidth,innerHeight]})()")
            assert r[0] >= 0 and r[1] >= 0 and r[2] <= r[4] and r[3] <= r[5], r
            assert page.evaluate("(()=>{const l=document.querySelector('#thrList');return l.scrollHeight>l.clientHeight})()")
            assert {k: box(k) for k in ("#thrBox", "#mem", "#usage")} == before       # still nothing moved while it is open
            assert "ta chat" in page.inner_text("#thrCount")
            # pick a chat from the list -> switches, popover closes, button shows it
            page.locator("#thrList .thr", has_text="Client chat number 7 ").first.click()
            page.wait_for_function("document.querySelector('#thrCurT').innerText.includes('number 7')")
            assert page.is_hidden("#thrPop")
            # outside click and Escape close it
            page.click("#thrCur"); page.wait_for_selector("#thrPop:not([hidden])")
            page.mouse.click(700, 200)
            assert page.is_hidden("#thrPop")
            page.click("#thrCur"); page.wait_for_selector("#thrPop:not([hidden])")
            page.keyboard.press("Escape")
            assert page.is_hidden("#thrPop")
            b.close()
    finally:
        threads.switch(WS, 0)
        for t in made:
            try:
                threads.delete(WS, t["id"] if isinstance(t, dict) else t)
            except Exception:
                pass
        srv.should_exit = True
    assert not errors, errors


def test_known_setup_errors_get_a_plain_next_step():
    from app import agent
    h = agent.error_hint(TypeError("open() got an unexpected keyword argument 'metadata_errors'"))
    assert "pip install -U av faster-whisper" in h
    assert "pip install" in agent.error_hint(ModuleNotFoundError("No module named 'pymysql'"))
    assert agent.error_hint(ValueError("something else")) == ""
    assert "av>=" in open("requirements-voice.txt").read()
