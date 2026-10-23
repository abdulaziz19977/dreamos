"""Browser tool (Playwright). One dedicated worker thread owns the browser (Playwright sync API is not thread-safe).
Uses a PERSISTENT profile in data/browser_profile and a VISIBLE window, so the user logs in themselves —
passwords are typed by the user into the real page, never passed through DreamOS or any AI model."""
import queue, threading
from pathlib import Path
from .. import db

_q = queue.Queue()
_started = False
PROFILE = db.DATA / "browser_profile"
_state = {"page": None, "ctx": None, "pw": None}

LOGIN_HINTS = ["input[name='email'][type='text']", "input[name='pass']", "input[type='password']", "form[action*='login']"]


def _worker():
    while True:
        fn, args, out = _q.get()
        try:
            out.put((True, fn(*args)))
        except Exception as e:
            out.put((False, f"{type(e).__name__}: {e}"))


def _run(fn, *args, timeout=90):
    global _started
    if not _started:
        threading.Thread(target=_worker, daemon=True).start()
        _started = True
    out = queue.Queue()
    _q.put((fn, args, out))
    ok, val = out.get(timeout=timeout)
    if not ok:
        raise RuntimeError(val)
    return val


def _page():
    if _state["page"] and not _state["page"].is_closed():
        return _state["page"]
    from playwright.sync_api import sync_playwright
    if not _state["pw"]:
        _state["pw"] = sync_playwright().start()
    headless = db.get_setting("browser_headless", "0") == "1"
    _state["ctx"] = _state["pw"].chromium.launch_persistent_context(str(PROFILE), headless=headless, viewport={"width": 1280, "height": 800})
    _state["page"] = _state["ctx"].pages[0] if _state["ctx"].pages else _state["ctx"].new_page()
    return _state["page"]


def _goto(url):
    pg = _page()
    pg.goto(url, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(2500)
    return pg.url


def _text():
    pg = _page()
    return {"url": pg.url, "title": pg.title(), "text": pg.inner_text("body")[:15000]}


def _login_needed():
    pg = _page()
    for sel in LOGIN_HINTS:
        try:
            if pg.query_selector(sel):
                return True
        except Exception:
            pass
    return "login" in pg.url or "checkpoint" in pg.url


def _shot(path):
    _page().screenshot(path=str(path))
    return str(path)


def _click(sel_or_text):
    pg = _page()
    try:
        pg.get_by_text(sel_or_text, exact=False).first.click(timeout=5000)
    except Exception:
        pg.click(sel_or_text, timeout=5000)
    pg.wait_for_timeout(1500)


def _type(sel, text):
    _page().fill(sel, text)


def _scroll(n):
    pg = _page()
    for _ in range(n):
        pg.mouse.wheel(0, 1600)
        pg.wait_for_timeout(900)


# ---- public tools (permission-checked) ----
def open_url(ctx, url):
    if not ctx.need("browser.read", url, f"Browser e page kholte: {url}"):
        return "DENIED"
    final = _run(_goto, url)
    return f"Opened {final}"


def read_page(ctx, scroll=0):
    if not ctx.need("browser.read", "page", "Current page er text poRte"):
        return "DENIED"
    if scroll:
        _run(_scroll, scroll)
    return _run(_text)


def needs_login(ctx):
    return _run(_login_needed)


def screenshot(ctx, name="shot.png"):
    if not ctx.need("browser.read", "screenshot", "Screenshot nite"):
        return "DENIED"
    d = db.DATA / "shots"
    d.mkdir(exist_ok=True)
    return _run(_shot, d / name)


def click(ctx, target):
    if not ctx.need("browser.interact", target, f"Browser e click korte: {target}"):
        return "DENIED"
    _run(_click, target)
    return "clicked"


def type_text(ctx, selector, text):
    if not ctx.need("browser.interact", selector, f"Browser e lekhte: {selector}"):
        return "DENIED"
    _run(_type, selector, text)
    return "typed"


def _cookies_txt(path):
    lines = ["# Netscape HTTP Cookie File"]
    for c in _page().context.cookies():
        dom = c["domain"]
        lines.append("\t".join([dom, "TRUE" if dom.startswith(".") else "FALSE", c.get("path", "/"),
                                "TRUE" if c.get("secure") else "FALSE", str(int(c.get("expires", 0) or 0)), c["name"], c["value"]]))
    Path(path).write_text("\n".join(lines))
    return str(path)


def export_cookies(ctx):
    """Session cookies -> local cookies.txt so yt-dlp can fetch a video you can already see. Stays on this PC."""
    if not ctx.need("browser.interact", "session-cookies", "Tomar logged-in session cookie ei PC te video download er jonno use korte (kothao pathano hobe na)"):
        return None
    return _run(_cookies_txt, db.DATA / "cookies.txt")
