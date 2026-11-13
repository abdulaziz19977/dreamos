"""Professional website builder (DreamOS Site Kit).

  1. PLAN   — the AI writes a site spec (JSON): brand, palette, fonts, pages, sections and real, specific copy.
  2. RENDER — DreamOS turns the spec into HTML with its own hand-made design system (app/design), so the look is
              professional every time, not whatever CSS a model happens to write.
  3. LOOK   — Playwright takes desktop + mobile screenshots; a vision AI reviews them like a senior designer and the
              spec is revised once if it finds real problems.
Special features the kit has no section for (booking system, calculator, login …) are added afterwards by the code agent.

  site update <folder>: <change>   -> edits docs/site.json with the AI and re-renders (fast, keeps the design)
"""
import base64
import json
import re
from pathlib import Path
from . import design

PLAN_SYS = """You are a senior web designer + conversion copywriter at a top agency (DreamLance IT, Bangladesh).
Plan a professional, modern website and write ALL its copy. Reply with ONE JSON object only (no markdown), shape:
{"brand":"", "tagline":"", "description":"(meta, <=155 chars)", "lang":"bn|en", "palette":"<one of PALETTES>", "font":"<one of FONTS>",
 "contact":{"phone":"","whatsapp":"","email":"","address":"","hours":""}, "social":{"facebook":"","instagram":"","youtube":"","linkedin":""},
 "footer_text":"", "footer_title":"", "footer_items":["..."], "header_cta":{"label":"","href":""},
 "pages":[{"slug":"index","nav":"Home","title":"","meta":"","heading":"(non-home pages)","intro":"(non-home pages)","sections":[SECTION,...]}]}
SECTION types and fields:
 hero: variant "split"|"center", eyebrow, title, highlight (2-3 words from title shown in gradient), text, cta{label,href}, cta2{label,href}, badges[3 short trust points],
       visual "dashboard"|"phone"|"shop"|"abstract", tiles[{title,text,icon}] (for shop visual), float{icon,value,label}, icon
 logos: title, items[5-6 short names]          features|services: eyebrow,title,highlight,text, items[{icon,title,text}] (3,4 or 6)
 stats: items[4 {value e.g. "5,000+","98%","24/7", label}]   steps: title,text, items[3-4 {title,text}]
 split|about: eyebrow,title,highlight,text, bullets[3-5], visual, reverse(bool), cta{label,href}
 products|menu: title,text, currency, button, items[3-6 {name,text,price,tag,icon}]
 testimonials: title, items[3 {quote,name,role}]   pricing: title,text, items[3 {name,text,price,period,features[4-6],featured(bool),ribbon,cta{label,href}}]
 faq: title, items[4-6 {q,a}]    cta: title,text,cta{label,href}    contact: title,text
 Any section may have "background":"alt"|"tint"|"dark" and "nav":"menu label" (one-page sites: nav labels make the menu).
ICONS: check truck shield star bolt chart heart clock phone mail pin cart bag users chat globe code mobile rocket gift leaf cup home book camera tool card award spark search target megaphone school car scissors
PALETTES: indigo emerald rose ocean violet amber slate forest coffee teal    FONTS: jakarta sora poppins dmsans serif outfit
RULES:
- Copy must be SPECIFIC to this business: real benefits, real objections answered, concrete numbers only if plausible and modest. Never lorem ipsum,
  never "Welcome to our website", no empty buzzwords. Headlines short and strong (<= 9 words), paragraphs 1-2 sentences.
- Language: Bangla (lang "bn", proper Bangla script, natural Bangladeshi wording) if the brief is Bangla/Banglish or asks for Bangla; otherwise English.
- Home page flow (pick what fits): hero, logos or stats, features/services, split (why us), products/pricing, steps, testimonials, faq, cta, contact.
  Use 7-10 sections on home. Alternate backgrounds (alt/tint/dark once) so the page has rhythm. Every page ends with cta or contact.
- One-page site unless the brief asks for pages (then 3-6 pages: index + about/services/products/contact as fitting; links like "contact.html").
- Contact details: ONLY ones given in the brief/project info; otherwise leave "". Never invent phone numbers, emails or addresses.
- Testimonials are allowed but must sound real and modest (they are marked as samples for the owner to replace).
- Pick palette + font to match the brand mood (food: amber/coffee, health: emerald/teal, tech: indigo/violet/ocean, luxury/fashion: rose/slate + serif)."""

QA_SYS = """You are a strict senior web designer reviewing screenshots (desktop full page, then mobile) of a new website.
Judge like a client paying for a premium agency site: visual hierarchy, spacing, contrast, copy quality and length, repetition,
section order and rhythm, empty/odd areas, mobile layout, trust and conversion. Reply with ONE JSON object only:
{"score": 1-10, "issues": ["specific problem -> specific fix in terms of the site spec (copy, section order, palette, section type, background)"]}
Only list real problems (max 6). If it already looks premium, return score 9-10 and few or no issues."""

EDIT_SYS = """You edit a website spec (JSON) for the DreamOS Site Kit. Apply the requested change and keep everything else.
Same schema, same section types/fields as given. Reply with the COMPLETE updated JSON object only."""

EXTRA_RX = re.compile(r"\b(calculator|booking|appointment system|reservation system|login|log in|sign ?up|register|cart|checkout|payment gateway|"
                      r"dashboard|admin panel|database|api|quiz|game|map|chatbot|search filter|blog system|cms)\b", re.I)


def _json(raw):
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def _valid(spec):
    return isinstance(spec, dict) and isinstance(spec.get("pages"), list) and spec["pages"] and any(p.get("sections") for p in spec["pages"])


def plan(brief, ws, llm, ws_id=0):
    proj = f"Project: {ws.get('name', '')}" + (f" · client: {ws.get('client')}" if ws.get("client") else "") + (f"\nProject notes: {ws.get('notes')}" if ws.get("notes") else "") + \
           (f"\nBrand voice: {ws.get('brand_voice')}" if ws.get("brand_voice") else "")
    user = f"BRIEF:\n{brief}\n\n{proj}"
    raw = None
    try:                      # the copy + structure decide how premium the site feels: use the strong model (saver brain) when you have one
        from . import quality, db
        if db.get_setting("site_strong_plan", "1") == "1" and quality.strong_ready(ws_id):
            raw = quality.ask_strong(ws_id, PLAN_SYS, user, "strategy")
    except Exception:
        raw = None
    if not _valid(_json(raw)):
        raw = llm(ws_id, PLAN_SYS, user, "strategy")
    spec = _json(raw)
    if not _valid(spec):
        raw = llm(ws_id, PLAN_SYS, user + "\n\nYour last answer was not valid JSON of the required shape. Reply with the JSON object only.", "strategy")
        spec = _json(raw)
    return spec if _valid(spec) else None


def screenshots(target):
    """-> [(label, png bytes)] desktop + mobile of index.html, or [] when Playwright/Chromium is missing."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return []
    url = (Path(target) / "index.html").resolve().as_uri()
    out = []
    try:
        with sync_playwright() as pw:
            from .browserkit import launch as _launch
            b = _launch(pw)
            for label, vp in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
                pg = b.new_page(viewport=vp, device_scale_factor=1)
                pg.goto(url, wait_until="networkidle", timeout=30000)
                pg.add_style_tag(content=".reveal{opacity:1!important;transform:none!important}.float{animation:none!important}")
                pg.wait_for_timeout(400)
                h = min(pg.evaluate("document.documentElement.scrollHeight"), 7000 if label == "desktop" else 9000)
                out.append((label, pg.screenshot(full_page=True, clip={"x": 0, "y": 0, "width": vp["width"], "height": h}, type="jpeg", quality=70)))
                pg.close()
            b.close()
    except Exception:
        return out
    return out


def review(target, llm, ws_id=0):
    shots = screenshots(target)
    if not shots:
        return None, []
    imgs = [{"mime": "image/jpeg", "b64": base64.b64encode(png).decode()} for _, png in shots]
    try:
        raw = llm(ws_id, QA_SYS, "Review this website (desktop, then mobile).", "vision", images=imgs)
    except TypeError:
        return None, shots
    return _json(raw), shots


def save_shots(target, shots):
    paths = []
    d = Path(target) / "docs"
    d.mkdir(exist_ok=True)
    for label, png in shots:
        p = d / f"preview-{label}.jpg"
        p.write_bytes(png)
        paths.append(p)
    return paths


def build_website(ctx, target, brief, llm, ws):
    """Plan -> render -> look -> (revise once) -> report text."""
    log = getattr(ctx, "log", lambda m: None)
    ws_id = getattr(ctx, "ws_id", 0)
    log("🎨 1/3 Design plan + copy likhchhi")
    spec = plan(brief, ws, llm, ws_id)
    if not spec:
        return None
    pages = design.render_site(spec, target)
    log(f"🧱 2/3 {len(pages)} ta page banalam (DreamOS Site Kit)")
    log("👀 3/3 Screenshot niye designer-er chokhe check korchhi")
    qa, shots = review(target, llm, ws_id)
    note = ""
    if qa and isinstance(qa.get("issues"), list) and qa["issues"] and int(qa.get("score") or 10) < 9:
        fix = "\n".join(f"- {x}" for x in qa["issues"][:6])
        raw = llm(ws_id, EDIT_SYS, f"CHANGE REQUEST (design review found):\n{fix}\n\nCURRENT SPEC:\n{json.dumps(spec, ensure_ascii=False)}", "strategy")
        new = _json(raw)
        if _valid(new):
            spec = new
            pages = design.render_site(spec, target)
            qa2, shots2 = review(target, llm, ws_id)
            shots = shots2 or shots
            note = f"Design review: {qa.get('score')}/10 → thik kore {(qa2 or {}).get('score', '?')}/10\n" + fix
        else:
            note = f"Design review: {qa.get('score')}/10\n" + fix
    elif qa:
        note = f"Design review: {qa.get('score')}/10 ✓"
    previews = save_shots(target, shots) if shots else []
    lines = [f"🎨 {spec.get('brand', '')} — {len(pages)} ta page: " + ", ".join(pages),
             f"Palette: {spec.get('palette')} · Font: {spec.get('font')} · Bhasha: {'Bangla' if spec.get('lang') == 'bn' else 'English'}"]
    if note:
        lines.append(note)
    if any(s.get("type") == "testimonials" for p in spec.get("pages", []) for s in p.get("sections", [])):
        lines.append("⚠️ Review/testimonial gulo sample — live korar age client-er asol review diye bodlao.")
    c = spec.get("contact") or {}
    if not (c.get("phone") or c.get("whatsapp") or c.get("email")):
        lines.append("ℹ️ Phone/WhatsApp/email dao ni, tai contact khali rakhlam: `site update <folder>: phone 01XXXXXXXXX, whatsapp ...`")
    lines += [f"[[path:{p}]]" for p in previews]
    return "\n".join(lines)


def update(ctx, folder, change, llm):
    t = Path(folder.strip().strip('"')).expanduser()
    f = t / "docs" / "site.json"
    if not f.is_file():
        return f"'{t}' DreamOS Site Kit diye banano na (docs/site.json nai). Code bodlate: `code {t}: {change}`"
    if not ctx.need("files.write", str(t), f"'{t}' site update: {change[:80]}"):
        return "DENIED"
    spec = json.loads(f.read_text(encoding="utf-8"))
    raw = llm(getattr(ctx, "ws_id", 0), EDIT_SYS, f"CHANGE REQUEST:\n{change}\n\nCURRENT SPEC:\n{json.dumps(spec, ensure_ascii=False)}", "strategy")
    new = _json(raw)
    if not _valid(new):
        return "AI-er uttor bujhte parlam na, kichu bodlai ni. Abar try koro."
    pages = design.render_site(new, t)
    try:
        from . import followup
        followup.remember(getattr(ctx, "ws_id", 0), t, "website", change)
    except Exception:
        pass
    shots = screenshots(t)
    prev = save_shots(t, shots) if shots else []
    return f"✅ Site update holo ({len(pages)} page): {change[:100]}\nBrowser-e kholo: {(t / 'index.html').resolve().as_uri()}\n" + "\n".join(f"[[path:{p}]]" for p in prev)


def detect(text):
    m = re.match(r"^\s*(?:site update|site edit|website update)\s+(.+?)\s*(?::\s|\s-\s|—)\s*(.+)$", text, re.I | re.S)
    if m:
        return ("site_update", m.group(1).strip(), m.group(2).strip())
    return None
