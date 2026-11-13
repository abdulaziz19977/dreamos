"""site check <folder|url> — look at a built website the way a person would.
Static (always): broken local links/images, missing title / viewport / alt text, more than one H1.
Browser (when Playwright + Chromium are installed): desktop + mobile screenshots, console errors, failed requests,
sideways scrolling on mobile. Screenshots are saved in <data>/exports and shown as download buttons."""
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from .. import db

SKIP = {"node_modules", "vendor", ".git", "dist", "build", "__pycache__"}


class _P(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.title, self.viewport, self.h1, self.noalt = [], False, False, 0, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.title = True
        if tag == "meta" and (a.get("name") or "").lower() == "viewport":
            self.viewport = True
        if tag == "h1":
            self.h1 += 1
        if tag == "img" and not (a.get("alt") or "").strip():
            self.noalt += 1
        for k in ("href", "src"):
            v = a.get(k)
            if v and tag in ("a", "link", "script", "img", "source"):
                self.refs.append(v)


RAW_RX = re.compile(r"\{\s*['\"][a-z_]+['\"]\s*:|\[object Object\]|\$\{[a-zA-Z_.]+\}|\{\{\s*[a-zA-Z_.]+\s*\}\}|\bundefined\b|\bNaN\b|\bNone\b(?=\s*<)")


def _visible_text(html_text):
    """Text a visitor actually sees (no script / style / tags), entities decoded."""
    import html as _h
    t = re.sub(r"(?is)<(script|style|noscript|template)[^>]*>.*?</\1>", " ", html_text)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return _h.unescape(t)


def static_check(folder):
    """-> (issues list, pages count)."""
    root = Path(folder).expanduser()
    pages = [p for p in root.rglob("*.html") if not (set(p.relative_to(root).parts) & SKIP)][:200]
    issues = []
    for page in pages:
        rel = page.relative_to(root)
        p = _P()
        try:
            p.feed(page.read_text(encoding="utf-8", errors="ignore"))
        except Exception as e:
            issues.append(f"{rel}: HTML porte parlam na ({e})")
            continue
        raw = RAW_RX.search(_visible_text(page.read_text(encoding="utf-8", errors="ignore")))
        if raw:
            issues.append(f"{rel}: page-e code / object lekha dekhachhe: '{raw.group(0)[:60]}' (render bug)")
        if not p.title:
            issues.append(f"{rel}: <title> nai")
        if not p.viewport:
            issues.append(f"{rel}: mobile viewport meta nai")
        if p.h1 != 1:
            issues.append(f"{rel}: H1 {p.h1} ta (1 ta hoya uchit)")
        if p.noalt:
            issues.append(f"{rel}: {p.noalt} ta chobir alt text nai")
        for ref in p.refs:
            if re.match(r"^(https?:|mailto:|tel:|#|data:|javascript:|//)", ref) or "{{" in ref:
                continue
            target = (page.parent / ref.split("#")[0].split("?")[0]).resolve()
            if ref.split("#")[0] and not target.exists():
                issues.append(f"{rel}: link/file nai → {ref}")
    return issues, len(pages)


def browser_check(start, slug):
    """-> (notes, screenshot paths). start: http(s) URL or a local index.html path."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return ["Browser check hoy ni: Playwright nai (pip install playwright && playwright install chromium)"], []
    url = start if str(start).startswith("http") else Path(start).resolve().as_uri()
    out = db.DATA / "exports"
    out.mkdir(parents=True, exist_ok=True)
    notes, shots = [], []
    try:
        with sync_playwright() as pw:
            from ..browserkit import launch as _launch
            b = _launch(pw)
            for label, vp in (("desktop", {"width": 1366, "height": 800}), ("mobile", {"width": 390, "height": 844})):
                pg = b.new_page(viewport=vp)
                errs, fails = [], []
                pg.on("console", lambda m, errs=errs: errs.append(m.text[:160]) if m.type == "error" else None)
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:160]))
                pg.on("requestfailed", lambda r, fails=fails: fails.append(r.url[-120:]))
                pg.goto(url, wait_until="load", timeout=30000)
                pg.wait_for_timeout(800)
                f = out / f"sitecheck-{slug}-{label}-{int(time.time())}.png"
                pg.screenshot(path=str(f), full_page=True)
                shots.append(f)
                if label == "mobile" and pg.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"):
                    notes.append("mobile-e page pash-e scroll hoy (kichu jinish screen-er baire)")
                for e in dict.fromkeys(errs):
                    notes.append(f"{label}: console error: {e}")
                for r in dict.fromkeys(fails):
                    notes.append(f"{label}: load hoy ni: {r}")
                pg.close()
            b.close()
    except Exception as e:
        notes.append(f"Browser check fail: {str(e)[:200]} (Chromium nai hole: playwright install chromium)")
    return notes, shots


def check(target):
    t = (target or "").strip()
    slug = re.sub(r"[^a-z0-9]+", "-", Path(t).name.lower() or "site")[:30]
    lines, shots, issues = [], [], []
    if t.startswith("http"):
        notes, shots = browser_check(t, slug)
    else:
        root = Path(t).expanduser()
        if not root.is_dir():
            return f"Folder nai: {root}"
        issues, n = static_check(root)
        lines.append(f"📄 {n} ta page dekhlam")
        index = root / "index.html"
        notes, shots = browser_check(index, slug) if index.is_file() else (["index.html nai, tai browser check kori ni"], [])
    problems = issues + notes
    lines.append("✅ Kono shomossha pai ni" if not problems else f"⚠️ {len(problems)} ta jinish thik korte hobe:")
    lines += [f"• {p}" for p in problems[:30]]
    lines += [f"[[path:{s}]]" for s in shots]
    return "\n".join(lines)
