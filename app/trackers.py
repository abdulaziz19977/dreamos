"""Business trackers for DreamLance IT — plugin/theme licence & sales, student/customer leads, and invoice drafts. All data stays
in DreamOS (one records table). Nothing is sent or charged — invoices are DRAFTS the owner sends himself."""
import json
import re
import time

from . import db


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, kind TEXT, title TEXT, "
         "data TEXT, status TEXT, ts REAL)")


def _add(ws_id, kind, title, data, status="open"):
    ensure()
    return db.x("INSERT INTO records(ws_id, kind, title, data, status, ts) VALUES(?,?,?,?,?,?)",
                (ws_id, kind, title[:200], json.dumps(data, ensure_ascii=False), status, time.time()))


def _list(ws_id, kind):
    ensure()
    rows = db.q("SELECT * FROM records WHERE ws_id=? AND kind=? ORDER BY id DESC LIMIT 100", (ws_id, kind))
    for r in rows:
        try:
            r["d"] = json.loads(r["data"] or "{}")
        except Exception:
            r["d"] = {}
    return rows


def _get(ws_id, rid):
    ensure()
    r = db.q("SELECT * FROM records WHERE ws_id=? AND id=?", (ws_id, rid), one=True)
    if r:
        try:
            r["d"] = json.loads(r["data"] or "{}")
        except Exception:
            r["d"] = {}
    return r


# ---------------- licences / sales ----------------
def licence_add(ws_id, product, customer, amount=None, expires=""):
    rid = _add(ws_id, "licence", f"{product} — {customer}", {"product": product, "customer": customer, "amount": amount, "expires": expires}, "active")
    return f"✅ Licence #{rid}: {product} → {customer}" + (f" ({amount})" if amount else "") + (f", expires {expires}" if expires else "") + "."


def licences(ws_id):
    rows = _list(ws_id, "licence")
    if not rows:
        return "Kono licence track kora nei. `licence add <product> <customer> [amount] [expires]`."
    income = sum(float(r["d"].get("amount") or 0) for r in rows)
    out = [f"🔑 Licence / sales ({len(rows)}) — total: {income:g}:"]
    for r in rows[:40]:
        d = r["d"]
        out.append(f"#{r['id']} {d.get('product')} → {d.get('customer')}" + (f" · {d.get('amount')}" if d.get("amount") else "") + (f" · exp {d.get('expires')}" if d.get("expires") else "") + (f" [{r['status']}]" if r["status"] != "active" else ""))
    return "\n".join(out)


# ---------------- leads (customers / students) ----------------
def lead_add(ws_id, name, note=""):
    rid = _add(ws_id, "lead", name, {"name": name, "notes": ([note] if note else []), "stage": "new"}, "open")
    return f"✅ Lead #{rid}: {name}" + (f" — {note}" if note else "") + ". `lead note {id}: <kotha>`, `lead stage {id} <new/talking/won/lost>`."


def lead_note(ws_id, rid, note):
    r = _get(ws_id, rid)
    if not r or r["kind"] != "lead":
        return f"Lead #{rid} nei."
    d = r["d"]
    d.setdefault("notes", []).append(f"{time.strftime('%d %b %H:%M')}: {note}")
    d["last"] = time.time()
    db.x("UPDATE records SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), rid))
    return f"📝 Lead #{rid} ({d.get('name')})-e note jog korlam."


def lead_stage(ws_id, rid, stage):
    r = _get(ws_id, rid)
    if not r or r["kind"] != "lead":
        return f"Lead #{rid} nei."
    d = r["d"]; d["stage"] = stage; d["last"] = time.time()
    st = "won" if stage == "won" else ("lost" if stage == "lost" else "open")
    db.x("UPDATE records SET data=?, status=? WHERE id=?", (json.dumps(d, ensure_ascii=False), st, rid))
    return f"Lead #{rid} → {stage}."


def leads(ws_id):
    rows = _list(ws_id, "lead")
    if not rows:
        return "Kono lead track kora nei. `lead add <naam> [note]`."
    by = {}
    for r in rows:
        by.setdefault(r["d"].get("stage", "new"), []).append(r)
    out = [f"👥 Leads ({len(rows)}):"]
    for st in ("new", "talking", "won", "lost"):
        g = by.get(st, [])
        if g:
            out.append(f"\n{st.upper()} ({len(g)}):")
            for r in g[:20]:
                d = r["d"]
                out.append(f"  #{r['id']} {d.get('name')}" + (f" — {d['notes'][-1][:50]}" if d.get("notes") else ""))
    return "\n".join(out)


def lead_show(ws_id, rid):
    r = _get(ws_id, rid)
    if not r or r["kind"] != "lead":
        return f"Lead #{rid} nei."
    d = r["d"]
    return f"👤 Lead #{rid}: {d.get('name')} [{d.get('stage')}]" + (f" · follow-up {d['due']}" if d.get("due") else "") + "\n" + "\n".join("  • " + n for n in d.get("notes", [])[-15:])


# ---------------- lead follow-up dates ----------------
def _parse_when(w, today=None):
    """'kal' / 'aj' / 'porshu' / '3d' / '2 din' / '2026-12-01' / '01-12-2026' -> 'YYYY-MM-DD' or ''."""
    import datetime as dt
    today = today or dt.date.today()
    w = (w or "").strip().lower()
    if w in ("aj", "ajke", "today"):
        return today.isoformat()
    if w in ("kal", "kalke", "tomorrow"):
        return (today + dt.timedelta(days=1)).isoformat()
    if w in ("porshu", "porsu"):
        return (today + dt.timedelta(days=2)).isoformat()
    m = re.match(r"^\+?(\d{1,3})\s*(?:d|din|days?)$", w)
    if m:
        return (today + dt.timedelta(days=int(m.group(1)))).isoformat()
    m = re.match(r"^(?:next\s+week|shamne\s+shoptah)$", w)
    if m:
        return (today + dt.timedelta(days=7)).isoformat()
    for f in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(w, f).date().isoformat()
        except ValueError:
            pass
    return ""


def lead_due(ws_id, rid, when, today=None):
    r = _get(ws_id, rid)
    if not r or r["kind"] != "lead":
        return f"Lead #{rid} nei."
    day = _parse_when(when, today)
    if not day:
        return "Tarikh bujhi ni. Jemon: `lead due 3 kal`, `lead due 3 3d`, `lead due 3 2026-12-01`."
    d = r["d"]
    d["due"] = day
    db.x("UPDATE records SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), rid))
    return f"⏰ Lead #{rid} ({d.get('name')}) — follow-up {day}."


def leads_due(ws_id, today=None):
    """Open leads whose follow-up date is today or already past. -> (text, count)"""
    import datetime as dt
    today = today or dt.date.today()
    rows = [r for r in _list(ws_id, "lead") if r["status"] == "open" and r["d"].get("due")]
    late, now_, soon = [], [], []
    for r in rows:
        try:
            n = (dt.date.fromisoformat(r["d"]["due"]) - today).days
        except ValueError:
            continue
        (late if n < 0 else now_ if n == 0 else soon if n <= 3 else []).append((n, r))
    if not (late or now_ or soon):
        return "✅ Ajker moto kono lead follow-up baki nei. (`lead due <id> kal` diye tarikh dao)", 0
    out = []
    for title, g in (("🔴 Deri hoye geche", late), ("🟠 Aj", now_), ("🟡 Agami 3 din", soon)):
        if g:
            out.append(f"{title}:")
            for n, r in sorted(g, key=lambda x: x[0]):
                d = r["d"]
                last = f" — {d['notes'][-1][:50]}" if d.get("notes") else ""
                out.append(f"  #{r['id']} {d.get('name')} [{d.get('stage', 'new')}] · {d['due']}{last}")
    return "📞 Lead follow-up:\n" + "\n".join(out) + "\n\n`lead note <id>: <ki holo>` · `lead due <id> <kobe>` · `draft reply: <tar message>`", len(late) + len(now_)


# ---------------- invoice / quotation draft ----------------
def invoice_draft(ws_id, customer, amount, desc="", kind="Invoice"):
    num = len(_list(ws_id, "invoice")) + 1
    no = f"DLIT-{time.strftime('%Y')}-{num:03d}"
    _add(ws_id, "invoice", f"{no} — {customer}", {"no": no, "customer": customer, "amount": amount, "desc": desc, "kind": kind}, "draft")
    body = (f"# {kind}\n\n**DreamLance IT** — Noman\n\n{kind} No: {no}\nDate: {time.strftime('%d %b %Y')}\n\n"
            f"**Bill to:** {customer}\n\n| Description | Amount |\n|---|---|\n| {desc or 'Service'} | {amount} |\n| **Total** | **{amount}** |\n\n"
            f"Payment: (tomar bKash/bank/UddoktaPay detail ekhane boshao)\n\n_Draft — pathanor age check koro._")
    return f"🧾 {kind} draft ({no}) — {customer}, {amount}:\n[[details]]\n{body}"


def invoices(ws_id):
    rows = _list(ws_id, "invoice")
    if not rows:
        return "Kono invoice nei. `invoice <customer> <amount> [for <ja>]`."
    return "🧾 Invoices:\n" + "\n".join(f"#{r['id']} {r['d'].get('no')} → {r['d'].get('customer')} · {r['d'].get('amount')} [{r['status']}]" for r in rows[:40])


def counts(ws_id):
    ensure()
    def c(kind, extra=""):
        return db.q(f"SELECT COUNT(*) n FROM records WHERE ws_id=? AND kind=?{extra}", (ws_id, kind), one=True)["n"]
    return {"licences": c("licence"), "leads": c("lead"), "leads_won": c("lead", " AND status='won'"), "invoices": c("invoice")}


def detect(text):
    m = re.match(r"^\s*licen[cs]e\s+add\s+(\S+)\s+(\S+)(?:\s+(\S+))?(?:\s+(\S+))?\s*$", text, re.I)
    if m:
        return ("lic_add", m.group(1), m.group(2), m.group(3), m.group(4) or "")
    if re.match(r"^\s*licen[cs]es?\s*$", text, re.I):
        return ("lic_list",)
    m = re.match(r"^\s*lead\s+add\s+([^:]+?)(?:\s*:\s*(.+))?\s*$", text, re.I)
    if m:
        return ("lead_add", m.group(1).strip(), (m.group(2) or "").strip())
    m = re.match(r"^\s*lead\s+note\s+(\d+)\s*:\s*(.+)$", text, re.I | re.S)
    if m:
        return ("lead_note", int(m.group(1)), m.group(2).strip())
    m = re.match(r"^\s*lead\s+stage\s+(\d+)\s+(\w+)\s*$", text, re.I)
    if m:
        return ("lead_stage", int(m.group(1)), m.group(2).lower())
    m = re.match(r"^\s*lead\s+due\s+(\d+)\s+(.+?)\s*$", text, re.I)
    if m:
        return ("lead_due", int(m.group(1)), m.group(2).strip())
    if re.match(r"^\s*(?:leads?\s+due|lead\s+follow-?up|follow-?ups?)\s*$", text, re.I):
        return ("leads_due",)
    m = re.match(r"^\s*lead\s+(\d+)\s*$", text, re.I)
    if m:
        return ("lead_show", int(m.group(1)))
    if re.match(r"^\s*leads?\s*$", text, re.I):
        return ("lead_list",)
    m = re.match(r"^\s*(quotation|quote)\s+([^\d]+?)\s+([\d,.]+)(?:\s+for\s+(.+))?\s*$", text, re.I)
    if m:
        return ("quote", m.group(2).strip(), m.group(3).strip(), (m.group(4) or "").strip(), "Quotation")
    return None
