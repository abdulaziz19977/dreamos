"""Don remembers your conversations.
Every night (and, if missed, the first time DreamOS runs the next day) the day's chat in each project is summarised into memory:
decisions, facts you told him, promises/follow-ups, open questions. Normal chat finds these memories automatically.
 kal ki kotha holo / recap        yesterday's summary          shoptaher summary   last 7 days
Don's daily hello adds one follow-up from yesterday ("Kal bolechhile ...")."""
import datetime as dt
import re
import time
from . import db

BD = dt.timezone(dt.timedelta(hours=6))
SUM_SYS = """Summarise ONE day of chat between Noman (owner of DreamLance IT, Bangladesh) and his AI assistant.
Write 3-8 short Banglish bullet lines, only what matters later:
- "Decision: ..." / "Fact: ..." (things Noman said about his work, clients, prices, plans)
- "Follow-up: ..." (things to do / check later, with the date if said)
- "Open: ..." (questions not answered)
No small talk, no greetings, no secrets/keys/passwords/card numbers. If nothing matters, reply exactly: NOTHING"""


def _day_bounds(d):
    a = dt.datetime.combine(d, dt.time(0), BD).timestamp()
    return a, a + 86400


def summarize_day(ws_id, d, llm):
    """-> summary text or '' (stored as memory kind 'daylog'). Idempotent per (ws, day)."""
    tag = f"[{d.isoformat()}]"
    if db.q("SELECT 1 FROM memories WHERE ws_id=? AND kind='daylog' AND text LIKE ?", (ws_id, tag + "%"), one=True):
        return ""
    a, b = _day_bounds(d)
    msgs = db.q("SELECT role, content, task_type FROM messages WHERE ws_id=? AND ts>=? AND ts<? AND COALESCE(thread,0) NOT IN (SELECT id FROM threads WHERE temp=1) ORDER BY id", (ws_id, a, b))
    msgs = [m for m in msgs if m["task_type"] not in ("help", "persona") and (m["content"] or "").strip()]
    if len([m for m in msgs if m["role"] == "user"]) < 2:
        return ""
    convo = "\n".join(f"{'Noman' if m['role'] == 'user' else 'AI'}: {m['content'][:500]}" for m in msgs)[-12000:]
    from . import privacy
    masked, _ = privacy.mask(convo)
    out = (llm(ws_id, SUM_SYS, masked, "simple") or "").strip()
    if not out or out.upper().startswith("NOTHING"):
        db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(?,?,?,?)", (ws_id, "daylog", f"{tag} (kichu joruri na)", time.time()))
        return ""
    db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(?,?,?,?)", (ws_id, "daylog", f"{tag} {out[:1500]}", time.time()))
    return out


def nightly(llm, today=None):
    """Summarise yesterday (and today after 23:00) for every project with chat."""
    now = dt.datetime.now(BD)
    today = today or now.date()
    days = [today - dt.timedelta(days=1)] + ([today] if now.hour >= 23 else [])
    done = 0
    for w in db.q("SELECT id FROM workspaces"):
        for d in days:
            try:
                if summarize_day(w["id"], d, llm):
                    done += 1
            except Exception:
                pass
    return done


def followup_line(ws_id, today=None):
    """One 'Kal bolechhile ...' line for Don's hello, or ''."""
    d = (today or dt.datetime.now(BD).date()) - dt.timedelta(days=1)
    r = db.q("SELECT text FROM memories WHERE ws_id=? AND kind='daylog' AND text LIKE ?", (ws_id, f"[{d.isoformat()}]%"), one=True)
    if not r:
        return ""
    m = re.search(r"Follow-up:\s*(.+)", r["text"])
    return f"Kal bolechhile: {m.group(1).strip()[:160]}" if m else ""


def show(ws_id, which="day", llm=None):
    today = dt.datetime.now(BD).date()
    if llm:
        try:
            summarize_day(ws_id, today - dt.timedelta(days=1), llm)
        except Exception:
            pass
    n = 7 if which == "week" else 1
    rows = []
    for i in range(1, n + 1):
        d = today - dt.timedelta(days=i)
        r = db.q("SELECT text FROM memories WHERE ws_id=? AND kind='daylog' AND text LIKE ?", (ws_id, f"[{d.isoformat()}]%"), one=True)
        if r and "(kichu joruri na)" not in r["text"]:
            rows.append(f"📅 {d:%a %d %b}\n" + r["text"].split("] ", 1)[-1])
    if not rows:
        return "Kal-er kono joruri kotha mone rakhar moto pai ni." if n == 1 else "Gato 7 diner kono summary nai (kotha kom hoyeche ba AI connect chhilo na)."
    return ("🧠 Kal ja kotha holo:\n\n" if n == 1 else "🧠 Gato shoptaher kotha:\n\n") + "\n\n".join(rows)
