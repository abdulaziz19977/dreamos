"""Time tracking — how many hours went into which client / project, and an invoice draft from it.

  timer start <client or project>[: what you are doing]      (starting a new one stops the running one)
  timer stop   ·   timer status   ·   timer cancel
  time add 2h30m <client>[: note]  [yesterday | 2026-11-18]     log time by hand (90m, 1.5h, 2h 30m)
  time report [today | week | month | all] [<client>]           totals per client, then per day
  time list [<client>]                                          the last entries (with ids)   ·   time delete <id>
  time invoice <client> rate <taka per hour> [week | month]     an invoice DRAFT (in `invoices`) from the un-billed hours; those entries get marked billed

Everything stays in DreamOS. A timer left running more than 12 hours is cut to 12 h when stopped and marked so you can fix it. Nothing is sent or charged —
the invoice is a draft like every other DreamOS invoice."""
import datetime as dt
import re
import time

from . import db

MAX_RUN = 12 * 3600


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS time_entries(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, client TEXT, note TEXT DEFAULT '', start REAL, secs INTEGER DEFAULT 0, running INTEGER DEFAULT 0, billed INTEGER DEFAULT 0, flag TEXT DEFAULT '')")


def norm_client(c):
    return re.sub(r"\s+", " ", (c or "").strip())[:60]


def parse_dur(s):
    """'2h30m' / '90m' / '1.5h' / '2h 30m' -> seconds (0 when not a duration)."""
    s = (s or "").lower().replace(" ", "")
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+)m(?:in)?)?", s)
    if not m or not (m.group(1) or m.group(2)):
        return 0
    return int(float(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60)


def fmt(secs):
    h, m = int(secs) // 3600, (int(secs) % 3600) // 60
    return f"{h}h {m:02d}m" if h else f"{m}m"


def running(ws_id):
    ensure()
    return db.q("SELECT * FROM time_entries WHERE ws_id=? AND running=1 ORDER BY id DESC LIMIT 1", (ws_id,), one=True)


def stop(ws_id, now=None):
    r = running(ws_id)
    if not r:
        return None
    now = now or time.time()
    secs = int(now - r["start"])
    flag = ""
    if secs > MAX_RUN:
        secs, flag = MAX_RUN, "cut"
    db.x("UPDATE time_entries SET running=0, secs=?, flag=? WHERE id=?", (max(secs, 0), flag, r["id"]))
    return dict(r, secs=secs, flag=flag)


def start(ws_id, client, note="", now=None):
    ensure()
    prev = stop(ws_id, now)
    db.x("INSERT INTO time_entries(ws_id,client,note,start,running) VALUES(?,?,?,?,1)", (ws_id, norm_client(client), note.strip()[:200], now or time.time()))
    return prev


def _range(period, today=None):
    today = today or dt.date.today()
    if period == "today":
        a = today
    elif period == "week":
        a = today - dt.timedelta(days=(today.weekday() + 2) % 7)          # Bangladesh week starts Saturday
    elif period == "month":
        a = today.replace(day=1)
    else:
        return 0.0
    return time.mktime(a.timetuple())


def _rows(ws_id, period="all", client="", unbilled=False, today=None):
    ensure()
    q, args = "SELECT * FROM time_entries WHERE ws_id=? AND running=0 AND start>=?", [ws_id, _range(period, today)]
    if client:
        q += " AND lower(client)=lower(?)"
        args.append(norm_client(client))
    if unbilled:
        q += " AND billed=0"
    return db.q(q + " ORDER BY start", tuple(args))


def report(ws_id, period="week", client="", today=None):
    rows = _rows(ws_id, period, client, today=today)
    if not rows:
        return f"⏱ {period}: kono time log nai" + (f" ({client})" if client else "") + ". `timer start <client>` ba `time add 2h <client>`."
    by, days = {}, {}
    for r in rows:
        by[r["client"]] = by.get(r["client"], 0) + r["secs"]
        d = time.strftime("%d %b", time.localtime(r["start"]))
        days[d] = days.get(d, 0) + r["secs"]
    tot = sum(by.values())
    L = [f"⏱ **Time report — {period}{' · ' + client if client else ''}**: mot {fmt(tot)}"]
    L += [f"• {c}: {fmt(s)} ({round(100 * s / tot)}%)" for c, s in sorted(by.items(), key=lambda x: -x[1])]
    L.append("Din onujayi: " + " · ".join(f"{d} {fmt(s)}" for d, s in days.items()))
    ub = sum(r["secs"] for r in rows if not r["billed"])
    if ub:
        L.append(f"Bill hoy ni: {fmt(ub)}")
    cut = [r["id"] for r in rows if r["flag"] == "cut"]
    if cut:
        L.append(f"⚠ Timer 12 ghontar beshi cholechilo, 12h-e kete diyechi: #{', #'.join(map(str, cut))} (bhul hole `time delete <id>` kore `time add` koro)")
    return "\n".join(L)


def invoice(ws_id, client, rate, period="all", today=None):
    rows = _rows(ws_id, period, client, unbilled=True, today=today)
    if not rows:
        return f"{client}-er bill-na-howa kono time nai."
    secs = sum(r["secs"] for r in rows)
    hours = round(secs / 3600, 2)
    amount = round(hours * rate)
    from . import trackers
    out = trackers.invoice_draft(ws_id, rows[0]["client"], amount, f"{hours} hour × {rate:g} taka ({time.strftime('%d %b', time.localtime(rows[0]['start']))} – {time.strftime('%d %b', time.localtime(rows[-1]['start']))})")
    db.x(f"UPDATE time_entries SET billed=1 WHERE id IN ({','.join('?' * len(rows))})", tuple(r["id"] for r in rows))
    return f"🧾 {fmt(secs)} ({hours} h) × {rate:g} = **{amount:,} taka** — invoice DRAFT holo, {len(rows)} entry 'billed'.\n{out}"


RX_T = re.compile(r"^\s*timer\s+(start|stop|status|cancel)\b\s*(.*)$", re.I | re.S)
RX_A = re.compile(r"^\s*time\s+(add|report|list|delete|invoice)\b\s*(.*)$", re.I | re.S)


def detect(text):
    t = (text or "").strip()
    if len(t) > 400:
        return None
    m = RX_T.match(t)
    if m:
        return ("timetrack", "t_" + m.group(1).lower(), m.group(2).strip())
    m = RX_A.match(t)
    if m:
        return ("timetrack", m.group(1).lower(), m.group(2).strip())
    return None


def run(ws_id, sub, arg, now=None):
    ensure()
    now = now or time.time()
    if sub == "t_start":
        client, _, note = arg.partition(":")
        if not client.strip():
            return "Kar kaj? `timer start EcomSuite: checkout fix`"
        prev = start(ws_id, client, note, now)
        return (f"⏹ {prev['client']} thamlo ({fmt(prev['secs'])}). " if prev else "") + f"▶ Timer cholche: **{norm_client(client)}**" + (f" — {note.strip()}" if note.strip() else "") + "\n\n[[chips:⏹ Stop|timer stop;;⏱ Status|timer status]]"
    if sub == "t_stop":
        r = stop(ws_id, now)
        return (f"⏹ {r['client']}: {fmt(r['secs'])} log holo." + (" ⚠ 12 ghontar beshi cholechilo — 12h-e katlam." if r["flag"] else "") + "\n\n[[chips:📊 Ajker report|time report today;;📊 Week|time report week]]") if r else "Kono timer cholche na."
    if sub == "t_status":
        r = running(ws_id)
        return f"▶ {r['client']} — {fmt(now - r['start'])} dhore cholche" + (f" ({r['note']})" if r["note"] else "") if r else "Kono timer cholche na. `timer start <client>`"
    if sub == "t_cancel":
        r = running(ws_id)
        if r:
            db.x("DELETE FROM time_entries WHERE id=?", (r["id"],))
        return "🗑 Cholti timer batil (log hoy ni)." if r else "Kono timer cholche na."
    if sub == "add":
        m = re.match(r"^((?:\d+(?:\.\d+)?\s*h)?\s*(?:\d+\s*m(?:in)?)?)\s+(.+)$", arg, re.I)
        secs = parse_dur(m.group(1)) if m else 0
        if not secs:
            return "Format: `time add 2h30m EcomSuite: checkout fix` (90m, 1.5h)"
        rest = m.group(2)
        day = dt.date.today()
        dm = re.search(r"\s+(yesterday|gotokal|kal|\d{4}-\d\d-\d\d)\s*$", rest, re.I)
        if dm:
            rest = rest[:dm.start()]
            day = day - dt.timedelta(days=1) if not dm.group(1)[0].isdigit() else dt.date.fromisoformat(dm.group(1))
        client, _, note = rest.partition(":")
        if secs > 24 * 3600 or not client.strip():
            return "Client-er naam dao, ar ek din-e 24 ghontar beshi na."
        db.x("INSERT INTO time_entries(ws_id,client,note,start,secs) VALUES(?,?,?,?,?)", (ws_id, norm_client(client), note.strip()[:200], time.mktime(day.timetuple()) + 12 * 3600, secs))
        return f"✅ {norm_client(client)}: {fmt(secs)} log holo ({day:%d %b})."
    if sub == "report":
        m = re.match(r"^(today|aj|week|month|all)?\s*(.*)$", arg, re.I)
        return report(ws_id, {"aj": "today"}.get((m.group(1) or "week").lower(), (m.group(1) or "week").lower()), m.group(2).strip())
    if sub == "list":
        rows = _rows(ws_id, "all", arg)[-15:]
        return ("⏱ Shesh entry:\n" + "\n".join(f"#{r['id']} {time.strftime('%d %b', time.localtime(r['start']))} · {r['client']} · {fmt(r['secs'])}{' · billed' if r['billed'] else ''}{' · ' + r['note'] if r['note'] else ''}" for r in rows)) if rows else "Kono entry nai."
    if sub == "delete":
        if not arg.strip().lstrip("#").isdigit():
            return "`time delete <id>`"
        n = db.q("SELECT id FROM time_entries WHERE ws_id=? AND id=?", (ws_id, int(arg.strip().lstrip("#"))), one=True)
        if n:
            db.x("DELETE FROM time_entries WHERE id=?", (n["id"],))
        return f"🗑 #{arg.strip().lstrip('#')} muchlam." if n else "Oi entry nai."
    if sub == "invoice":
        m = re.match(r"^(.+?)\s+rate\s+(\d+(?:\.\d+)?)\s*(week|month|all)?\s*$", arg, re.I)
        if not m:
            return "Format: `time invoice EcomSuite rate 1500 month`"
        return invoice(ws_id, m.group(1), float(m.group(2)), (m.group(3) or "all").lower())
    return "timer start|stop|status · time add|report|list|invoice"
