"""Client report export: Markdown-ish text -> HTML -> PDF (headless Chromium, runs locally) or DOCX (python-docx)."""
import html, re, time, threading
from pathlib import Path
from .. import db

OUT = db.DATA / "exports"


def _safe(title):
    return re.sub(r"[^A-Za-z0-9_-]+", "-", title).strip("-")[:40] or "report"


def _inline(t):
    t = html.escape(t)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)


def to_html(title, text, brand=""):
    body, in_ul = [], False
    for ln in text.splitlines():
        s = ln.rstrip()
        m = re.match(r"^\s*[-*•]\s+(.*)", s)
        if m:
            if not in_ul: body.append("<ul>"); in_ul = True
            body.append(f"<li>{_inline(m.group(1))}</li>"); continue
        if in_ul: body.append("</ul>"); in_ul = False
        h = re.match(r"^(#{1,3})\s+(.*)", s)
        if h: body.append(f"<h{len(h.group(1))+1}>{_inline(h.group(2))}</h{len(h.group(1))+1}>")
        elif s.strip(): body.append(f"<p>{_inline(s)}</p>")
    if in_ul: body.append("</ul>")
    return (f"<!doctype html><meta charset='utf-8'><style>body{{font-family:'Segoe UI',Arial,'Noto Sans Bengali',sans-serif;max-width:760px;margin:28px auto;color:#1c2333;line-height:1.55}}"
            f"h1{{border-bottom:3px solid #4f46e5;padding-bottom:6px}}h2,h3,h4{{color:#312e81}}.meta{{color:#667;font-size:12px}}</style>"
            f"<h1>{html.escape(title)}</h1><div class='meta'>{html.escape(brand)} · {time.strftime('%d %b %Y')}</div>{''.join(body)}")


def to_pdf(title, text, brand=""):
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / f"{_safe(title)}-{int(time.time())}.pdf"
    h = to_html(title, text, brand)
    err = []

    def work():  # own thread: Playwright sync API must not share a thread with the browser worker
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                from ..browserkit import launch as _launch
                b = _launch(pw, headless=True)
                pg = b.new_page()
                pg.set_content(h)
                pg.pdf(path=str(f), format="A4", margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"}, print_background=True)
                b.close()
        except Exception as e:
            err.append(e)
    t = threading.Thread(target=work); t.start(); t.join(120)
    if err: raise err[0]
    return f


def to_docx(title, text, brand=""):
    from docx import Document
    OUT.mkdir(parents=True, exist_ok=True)
    d = Document()
    d.add_heading(title, 0)
    d.add_paragraph(f"{brand} · {time.strftime('%d %b %Y')}")
    for ln in text.splitlines():
        s = ln.rstrip()
        m = re.match(r"^\s*[-*•]\s+(.*)", s)
        h = re.match(r"^(#{1,3})\s+(.*)", s)
        if h: d.add_heading(h.group(2), len(h.group(1)))
        elif m: _runs(d.add_paragraph(style="List Bullet"), m.group(1))
        elif s.strip(): _runs(d.add_paragraph(), s)
    f = OUT / f"{_safe(title)}-{int(time.time())}.docx"
    d.save(f)
    return f


def _runs(p, text):
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if part:
            p.add_run(part).bold = bool(i % 2)
