"""Release gate: DreamOS clicks through its own UI in a real browser before every update.
Every Control center tab, Settings section, the model chip (each provider tab), the Workspace, light + dark theme, phone width,
a chat message and help — any JavaScript error, failed request (4xx/5xx) or empty tab fails the build."""
import os
import socket
import subprocess
import sys
import tempfile
import time

import pytest

pw = pytest.importorskip("playwright.sync_api")


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def server():
    port = _port()
    data = tempfile.mkdtemp(prefix="dreamos_ui_")
    env = {**os.environ, "DREAMOS_DATA": data, "DREAMOS_SUPERVISE": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env=env)
    import httpx
    for _ in range(60):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    yield f"http://127.0.0.1:{port}"
    proc.terminate()
    proc.wait(10)


TABS = "h g c i t m k o a s v b w r d x y p u n l".split()
ALLOWED_FAIL = ("/api/oauth/status", "/api/voice", "/api/don/hello", "favicon", "/api/models/list")   # need keys / network


def test_every_screen_opens_without_errors(server):
    errors, bad = [], []
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        for theme, vp in (("dark", {"width": 1440, "height": 900}), ("light", {"width": 390, "height": 844})):
            page = b.new_page(viewport=vp)
            page.on("pageerror", lambda e: errors.append(f"{theme} pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"{theme} console: {m.text}") if m.type == "error" and "Failed to load resource" not in m.text else None)
            page.on("response", lambda r: bad.append(f"{theme} {r.status} {r.url}") if r.status >= 400 and not any(a in r.url for a in ALLOWED_FAIL) else None)
            page.goto(server + "/", wait_until="networkidle")
            if theme == "light":
                page.evaluate("document.documentElement.dataset.theme='light'")
            page.wait_for_timeout(800)
            # model chip + every provider tab (key boxes when nothing is connected)
            page.click("#mchip")
            page.wait_for_timeout(300)
            for i in range(len(page.query_selector_all("#mpop .ptab"))):
                page.locator("#mpop .ptab").nth(i).click()
                page.wait_for_timeout(250)
            assert page.query_selector("#mpop .kbox") or page.query_selector("#mpop .popt"), "model popover empty"
            page.mouse.click(5, vp["height"] - 5)
            # control center, every tab
            page.evaluate("openModels()")
            page.wait_for_timeout(600)
            for tab in TABS:
                page.evaluate(f"ctab('{tab}')")
                page.wait_for_function("document.getElementById('ctl').innerText.trim().length>0 && !document.getElementById('ctl').innerText.includes('anchhi…')", timeout=8000)
                assert "undefined" not in page.inner_text("#ctlHead"), tab
            page.evaluate("document.getElementById('dlgCtl').close()")
            # settings, every section
            page.evaluate("openSettings()")
            page.wait_for_timeout(500)
            for sec in ("ai", "cloud", "local", "assist", "work", "ads"):
                page.evaluate(f"setSec('{sec}')")
                page.wait_for_timeout(120)
            page.evaluate("document.getElementById('dlgSet').close()")
            # workspace
            page.evaluate("openWS()")
            page.wait_for_timeout(1200)
            assert page.is_visible("#wsv") and page.inner_text("#wsRuns").strip()
            page.evaluate("closeWS()")
            # a chat message and help
            page.fill("#inp", "help")
            page.press("#inp", "Enter")
            page.wait_for_timeout(1500)
            page.fill("#inp", "kemon acho?")
            page.press("#inp", "Enter")
            page.wait_for_timeout(2000)
            assert "Failed to fetch" not in page.inner_text("#caption")
            page.close()
        b.close()
    assert not errors, "\n".join(errors[:10])
    assert not bad, "\n".join(bad[:10])
