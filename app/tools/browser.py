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
    from ..browserkit import launch_persistent
    _state["ctx"] = launch_persistent(_state["pw"], str(PROFILE), headless=headless, viewport={"width": 1280, "height": 800})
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


def _locate(sel_or_text):
    pg = _page()
    loc = pg.get_by_text(sel_or_text, exact=False).first
    try:
        if loc.count():
            return loc
    except Exception:
        pass
    return pg.locator(sel_or_text).first


def _label(loc):
    """Visible text / value / aria-label of the element (what a human would read on the button)."""
    try:
        return loc.evaluate("e => [e.innerText, e.value, e.getAttribute('aria-label'), e.getAttribute('title'), e.getAttribute('name')].filter(Boolean).join(' ')")[:200]
    except Exception:
        return ""


def _click(sel_or_text, force=False):
    from . import gate
    loc = _locate(sel_or_text)
    lab = _label(loc)
    if not force and gate.is_go_live(sel_or_text, lab):
        return "GATE:" + (lab or sel_or_text)[:80]
    loc.click(timeout=5000)
    _page().wait_for_timeout(1500)
    return "clicked"


def _type(sel, text):
    _page().fill(sel, text)


def _scroll(n):
    pg = _page()
    for _ in range(n):
        pg.mouse.wheel(0, 1600)
        pg.wait_for_timeout(900)


def _b64(raw):
    import base64
    return base64.b64encode(raw).decode()


def _video_frames(n):
    """Seek the page's <video> to n evenly spaced points and screenshot the element (JPEG, small)."""
    pg = _page()
    v = pg.query_selector("video")
    if not v:
        return []
    dur = pg.evaluate("v => { v.pause(); return isFinite(v.duration) ? v.duration : 0 }", v)
    out = []
    for i in range(n):
        t = (dur * (i + 0.5) / n) if dur else i * 5
        try:
            pg.evaluate("([v,t]) => { v.currentTime = t }", [v, t])
            pg.wait_for_timeout(1200)
            out.append({"t": round(t, 1), "mime": "image/jpeg", "b64": _b64(v.screenshot(type="jpeg", quality=60))})
        except Exception:
            break
    return out


def _scroll_shots(n, step):
    pg = _page()
    out = []
    for _ in range(n):
        out.append({"mime": "image/jpeg", "b64": _b64(pg.screenshot(type="jpeg", quality=55))})
        pg.mouse.wheel(0, step)
        pg.wait_for_timeout(1500)
    return out


# ---- numbered elements: the agent reads the page as a list and acts on [n] (like a person pointing) ----
_ELEMS_JS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none' && r.bottom > -50 && r.top < innerHeight * 3; };
  const els = [...document.querySelectorAll('a[href],button,input,select,textarea,[role=button],[role=link],[role=tab],[role=menuitem],[onclick],summary,label[for]')]
    .filter(vis).slice(0, 160);
  return els.map((e, i) => { e.setAttribute('data-dos-ref', String(i + 1));
    const t = (e.innerText || e.value || e.getAttribute('aria-label') || e.getAttribute('placeholder') || e.getAttribute('title') || e.getAttribute('name') || '').replace(/\\s+/g, ' ').trim().slice(0, 80);
    return {ref: i + 1, tag: e.tagName.toLowerCase(), type: (e.getAttribute('type') || '').toLowerCase(), text: t,
            href: e.tagName === 'A' ? (e.getAttribute('href') || '').slice(0, 120) : '',
            ac: (e.getAttribute('autocomplete') || '').toLowerCase(), name: (e.getAttribute('name') || e.id || '').toLowerCase()}; });
}"""
SECRET_FIELD = ("password", "cc-", "card", "cvv", "cvc", "otp", "pin", "iban", "account-number", "nid", "passport", "ssn")


def _elements():
    pg = _page()
    els = pg.evaluate(_ELEMS_JS)
    txt = pg.inner_text("body")[:6000]
    return {"url": pg.url, "title": pg.title(), "text": txt, "elements": els}


def _ref(ref):
    return _page().locator(f'[data-dos-ref="{int(ref)}"]').first


def _click_ref(ref, force=False):
    from . import gate
    loc = _ref(ref)
    lab = _label(loc)
    if not force and gate.is_go_live(lab):
        return "GATE:" + lab[:80]
    try:
        loc.click(timeout=6000)
    except Exception:
        loc.evaluate("e => e.click()")
    pg = _page()
    try:
        pg.wait_for_load_state("domcontentloaded", timeout=8000)
    except Exception:
        pass
    pg.wait_for_timeout(1200)
    return f"clicked [{ref}] {lab[:60]} → {pg.url}"


def _type_ref(ref, text, submit=False):
    loc = _ref(ref)
    info = loc.evaluate("e => [(e.getAttribute('type')||'').toLowerCase(), (e.getAttribute('autocomplete')||'').toLowerCase(), (e.getAttribute('name')||e.id||'').toLowerCase()].join(' ')")
    if any(k in info for k in SECRET_FIELD):
        return "SECRET_FIELD"
    loc.fill(text, timeout=6000)
    if submit:
        loc.press("Enter")
        try:
            _page().wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception:
            pass
        _page().wait_for_timeout(1500)
    return f"typed into [{ref}]" + (" + Enter" if submit else "")


def _back():
    _page().go_back(timeout=20000)
    _page().wait_for_timeout(1000)
    return _page().url


def _jpeg():
    return _page().screenshot(type="jpeg", quality=60)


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
    r = _run(_click, target)
    if str(r).startswith("GATE:"):
        from . import gate
        return gate.hold(ctx, r[5:], "browser")
    return r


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


def video_frames(ctx, n=4):
    if not ctx.need("browser.read", "video-frames", "Video r kichu frame (screenshot) nite — visual analyze korar jonno"):
        return []
    return _run(_video_frames, max(1, min(int(n), 8)), timeout=120)


def scroll_shots(ctx, n=3, step=900):
    if not ctx.need("browser.read", "screenshots", "Page scroll kore kichu screenshot nite"):
        return []
    return _run(_scroll_shots, max(1, min(int(n), 6)), int(step), timeout=120)
