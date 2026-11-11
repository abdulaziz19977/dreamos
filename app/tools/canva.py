"""Canva (after Control center > Apps > Canva > Connect).
 canva: <brief>             DreamOS picks the right size (Instagram post, story, FB cover, YouTube thumbnail, A4 flyer ...),
                            makes a new blank Canva design with a good title and gives you the edit link + a copy/text plan for it.
 canva list                 your recent Canva designs
 canva export <id> [png|jpg|pdf|mp4|pptx]   export a design and download it here
Canva Connect API: designs are created empty (or with one image); filling a template automatically (autofill) needs a Canva plan
that allows brand templates, so DreamOS gives you the text plan to paste."""
import json
import re
import time
import httpx
from .. import db, oauth

API = "https://api.canva.com/rest/v1"
SIZES = {
    "instagram post": (1080, 1080), "instagram portrait": (1080, 1350), "instagram story": (1080, 1920), "reel cover": (1080, 1920),
    "facebook post": (1200, 1200), "facebook cover": (1640, 624), "facebook ad": (1080, 1080), "youtube thumbnail": (1280, 720),
    "youtube banner": (2560, 1440), "linkedin post": (1200, 1200), "a4 flyer": (2480, 3508), "poster": (2480, 3508),
    "presentation": None, "doc": None, "whiteboard": None, "email": None,
}


def _ok(r):
    if r.status_code >= 400:
        raise RuntimeError(f"Canva HTTP {r.status_code}: {r.text[:250]}")
    return r.json() if r.content else {}


def _pick_size(brief):
    b = brief.lower()
    for k in sorted(SIZES, key=len, reverse=True):
        if all(w in b for w in k.split()):
            return k
    if "story" in b or "reel" in b:
        return "instagram story"
    if "thumbnail" in b:
        return "youtube thumbnail"
    if "flyer" in b or "leaflet" in b:
        return "a4 flyer"
    if "slide" in b or "deck" in b:
        return "presentation"
    return "instagram post"


def create(ctx, brief, llm):
    if not oauth.connected("canva", ctx.ws_id):
        return "Canva connect nai. Control center > Apps > Canva: client id/secret diye Connect koro."
    size = _pick_size(brief)
    plan = ""
    try:
        from .. import quality, skills
        plan, _qi = quality.smart(ctx.ws_id, "You are a senior social media designer for a Bangladesh business. For the brief, write a short design plan for Canva: "
                                  "Title (max 60 chars), Headline text, Sub text, CTA, layout (what goes where), colours, image idea. "
                                  "Bangla for BD audience unless the brief says otherwise. No invented prices/offers: write [CONFIRM: ...].\n" +
                                  skills.render("ad creative design", 1, 2000, ["ad-creative"]), brief, "ads", llm=llm)
    except Exception:
        pass
    title = (re.search(r"Title[^:\n]*:\s*(.+)", plan or "") or [None, brief])[1].strip().strip("*\"")[:120] or "DreamOS design"
    if not ctx.need("api.write", "canva create", f"Canva-te notun design banate: {title} ({size})"):
        return "DENIED"
    wh = SIZES[size]
    dtype = {"type": "custom", "width": wh[0], "height": wh[1]} if wh else {"type": "preset", "name": size}
    d = _ok(oauth.api("canva", ctx.ws_id, "POST", API + "/designs", json={"design_type": dtype, "title": title}))["design"]
    u = d.get("urls", {})
    return (f"🎨 Canva design ready ({size}{f', {wh[0]}×{wh[1]}' if wh else ''}): {title}\n✏️ Edit: {u.get('edit_url', '')}\n"
            f"(link 30 din kaj kore, shudhu tomar account-e khule)\nID: {d.get('id')}\n\n— Design plan —\n{plan}\n\n"
            f"Shesh hole: `canva export {d.get('id')} png`")


def listing(ctx):
    if not oauth.connected("canva", ctx.ws_id):
        return "Canva connect nai. Control center > Apps > Canva."
    d = _ok(oauth.api("canva", ctx.ws_id, "GET", API + "/designs", params={"ownership": "owned", "sort_by": "modified_descending"}))
    items = d.get("items", [])[:15]
    if not items:
        return "Canva-te kono design pai ni."
    return "🎨 Tomar Canva design:\n" + "\n".join(f"• {i.get('title') or '(naam nai)'} — ID {i['id']}" for i in items) + "\nExport: `canva export <ID> png`"


def export(ctx, design_id, fmt="png"):
    if not oauth.connected("canva", ctx.ws_id):
        return "Canva connect nai."
    fmt = fmt if fmt in ("png", "jpg", "pdf", "mp4", "pptx", "gif") else "png"
    if not re.match(r"^[\w\-]{5,60}$", design_id or ""):
        return "Design ID thik na (`canva list` e dekho)."
    f = {"type": fmt}
    if fmt == "jpg":
        f["quality"] = 90
    if fmt == "mp4":
        f["quality"] = "vertical_1080p"
    job = _ok(oauth.api("canva", ctx.ws_id, "POST", API + "/exports", json={"design_id": design_id, "format": f}))["job"]
    for _ in range(40):
        if job.get("status") != "in_progress":
            break
        time.sleep(3)
        job = _ok(oauth.api("canva", ctx.ws_id, "GET", f"{API}/exports/{job['id']}"))["job"]
    if job.get("status") != "success":
        return f"❌ Export hoy ni: {json.dumps(job.get('error') or job.get('status'))[:200]}"
    out = db.DATA / "exports"
    out.mkdir(parents=True, exist_ok=True)
    lines = [f"✅ Canva export ({fmt}):"]
    for i, url in enumerate(job.get("urls", [])[:20], 1):
        r = httpx.get(url, timeout=120)
        p = out / f"canva-{design_id}-{i}.{fmt}"
        p.write_bytes(r.content)
        lines.append(f"[[path:{p}]]")
    return "\n".join(lines)
