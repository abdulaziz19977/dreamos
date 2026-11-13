"""DreamOS Site Kit — turns a site spec (JSON from the AI planner) into a professional multi-page static website.

The AI decides the CONTENT (brand, pages, sections, copy, palette, font pair); the look comes from this hand-made design
system (base.css + section templates + CSS mockup visuals), so every site starts at a professional level instead of
whatever CSS a model happens to write. Output: index.html + pages, assets/css/style.css, assets/js/main.js.
"""
import html
import json
import re
import shutil
from pathlib import Path

HERE = Path(__file__).parent

PALETTES = {      # brand, brand-2 (gradient partner), accent, dark, tint background
    "indigo":   ("#4f46e5", "#06b6d4", "#f59e0b", "#0b1020", "#eef2ff"),
    "emerald":  ("#059669", "#14b8a6", "#f59e0b", "#06201a", "#ecfdf5"),
    "rose":     ("#e11d48", "#f97316", "#8b5cf6", "#1f0a12", "#fff1f2"),
    "ocean":    ("#0369a1", "#22d3ee", "#f59e0b", "#071827", "#f0f9ff"),
    "violet":   ("#7c3aed", "#ec4899", "#14b8a6", "#140b24", "#f5f3ff"),
    "amber":    ("#d97706", "#ef4444", "#0ea5e9", "#1c1206", "#fffbeb"),
    "slate":    ("#0f172a", "#3b82f6", "#f59e0b", "#0b1020", "#f1f5f9"),
    "forest":   ("#166534", "#65a30d", "#ca8a04", "#0b1a10", "#f0fdf4"),
    "coffee":   ("#7c4a2d", "#d97706", "#0f766e", "#1a110b", "#fdf6ee"),
    "teal":     ("#0f766e", "#0ea5e9", "#f43f5e", "#061a19", "#f0fdfa"),
}
FONTS = {         # heading, body, google fonts query
    "jakarta": ("Plus Jakarta Sans", "Inter", "family=Plus+Jakarta+Sans:wght@600;700;800&family=Inter:wght@400;500;600"),
    "sora":    ("Sora", "Inter", "family=Sora:wght@600;700;800&family=Inter:wght@400;500;600"),
    "poppins": ("Poppins", "Poppins", "family=Poppins:wght@400;500;600;700;800"),
    "dmsans":  ("DM Sans", "DM Sans", "family=DM+Sans:opsz,wght@9..40,400;9..40,500;9..40,700;9..40,800"),
    "serif":   ("Playfair Display", "Inter", "family=Playfair+Display:wght@600;700;800&family=Inter:wght@400;500;600"),
    "outfit":  ("Outfit", "Inter", "family=Outfit:wght@500;600;700;800&family=Inter:wght@400;500;600"),
}
BN_FONT = ("Hind Siliguri", "family=Hind+Siliguri:wght@400;500;600;700")

A = 'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"'
ICONS = {
    "check": '<path d="M20 6 9 17l-5-5"/>', "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "truck": '<path d="M3 7h11v9H3zM14 10h4l3 3v3h-7"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    "star": '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/>',
    "bolt": '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>', "chart": '<path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/>',
    "heart": '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 1 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "phone": '<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
    "pin": '<path d="M12 22s7-6.2 7-12a7 7 0 0 0-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="10" r="2.5"/>',
    "cart": '<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M2 3h3l2.7 12.4a2 2 0 0 0 2 1.6h8.6a2 2 0 0 0 2-1.6L22 7H6"/>',
    "bag": '<path d="M6 7h12l1 14H5z"/><path d="M9 7a3 3 0 0 1 6 0"/>',
    "users": '<circle cx="9" cy="8" r="4"/><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
    "chat": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "code": '<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>', "mobile": '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M11 18h2"/>',
    "rocket": '<path d="M4.5 16.5c-1.5 1.3-2 5-2 5s3.7-.5 5-2c.7-.8.7-2.1-.1-2.9a2.2 2.2 0 0 0-2.9-.1z"/><path d="m12 15-3-3a22 22 0 0 1 2-3.9A12.9 12.9 0 0 1 22 2c0 2.7-.8 7.5-6 11a22.4 22.4 0 0 1-4 2z"/>',
    "gift": '<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M12 8v13M19 12v9H5v-9M7.5 8a2.5 2.5 0 0 1 0-5C11 3 12 8 12 8s1-5 4.5-5a2.5 2.5 0 0 1 0 5"/>',
    "leaf": '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.5 19 2c1 2 2 4.2 2 8 0 5.5-4.8 10-10 10z"/><path d="M2 21c0-3 1.9-5.4 5.1-6"/>',
    "cup": '<path d="M17 8h1a4 4 0 0 1 0 8h-1M3 8h14v9a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4zM6 2v3M10 2v3M14 2v3"/>',
    "home": '<path d="M3 11 12 3l9 8v9a2 2 0 0 1-2 2h-4v-7H9v7H5a2 2 0 0 1-2-2z"/>',
    "book": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>',
    "camera": '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    "tool": '<path d="M14.7 6.3a4 4 0 0 0 5 5L22 14l-8 8-2.3-2.3a4 4 0 0 0-5-5L4 12l8-8z"/>',
    "card": '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20M6 15h4"/>',
    "award": '<circle cx="12" cy="8" r="6"/><path d="M8.2 13.3 7 22l5-3 5 3-1.2-8.7"/>',
    "spark": '<path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>', "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    "megaphone": '<path d="m3 11 15-6v14L3 13zM11.6 16.8a3 3 0 1 1-5.8-1.6"/>',
    "school": '<path d="m22 10-10-5-10 5 10 5z"/><path d="M6 12v5c3 2 9 2 12 0v-5"/>',
    "car": '<path d="M5 17h14M5 17a2 2 0 1 1-4 0v-5l2-5h14l4 5v5a2 2 0 1 1-4 0"/><circle cx="7" cy="17" r="2"/><circle cx="17" cy="17" r="2"/>',
    "scissors": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12"/>',
}
BRAND_ICONS = {
    "whatsapp": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8s-.4-.1-.6.1-.7.8-.8 1-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.2-.4.2-.4.7-1.3a.5.5 0 0 0 0-.5l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.8 11.9 11.9 0 0 0 4.6 4c1.7.7 2.4.8 3.2.7a2.8 2.8 0 0 0 1.8-1.3 2.3 2.3 0 0 0 .2-1.3c-.1-.1-.3-.2-.5-.3z"/></svg>',
    "facebook": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M14 8h3V4h-3a4 4 0 0 0-4 4v2H8v4h2v8h4v-8h3l1-4h-4V8a1 1 0 0 1 1-1z"/></svg>',
    "instagram": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r=".6" fill="currentColor"/></svg>',
    "youtube": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M23 7.2a3 3 0 0 0-2.1-2.1C19 4.6 12 4.6 12 4.6s-7 0-8.9.5A3 3 0 0 0 1 7.2 31 31 0 0 0 .5 12 31 31 0 0 0 1 16.8a3 3 0 0 0 2.1 2.1c1.9.5 8.9.5 8.9.5s7 0 8.9-.5a3 3 0 0 0 2.1-2.1 31 31 0 0 0 .5-4.8 31 31 0 0 0-.5-4.8zM9.8 15V9l5.8 3z"/></svg>',
    "linkedin": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M4.98 3.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5zM3 9h4v12H3zM9 9h3.8v1.7h.1c.5-1 1.8-2 3.7-2 4 0 4.7 2.6 4.7 6V21h-4v-5.5c0-1.3 0-3-1.9-3s-2.1 1.4-2.1 2.9V21H9z"/></svg>',
}


def icon(name):
    name = (name or "spark").lower().strip()
    return f"<svg {A}>{ICONS.get(name, ICONS['spark'])}</svg>"


TEXT_KEYS = ("text", "label", "title", "name", "value", "q", "quote", "desc", "description")


def plain(x):
    """Text for a value the AI may give as a string, a number, a {icon, text} object or a list — never a Python repr on the page."""
    if x is None:
        return ""
    if isinstance(x, dict):
        for k in TEXT_KEYS:
            if x.get(k) not in (None, ""):
                return plain(x[k])
        return " ".join(plain(v) for v in x.values() if isinstance(v, (str, int, float)) and not str(v).startswith(("http", "#", "/")))[:200]
    if isinstance(x, (list, tuple)):
        return ", ".join(plain(v) for v in x if plain(v))
    return str(x)


def e(s):
    return html.escape(plain(s), quote=True)


def _ic(x, default="check"):
    return icon(x.get("icon") if isinstance(x, dict) and x.get("icon") else default)


def _list(x):
    if isinstance(x, str):
        return [p.strip() for p in re.split(r"\s*[\n•;|]\s*", x) if p.strip()]
    return list(x) if isinstance(x, (list, tuple)) else []


def _rich(title, hl):
    """Title with one highlighted (gradient) phrase."""
    t = e(title)
    if hl and e(hl) in t:
        return t.replace(e(hl), f'<span class="hl">{e(hl)}</span>', 1)
    return t


def _btn(c, cls="btn-primary", arrow=True):
    if not c or not c.get("label"):
        return ""
    href = e(c.get("href") or "#contact")
    return f'<a class="btn {cls}" href="{href}">{e(c["label"])}{icon("arrow") if arrow else ""}</a>'


def _wa_link(spec):
    n = re.sub(r"\D", "", (spec.get("contact") or {}).get("whatsapp") or "")
    if n.startswith("01") and len(n) == 11:
        n = "88" + n
    return n


# ---------- visuals (CSS mockups) ----------
def visual(kind, spec, sec=None):
    kind = (kind or "abstract").lower()
    img = (sec or {}).get("image")
    if img:
        return f'<div class="photo reveal"><img src="{e(img)}" alt="{e((sec or {}).get("image_alt") or spec.get("brand"))}" loading="lazy"></div>'
    stat = (sec or {}).get("float") or {}
    bn = spec.get("lang") == "bn"
    f1 = f'<div class="float f1"><span class="ic">{icon(stat.get("icon", "chart"))}</span><span>{e(stat.get("value", "+৩৮%" if bn else "+38%"))}<small>{e(stat.get("label", "বেশি বিক্রি" if bn else "more sales"))}</small></span></div>'
    f2 = f'<div class="float f2"><span class="ic">{icon("star")}</span><span>{"৪.৯/৫" if bn else "4.9/5"}<small>{e((sec or {}).get("rating_label") or ("গ্রাহক রেটিং" if bn else "customer rating"))}</small></span></div>'
    if kind in ("dashboard", "saas", "software", "app"):
        bars = "".join(f'<span style="height:{h}%"></span>' for h in (38, 54, 46, 70, 62, 84, 76, 92))
        cards = "".join(f'<div class="mock-card"><small></small><strong>{v}</strong></div>' for v in ("1,284", "৳ 84K" if spec.get("lang") == "bn" else "$8.4K", "96%"))
        return (f'<div class="hero-visual reveal" style="position:relative"><div class="mock"><div class="mock-bar"><i></i><i></i><i></i></div>'
                f'<div class="mock-body"><div class="mock-side"><b></b><b></b><b></b><b></b><b></b></div><div class="mock-main"><div class="mock-cards">{cards}</div>'
                f'<div class="mock-chart">{bars}</div></div></div></div>{f1}{f2}</div>')
    if kind in ("phone", "mobile"):
        return (f'<div class="hero-visual reveal" style="position:relative"><div class="phone"><div class="phone-screen"><div class="phone-hero">{icon((sec or {}).get("icon", "mobile"))}</div>'
                + "".join(f'<div class="phone-row"><i></i><span style="flex:1"><b></b><b></b></span><em>{v}</em></div>' for v in ("✓", "৳ 950" if spec.get("lang") == "bn" else "$12", "4.9★"))
                + f'</div></div>{f2}</div>')
    if kind in ("shop", "products", "food", "gallery", "fashion", "tiles"):
        items = (sec or {}).get("tiles") or [{"title": x, "icon": i} for x, i in (("New arrivals", "bag"), ("Best sellers", "star"), ("Gift picks", "gift"), ("Fast delivery", "truck"))]
        tiles = "".join(f'<div class="tile">{icon(t.get("icon", "bag"))}<b>{e(t.get("title"))}</b><small>{e(t.get("text", ""))}</small></div>' for t in items[:4])
        return f'<div class="hero-visual reveal" style="position:relative"><div class="tiles">{tiles}</div>{f2}</div>'
    return (f'<div class="hero-visual reveal" style="position:relative;max-width:460px;margin-inline:auto">'
            f'<div class="blob">{icon((sec or {}).get("icon", "rocket"))}</div>{f1}{f2}</div>')


# ---------- sections ----------
def s_hero(s, spec):
    center = s.get("variant") == "center"
    badges = "".join(f'<span>{_ic(b)}{e(b)}</span>' for b in _list(s.get("badges"))[:4])
    text = (f'<div class="reveal">' + (f'<span class="eyebrow"><span class="dot"></span>{e(s.get("eyebrow"))}</span>' if s.get("eyebrow") else "") +
            f'<h1>{_rich(s.get("title"), s.get("highlight"))}</h1><p class="lead">{e(s.get("text"))}</p>'
            f'<div class="hero-actions">{_btn(s.get("cta"))}{_btn(s.get("cta2"), "btn-ghost", False)}</div>'
            + (f'<div class="trust">{badges}</div>' if badges else "") + '</div>')
    vis = "" if center else visual(s.get("visual"), spec, s)
    return f'<section class="hero{" center" if center else ""}"><div class="container hero-grid">{text}{vis}</div></section>'


def _head(s, left=False):
    if not (s.get("title") or s.get("text")):
        return ""
    eb = f'<span class="eyebrow">{e(s.get("eyebrow"))}</span>' if s.get("eyebrow") else ""
    return (f'<div class="sec-head{" left" if left else ""} reveal">{eb}<h2>{_rich(s.get("title"), s.get("highlight"))}</h2>'
            + (f'<p class="lead">{e(s.get("text"))}</p>' if s.get("text") else "") + '</div>')


def _cls(s, default=""):
    bg = s.get("background") or default
    return f'section {bg}'.strip()


def s_logos(s, spec):
    items = "".join(f"<span>{e(x)}</span>" for x in (s.get("items") or [])[:8])
    return (f'<section class="section" style="padding-block:44px"><div class="container">'
            + (f'<p class="logos-title">{e(s.get("title"))}</p>' if s.get("title") else "") + f'<div class="logos">{items}</div></div></section>')


def s_features(s, spec):
    items = s.get("items") or []
    cols = "g4" if len(items) in (4, 8) else ("g2" if len(items) in (2,) else "g3")
    cards = "".join(f'<div class="card reveal"><div class="icon-box">{icon(i.get("icon"))}</div><h3>{e(i.get("title"))}</h3><p>{e(i.get("text"))}</p></div>' for i in items[:9])
    return f'<section class="{_cls(s)}" id="{e(s.get("id") or "features")}"><div class="container">{_head(s)}<div class="grid {cols}">{cards}</div></div></section>'


def s_stats(s, spec):
    items = "".join(f'<div class="reveal"><b data-count="{e(i.get("value"))}">{e(i.get("value"))}</b><span>{e(i.get("label"))}</span></div>' for i in (s.get("items") or [])[:4])
    return f'<section class="{_cls(s, "alt")}" style="padding-block:clamp(48px,6vw,80px)"><div class="container">{_head(s)}<div class="stats">{items}</div></div></section>'


def s_steps(s, spec):
    items = s.get("items") or []
    cols = "g4" if len(items) >= 4 else "g3"
    steps = "".join(f'<div class="step card reveal"><h3>{e(i.get("title"))}</h3><p>{e(i.get("text"))}</p></div>' for i in items[:4])
    return f'<section class="{_cls(s)}" id="{e(s.get("id") or "how")}"><div class="container">{_head(s)}<div class="grid {cols} steps">{steps}</div></div></section>'


def s_split(s, spec):
    bullets = "".join(f'<li>{_ic(b)}<span>{e(b)}</span></li>' for b in _list(s.get("bullets"))[:6])
    text = (f'<div class="reveal">' + (f'<span class="eyebrow">{e(s.get("eyebrow"))}</span>' if s.get("eyebrow") else "") +
            f'<h2>{_rich(s.get("title"), s.get("highlight"))}</h2><p class="lead">{e(s.get("text"))}</p>'
            + (f'<ul class="checks">{bullets}</ul>' if bullets else "") + (f'<div style="margin-top:28px">{_btn(s.get("cta"))}</div>' if s.get("cta") else "") + '</div>')
    return (f'<section class="{_cls(s)}" id="{e(s.get("id") or "about")}"><div class="container split{" reverse" if s.get("reverse") else ""}">'
            f'{text}{visual(s.get("visual"), spec, s)}</div></section>')


def s_products(s, spec):
    cur = s.get("currency") or ("৳" if spec.get("lang") == "bn" else "$")
    wa = _wa_link(spec)
    cards = ""
    for i in (s.get("items") or [])[:9]:
        ph = f'<img src="{e(i["image"])}" alt="{e(i.get("name"))}" loading="lazy">' if i.get("image") else icon(i.get("icon") or "bag")
        order = (f'<a class="btn btn-sm btn-primary" href="https://wa.me/{wa}?text={e(spec.get("brand", "") + ": " + str(i.get("name", "")))}">{e(s.get("button") or ("অর্ডার" if spec.get("lang") == "bn" else "Order"))}</a>'
                 if wa else f'<a class="btn btn-sm btn-ghost" href="#contact">{e(s.get("button") or "Details")}</a>')
        price = i.get("price")
        price_html = f'<span class="price">{e(price if str(price).startswith(("৳", "$", "€", "£")) or not str(price).strip() else cur + " " + str(price))}</span>' if price else "<span></span>"
        cards += (f'<div class="card product reveal"><div class="ph">{ph}</div>' + (f'<span class="tag">{e(i.get("tag"))}</span>' if i.get("tag") else "") +
                  f'<h3>{e(i.get("name"))}</h3><p>{e(i.get("text"))}</p><div class="row">{price_html}{order}</div></div>')
    return f'<section class="{_cls(s)}" id="{e(s.get("id") or "products")}"><div class="container">{_head(s)}<div class="grid g3">{cards}</div></div></section>'


def s_testimonials(s, spec):
    cards = ""
    for i in (s.get("items") or [])[:6]:
        nm = str(i.get("name") or "Customer")
        cards += (f'<figure class="card quote reveal" style="margin:0"><div class="stars" aria-label="5 stars">★★★★★</div><blockquote>“{e(i.get("quote"))}”</blockquote>'
                  f'<figcaption class="person"><span class="avatar">{e(nm[:1].upper())}</span><span><b>{e(nm)}</b><small>{e(i.get("role"))}</small></span></figcaption></figure>')
    note = "<!-- SAMPLE reviews written by DreamOS: replace with real customer reviews before going live -->"
    return f'<section class="{_cls(s, "alt")}" id="{e(s.get("id") or "reviews")}">{note}<div class="container">{_head(s)}<div class="grid g3">{cards}</div></div></section>'


def s_pricing(s, spec):
    cards = ""
    for p in (s.get("items") or [])[:4]:
        feats = "".join(f'<li>{_ic(f)}<span>{e(f)}</span></li>' for f in _list(p.get("features"))[:8])
        cards += (f'<div class="card plan reveal{" featured" if p.get("featured") else ""}">' + (f'<span class="ribbon">{e(p.get("ribbon") or "Most popular")}</span>' if p.get("featured") else "") +
                  f'<h3>{e(p.get("name"))}</h3><p>{e(p.get("text"))}</p><div class="amount">{e(p.get("price"))}<small> {e(p.get("period"))}</small></div>'
                  f'<ul class="checks">{feats}</ul>{_btn(p.get("cta") or {"label": "Get started", "href": "#contact"}, "btn-primary" if p.get("featured") else "btn-ghost", False)}</div>')
    n = len(s.get("items") or [])
    return f'<section class="{_cls(s)}" id="{e(s.get("id") or "pricing")}"><div class="container">{_head(s)}<div class="grid {"g3" if n == 3 else "g2" if n == 2 else "g4"}" style="align-items:stretch">{cards}</div></div></section>'


def s_faq(s, spec):
    items = "".join(f'<details class="reveal"><summary>{e(i.get("q"))}</summary><p>{e(i.get("a"))}</p></details>' for i in (s.get("items") or [])[:10])
    return f'<section class="{_cls(s, "alt")}" id="{e(s.get("id") or "faq")}"><div class="container">{_head(s)}<div class="faq">{items}</div></div></section>'


def s_cta(s, spec):
    wa = _wa_link(spec)
    wa_svg = BRAND_ICONS["whatsapp"].replace("<svg ", '<svg style="width:18px;height:18px" ')
    second = f'<a class="btn btn-light" href="https://wa.me/{wa}">{wa_svg}WhatsApp</a>' if wa else ""
    return (f'<section class="section" style="padding-block:clamp(48px,7vw,90px)"><div class="container"><div class="cta-band reveal"><div><h2>{e(s.get("title"))}</h2>'
            f'<p>{e(s.get("text"))}</p></div><div class="actions">{_btn(s.get("cta"), "btn-light")}{second}</div></div></div></section>')


def s_contact(s, spec):
    c = spec.get("contact") or {}
    bn = spec.get("lang") == "bn"
    rows = [("phone", "ফোন" if bn else "Phone", c.get("phone"), f'tel:{re.sub(r"[^0-9+]", "", c.get("phone") or "")}'),
            ("mail", "ইমেইল" if bn else "Email", c.get("email"), f'mailto:{c.get("email")}'),
            ("pin", "ঠিকানা" if bn else "Address", c.get("address"), ""), ("clock", "সময়" if bn else "Hours", c.get("hours"), "")]
    info = "".join(f'<div class="info"><span class="icon-box">{icon(ic)}</span><span><b>{lab}</b>' + (f'<a href="{e(href)}"><span>{e(v)}</span></a>' if href else f'<span>{e(v)}</span>') + '</span></div>'
                   for ic, lab, v, href in rows if v)
    wa = _wa_link(spec)
    L = (("নাম", "ফোন", "ইমেইল", "আপনার বার্তা", "পাঠান") if bn else ("Name", "Phone", "Email", "Your message", "Send message"))
    form_attr = f' data-whatsapp="{wa}"' if wa else f' action="mailto:{e(c.get("email") or "")}" method="post" enctype="text/plain"'
    form = (f'<form class="card reveal"{form_attr}><div class="form-row"><div class="field"><label for="f-name">{L[0]}</label><input id="f-name" name="{L[0]}" required autocomplete="name"></div>'
            f'<div class="field"><label for="f-phone">{L[1]}</label><input id="f-phone" name="{L[1]}" type="tel" autocomplete="tel"></div></div>'
            f'<div class="field"><label for="f-email">{L[2]}</label><input id="f-email" name="{L[2]}" type="email" autocomplete="email"></div>'
            f'<div class="field"><label for="f-msg">{L[3]}</label><textarea id="f-msg" name="{L[3]}" rows="5" required></textarea></div>'
            f'<button class="btn btn-primary" type="submit">{L[4]}{icon("arrow")}</button></form>')
    return (f'<section class="{_cls(s)}" id="contact"><div class="container contact-grid"><div class="reveal">{_head(s, left=True)}<div class="info-list">{info}</div></div>{form}</div></section>')


SECTIONS = {"hero": s_hero, "logos": s_logos, "features": s_features, "services": s_features, "stats": s_stats, "steps": s_steps,
            "split": s_split, "about": s_split, "products": s_products, "menu": s_products, "testimonials": s_testimonials,
            "pricing": s_pricing, "faq": s_faq, "cta": s_cta, "contact": s_contact}


def page_hero(p, spec):
    bn = spec.get("lang") == "bn"
    return (f'<section class="page-hero"><div class="container"><p class="crumbs"><a href="index.html">{"হোম" if bn else "Home"}</a> / {e(p.get("nav") or p.get("title"))}</p>'
            f'<h1>{_rich(p.get("heading") or p.get("title"), p.get("highlight"))}</h1>' + (f'<p class="lead">{e(p.get("intro"))}</p>' if p.get("intro") else "") + '</div></section>')


def _fname(p):
    s = re.sub(r"[^a-z0-9-]", "", str(p.get("slug") or "index").lower()) or "index"
    return "index.html" if s in ("index", "home") else f"{s}.html"


def layout(spec, page, body):
    pal = PALETTES.get(spec.get("palette"), PALETTES["indigo"])
    fh, fb, fq = FONTS.get(spec.get("font"), FONTS["jakarta"])
    bn = spec.get("lang") == "bn"
    fonts = fq + (f"&{BN_FONT[1]}" if bn else "")
    head_font = f'"{fh}","{BN_FONT[0]}",system-ui,sans-serif' if bn else f'"{fh}",system-ui,sans-serif'
    body_font = f'"{fb}","{BN_FONT[0]}",system-ui,sans-serif' if bn else f'"{fb}",system-ui,sans-serif'
    pages = spec.get("pages") or []
    me = _fname(page)
    cur = ' aria-current="page"'
    nav = "".join(f'<li><a href="{_fname(p)}"{cur if _fname(p) == me else ""}>{e(p.get("nav") or p.get("title"))}</a></li>' for p in pages if p.get("nav") is not False)
    if len(pages) == 1:     # one-page site: menu jumps to sections
        nav = "".join(f'<li><a href="#{e(a.get("id"))}">{e(a.get("label"))}</a></li>' for a in (spec.get("anchors") or []))
    brand = spec.get("brand") or "Brand"
    cta = spec.get("header_cta") or {"label": "যোগাযোগ" if bn else "Contact us", "href": "#contact" if len(pages) == 1 else "contact.html#contact"}
    if not any(_fname(p) == "contact.html" for p in pages) and len(pages) > 1:
        cta = {**cta, "href": "index.html#contact"}
    c, soc = spec.get("contact") or {}, spec.get("social") or {}
    socials = "".join(f'<a href="{e(u)}" aria-label="{k}" rel="noopener" target="_blank">{BRAND_ICONS[k]}</a>' for k, u in soc.items() if u and k in BRAND_ICONS)
    foot_links = "".join(f'<li><a href="{_fname(p)}">{e(p.get("nav") or p.get("title"))}</a></li>' for p in pages[:6])
    contact_list = "".join(f"<li>{e(v)}</li>" for v in (c.get("phone"), c.get("email"), c.get("address")) if v)
    services = "".join(f"<li>{e(x)}</li>" for x in (spec.get("footer_items") or [])[:5])
    wa = _wa_link(spec)
    wa_btn = f'<a class="wa-float" href="https://wa.me/{wa}" aria-label="WhatsApp" target="_blank" rel="noopener">{BRAND_ICONS["whatsapp"]}</a>' if wa else ""
    title = page.get("seo_title") or (f'{page.get("title")} | {brand}' if me != "index.html" else f'{brand} — {spec.get("tagline", "")}'.strip(" —"))
    initial = e(spec.get("logo_text") or brand[:1].upper())
    return f'''<!doctype html>
<html lang="{"bn" if bn else "en"}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(page.get("meta") or spec.get("description") or spec.get("tagline"))}">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(page.get("meta") or spec.get("tagline"))}"><meta property="og:type" content="website">
<meta name="theme-color" content="{pal[0]}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='16' fill='{pal[0].replace("#", "%23")}'/%3E%3Ctext x='32' y='43' font-size='32' text-anchor='middle' fill='white' font-family='Arial' font-weight='700'%3E{initial}%3C/text%3E%3C/svg%3E">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?{fonts}&display=swap" rel="stylesheet">
<link rel="stylesheet" href="assets/css/style.css">
<style>:root{{--brand:{pal[0]};--brand-2:{pal[1]};--accent:{pal[2]};--dark:{pal[3]};--dark-2:color-mix(in srgb,{pal[3]} 80%,{pal[0]});--bg-3:{pal[4]};--font-head:{head_font};--font-body:{body_font}}}</style>
</head>
<body>
<a class="skip" href="#main">{"মূল অংশে যান" if bn else "Skip to content"}</a>
<header class="site-header"><nav class="container nav" aria-label="Main">
<a class="logo" href="index.html"><span class="logo-mark">{initial}</span>{e(brand)}</a>
<button class="menu-btn" aria-label="Menu" aria-expanded="false">{icon("menu")}</button>
<ul class="nav-links">{nav}</ul>
{_btn(cta, "btn-primary btn-sm", False)}
</nav></header>
<main id="main">
{body}
</main>
<footer class="site-footer"><div class="container">
<div class="foot-grid">
<div><a class="logo" href="index.html"><span class="logo-mark">{initial}</span>{e(brand)}</a><p style="margin-top:14px;max-width:320px">{e(spec.get("footer_text") or spec.get("tagline"))}</p><div class="socials">{socials}</div></div>
<div><h4>{"পেজ" if bn else "Pages"}</h4><ul>{foot_links}</ul></div>
<div><h4>{e(spec.get("footer_title") or ("সেবা" if bn else "Services"))}</h4><ul>{services}</ul></div>
<div><h4>{"যোগাযোগ" if bn else "Contact"}</h4><ul>{contact_list}</ul></div>
</div>
<div class="foot-bottom"><span>© <span data-year></span> {e(brand)}. {"সর্বস্বত্ব সংরক্ষিত।" if bn else "All rights reserved."}</span><span>{e(spec.get("credit") or "")}</span></div>
</div></footer>
{wa_btn}
<script src="assets/js/main.js" defer></script>
</body>
</html>
'''


def render_site(spec, target):
    """spec dict -> files in target. Returns list of written pages."""
    target = Path(target)
    (target / "assets" / "css").mkdir(parents=True, exist_ok=True)
    (target / "assets" / "js").mkdir(parents=True, exist_ok=True)
    (target / "assets" / "images").mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "base.css", target / "assets" / "css" / "style.css")
    shutil.copy(HERE / "main.js", target / "assets" / "js" / "main.js")
    pages = spec.get("pages") or [{"slug": "index", "sections": []}]
    if len(pages) == 1:
        ids = {"features": "features", "services": "features", "products": "products", "menu": "products", "pricing": "pricing",
               "faq": "faq", "testimonials": "reviews", "split": "about", "about": "about", "steps": "how", "contact": "contact"}
        bn = spec.get("lang") == "bn"
        auto = {"features": "সেবা" if bn else "Services", "services": "সেবা" if bn else "Services", "products": "পণ্য" if bn else "Products",
                "menu": "মেনু" if bn else "Menu", "split": "আমাদের কথা" if bn else "About", "about": "আমাদের কথা" if bn else "About",
                "pricing": "প্যাকেজ" if bn else "Pricing", "testimonials": "রিভিউ" if bn else "Reviews", "faq": "প্রশ্ন" if bn else "FAQ",
                "contact": "যোগাযোগ" if bn else "Contact"}
        secs = pages[0].get("sections", [])
        anchors = [{"id": s.get("id") or ids.get(s.get("type")), "label": s.get("nav")} for s in secs if s.get("nav") and (s.get("id") or ids.get(s.get("type")))]
        if not anchors:          # the planner gave no menu labels: make a sensible menu from the sections
            seen = set()
            for s in secs:
                t = s.get("type")
                if t in auto and ids[t] not in seen and t != "contact":
                    seen.add(ids[t]); anchors.append({"id": s.get("id") or ids[t], "label": auto[t]})
            anchors = anchors[:5]
        spec["anchors"] = anchors
    written = []
    for p in pages:                               # AI sometimes gives "items": ["text", ...] where a card {title, text} is expected
        for sec in p.get("sections") or []:
            if isinstance(sec.get("items"), list) and sec.get("type") != "logos":
                sec["items"] = [({"title": x, "text": ""} if not isinstance(x, dict) else x) for x in sec["items"]]
    for i, p in enumerate(pages):
        secs = p.get("sections") or []
        body = "" if (i == 0 or any(s.get("type") == "hero" for s in secs)) else page_hero(p, spec)
        for s in secs:
            fn = SECTIONS.get(str(s.get("type", "")).lower())
            if fn:
                try:
                    body += fn(s, spec) + "\n"
                except Exception as ex:              # one bad section must not break the page
                    body += f"<!-- section {e(s.get('type'))} skipped: {e(ex)} -->\n"
        f = _fname(p)
        (target / f).write_text(layout(spec, p, body), encoding="utf-8")
        written.append(f)
    (target / "docs").mkdir(exist_ok=True)
    (target / "docs" / "site.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    write_server_files(target)
    return written


HTACCESS = """# DreamLance build standard: compression zstd -> Brotli -> Gzip -> normal, chosen by what the browser accepts (Accept-Encoding)
<IfModule mod_headers.c>
  Header append Vary Accept-Encoding
  <FilesMatch "\\.(css|js|svg|woff2|png|jpg|jpeg|webp|avif)$">
    Header set Cache-Control "public, max-age=31536000, immutable"
  </FilesMatch>
  <FilesMatch "\\.html$">
    Header set Cache-Control "public, max-age=300, must-revalidate"
  </FilesMatch>
  Header set X-Content-Type-Options "nosniff"
  Header set Referrer-Policy "strict-origin-when-cross-origin"
</IfModule>
# serve the pre-compressed files next to the originals (best first)
<IfModule mod_rewrite.c>
  RewriteEngine On
  RewriteCond %{HTTP:Accept-Encoding} zstd
  RewriteCond %{REQUEST_FILENAME}.zst -f
  RewriteRule ^(.+)\\.(css|js|svg|html)$ $1.$2.zst [L]
  RewriteCond %{HTTP:Accept-Encoding} br
  RewriteCond %{REQUEST_FILENAME}.br -f
  RewriteRule ^(.+)\\.(css|js|svg|html)$ $1.$2.br [L]
  RewriteCond %{HTTP:Accept-Encoding} gzip
  RewriteCond %{REQUEST_FILENAME}.gz -f
  RewriteRule ^(.+)\\.(css|js|svg|html)$ $1.$2.gz [L]
</IfModule>
<FilesMatch "\\.(css|js|svg|html)\\.zst$">
  <IfModule mod_headers.c>Header set Content-Encoding zstd</IfModule>
</FilesMatch>
<FilesMatch "\\.(css|js|svg|html)\\.br$">
  <IfModule mod_headers.c>Header set Content-Encoding br</IfModule>
</FilesMatch>
<FilesMatch "\\.(css|js|svg|html)\\.gz$">
  <IfModule mod_headers.c>Header set Content-Encoding gzip</IfModule>
</FilesMatch>
AddType text/css .css.zst .css.br .css.gz
AddType application/javascript .js.zst .js.br .js.gz
AddType image/svg+xml .svg.zst .svg.br .svg.gz
AddType text/html .html.zst .html.br .html.gz
# no pre-compressed file? compress on the fly
<IfModule mod_brotli.c>
  AddOutputFilterByType BROTLI_COMPRESS text/html text/css application/javascript image/svg+xml
</IfModule>
<IfModule mod_deflate.c>
  AddOutputFilterByType DEFLATE text/html text/css application/javascript image/svg+xml
</IfModule>
"""
HEADERS = """# Cloudflare Pages / Netlify: they pick zstd / Brotli / Gzip by Accept-Encoding themselves
/assets/*
  Cache-Control: public, max-age=31536000, immutable
/*.html
  Cache-Control: public, max-age=300, must-revalidate
/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
"""


def write_server_files(target, precompress=None):
    """.htaccess + _headers (the server negotiates zstd / Brotli / Gzip by Accept-Encoding).
    precompress=True also writes .zst/.br/.gz copies of html/css/js (setting site_precompress=1). Off by default: a copy left
    behind after a later edit would be served stale, so it is only for a final export right before deploy. Old copies are always removed."""
    import gzip
    target = Path(target)
    (target / ".htaccess").write_text(HTACCESS, encoding="utf-8")
    (target / "_headers").write_text(HEADERS, encoding="utf-8")
    for ext in ("*.gz", "*.br", "*.zst"):
        for old in list(target.glob(ext)) + list((target / "assets").rglob(ext)):
            old.unlink()
    if precompress is None:
        try:
            from .. import db
            precompress = db.get_setting("site_precompress", "0") == "1"
        except Exception:
            precompress = False
    if not precompress:
        return
    try:
        import brotli
    except Exception:
        brotli = None
    try:
        import zstandard
    except Exception:
        zstandard = None
    for f in list(target.glob("*.html")) + list((target / "assets").rglob("*.css")) + list((target / "assets").rglob("*.js")):
        raw = f.read_bytes()
        if len(raw) < 1024:
            continue
        (f.parent / (f.name + ".gz")).write_bytes(gzip.compress(raw, 9, mtime=0))
        if brotli:
            (f.parent / (f.name + ".br")).write_bytes(brotli.compress(raw, quality=11))
        if zstandard:
            (f.parent / (f.name + ".zst")).write_bytes(zstandard.ZstdCompressor(level=19).compress(raw))
