"""Client proposal generator + meeting scheduler for DreamLance IT (Noman).

proposal <client>: <brief>   -> a full, send-ready proposal: summary, scope, deliverables, milestone timeline, pricing table, terms,
                               next steps — in DreamLance IT's voice, under Noman's name — saved as a .md (and .docx if python-docx is
                               there). Pulls any saved client context automatically. The AI drafts it; Noman reviews and sends.
schedule <person>: <when>    -> proposes 3 concrete business-hour meeting slots and drafts a short scheduling message offering them.
                               Nothing is sent and no invite goes out — Noman picks and sends.
Read-only: it never emails, books, or signs anything."""
import re
import time
from pathlib import Path

from . import db

BRAND = "DreamLance IT"
OWNER = "Noman"
EMAIL = "dreamlanceit@gmail.com"


def _out_dir(ws_id):
    d = db.DATA / f"ws{ws_id}" / "proposals"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _client_block(ws_id, name):
    try:
        from . import clients
        c = clients.find(ws_id, name)
    except Exception:
        c = None
    if not c:
        return f"Client: {name} (notun / saved context nei)।"
    bits = [f"Client: {c['name']}"]
    for k in ("site", "email", "phone", "notes"):
        if c.get(k):
            bits.append(f"{k}: {c[k]}")
    return " | ".join(bits)


def _docx(path_md, text, title):
    try:
        import docx
    except Exception:
        return None
    try:
        doc = docx.Document()
        doc.add_heading(title, 0)
        for line in text.splitlines():
            s = line.rstrip()
            if s.startswith("### "):
                doc.add_heading(s[4:], level=2)
            elif s.startswith("## "):
                doc.add_heading(s[3:], level=1)
            elif s.startswith("# "):
                doc.add_heading(s[2:], level=0)
            elif s.startswith(("- ", "* ")):
                doc.add_paragraph(s[2:], style="List Bullet")
            elif s:
                doc.add_paragraph(s)
        out = str(Path(path_md).with_suffix(".docx"))
        doc.save(out)
        return out
    except Exception:
        return None


def generate(ctx, name, brief, llm=None):
    ws_id = getattr(ctx, "ws_id", 0)
    name = (name or "").strip()
    brief = (brief or "").strip()
    if not name or not brief:
        return "Client naam ar brief dao: `proposal <client>: <ki kaj, budget/timeline thakle>`."
    if llm is None:
        from . import agent
        llm = agent.llm
    cblock = _client_block(ws_id, name)
    sys_ = (f"You are {OWNER}, founder of {BRAND} ({EMAIL}), a web/software + marketing agency. Write a professional, client-ready "
            "PROPOSAL in clean Markdown that Noman can send almost as-is. Be concrete and specific to the brief — never generic filler. "
            "Use these sections, in order:\n"
            "# <project title>\n"
            "## Summary — 2-3 lines: what they need and the outcome.\n"
            "## Scope — what's included (bulleted), and a short 'Not included' list.\n"
            "## Deliverables — concrete, numbered.\n"
            "## Timeline — milestones in a table (Phase | What | When), realistic weeks.\n"
            "## Pricing — a table (Item | Price). If the brief gives a budget use it; otherwise give a sensible BDT (৳) range and label it "
            "an estimate. Include payment terms (e.g. 50% advance).\n"
            "## Terms — revisions, what you need from the client, support window.\n"
            "## Next steps — how to accept and start.\n"
            f"Sign off as {OWNER}, {BRAND}, {EMAIL}. Keep the tone confident and warm. Match the brief's language (Banglish ok).")
    usr = f"{cblock}\n\nBRIEF:\n{brief}"
    try:
        n = int(db.get_setting("best_of_n") or 1)
    except ValueError:
        n = 1
    text = ""
    if n >= 2:
        from . import bestofn
        text, _info = bestofn.generate(ws_id, sys_, usr, "write", n, llm)
    if not text:
        try:
            from . import quality
            strong = quality.strong_ready(ws_id)
        except Exception:
            strong = None
        try:
            text = (quality.ask_strong(ws_id, sys_, usr, "proposal") if strong else llm(ws_id, sys_, usr, "write")) or ""
        except Exception:
            text = llm(ws_id, sys_, usr, "write") or ""
    text = (text or "").strip()
    if not text:
        return "Proposal banate parlam na — abar try koro ba brief-ta aro detail dao."
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "client"
    md_path = _out_dir(ws_id) / f"proposal-{slug}-{time.strftime('%Y%m%d')}.md"
    md_path.write_text(text, encoding="utf-8")
    made = [str(md_path)]
    title = text.splitlines()[0].lstrip("# ").strip() if text.startswith("#") else f"{name} — Proposal"
    dx = _docx(str(md_path), text, title)
    if dx:
        made.append(dx)
    return (f"📄 Proposal ready: **{name}**\n\n{text[:1400]}" + ("\n\n…(puro ta file-e)" if len(text) > 1400 else "")
            + "\n\n[[details]]\n" + "\n".join("[[path:" + m + "]]" for m in made)
            + "\nReview kore client-ke পাঠাও — ami পাঠাই na. Change lagle bolো.")


# ---------- meeting scheduler ----------
def _slots(n=3):
    """Next n business-day slots at sensible hours (11:00, 15:00, 17:00 rotating), skipping Fri/Sat (BD weekend)."""
    import datetime
    out = []
    hours = [11, 15, 17]
    d = datetime.datetime.now()
    i = 0
    while len(out) < n and i < 14:
        i += 1
        d = d + datetime.timedelta(days=1)
        if d.weekday() in (4, 5):   # Fri, Sat
            continue
        h = hours[len(out) % len(hours)]
        out.append(d.replace(hour=h, minute=0, second=0, microsecond=0))
    return out


def schedule(ctx, person, when_hint="", llm=None):
    ws_id = getattr(ctx, "ws_id", 0)
    person = (person or "").strip()
    if not person:
        return "Kar sathe meeting? `schedule <naam>: <bishoy / kobe>`."
    slots = _slots(3)
    fmt = [s.strftime("%a %d %b, %I:%M %p") for s in slots]
    options = "\n".join(f"{i+1}. {t}" for i, t in enumerate(fmt))
    topic = (" (" + when_hint.strip() + ")") if when_hint.strip() else ""
    draft = (f"Assalamu alaikum {person},\n\n"
             f"{BRAND}-er pokkho theke{topic} ekta short meeting korte chai. Ei tin ta time-er moddhe apnar jonno kon ta "
             f"subidha hoy janaben — ami confirm kore debo:\n\n{options}\n\n"
             f"Onno time preferable hole bolben.\n\nDhonnobad,\n{OWNER}\n{BRAND} · {EMAIL}")
    db.x("CREATE TABLE IF NOT EXISTS meetings(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, person TEXT, topic TEXT, slots TEXT, status TEXT, ts REAL)")
    db.x("INSERT INTO meetings(ws_id, person, topic, slots, status, ts) VALUES(?,?,?,?,?,?)",
         (ws_id, person, when_hint.strip(), " | ".join(fmt), "proposed", time.time()))
    return (f"🗓 {person}-er sathe meeting-er jonno 3 ta slot proposи korlam + ekta message draft korlam:\n\n{draft}"
            "\n\n[[details]]\nEi message-ta tumi পাঠাও (ami পাঠাই na)। Confirm hole `event ...` diye calendar-e boshabo ba cal.com connect thakle book korbo.")


def detect(text):
    m = re.match(r"^\s*(?:proposal|proposhal|prostab)\s+(.+?)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("proposal", m.group(1).strip(), m.group(2).strip())
    m = re.match(r"^\s*(?:schedule|meeting set|meeting fix)\s+(.+?)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("schedule", m.group(1).strip(), m.group(2).strip())
    m = re.match(r"^\s*(?:schedule|meeting set|meeting fix)\s+(.+)$", text, re.I)
    if m and not re.search(r"\.(mp3|wav|m4a|ogg|opus|mp4)\b", m.group(1), re.I):
        return ("schedule", m.group(1).strip(), "")
    return None
