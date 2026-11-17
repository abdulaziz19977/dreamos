"""Autonomous task queue — Noman drops tasks in during the day; DreamOS works through them one by one (each with the perfect loop)
on demand or overnight, and reports. Side-effectful steps still need approval, so in an unattended overnight run those are HELD and
reported, never done silently.
 q add: <task>        add a task        |  q / queue         the list
 q run / kaj gula koro  do them all now  |  q clear / q del <id>
 routine on night     work through the queue every night and report"""
import time

from . import db


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS agent_queue(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, task TEXT, status TEXT DEFAULT 'pending', "
         "result TEXT, ts REAL, done_ts REAL)")


def add(ws_id, task):
    ensure()
    task = (task or "").strip()
    if not task:
        return 0
    return db.x("INSERT INTO agent_queue(ws_id, task, status, ts) VALUES(?,?, 'pending', ?)", (ws_id, task[:2000], time.time()))


def pending(ws_id):
    ensure()
    return db.q("SELECT * FROM agent_queue WHERE ws_id=? AND status='pending' ORDER BY id", (ws_id,))


def listing(ws_id):
    ensure()
    rows = db.q("SELECT * FROM agent_queue WHERE ws_id=? ORDER BY id DESC LIMIT 30", (ws_id,))
    if not rows:
        return "📋 Queue khali. Kaj add korte: `q add: <ja korte hobe>`. Shob ekbare korte: `q run`. Proti rate nijei korate: `routine on night`."
    ic = {"pending": "⬜", "running": "⏳", "done": "✅", "held": "🔐", "error": "❌"}
    out = ["📋 Autonomous queue:"]
    for r in rows:
        out.append(f"{ic.get(r['status'], '•')} #{r['id']} {r['task'][:80]}" + (f" — {(r['result'] or '')[:60]}" if r["status"] in ("done", "held", "error") else ""))
    out.append("\n`q run` — shob pending kaj koro · `q clear` — shesh/done muche · `q del <id>`")
    return "\n".join(out)


def remove(ws_id, qid):
    ensure()
    db.x("DELETE FROM agent_queue WHERE ws_id=? AND id=?", (ws_id, qid))
    return f"#{qid} muchechi."


def clear(ws_id, which="done"):
    ensure()
    if which == "all":
        db.x("DELETE FROM agent_queue WHERE ws_id=?", (ws_id,))
        return "Puro queue clear korechi."
    db.x("DELETE FROM agent_queue WHERE ws_id=? AND status IN ('done','error','held')", (ws_id,))
    return "Sesh howa kaj gula queue theke muchechi."


def run_all(run, llm=None, limit=20, parallel=False):
    """Work through every pending task in order, each as a full agent run with the perfect loop. Returns a summary. In an unattended
    run, steps that need approval are held (ctx.need returns False) and reported — nothing side-effectful happens silently."""
    from . import agent
    ws_id = getattr(run, "ws_id", 0)
    items = pending(ws_id)[:limit]
    if not items:
        return "Queue-te pending kaj nei."
    heads, done, held = [], 0, 0

    def _one(it):
        db.x("UPDATE agent_queue SET status='running' WHERE id=?", (it["id"],))
        try:
            intent = agent.detect(it["task"]) or ("agent", it["task"])
            res = str(agent.dispatch(run, intent))
        except Exception as ex:
            res = f"❌ {str(ex)[:200]}"
        head = next((l for l in res.split("[[details]]")[0].strip().splitlines() if l.strip()), "")[:200]
        status = "held" if ("permission" in res.lower() or "DENIED" in res or "scheduled run e ask" in res) else ("error" if head.startswith("❌") else "done")
        db.x("UPDATE agent_queue SET status=?, result=?, done_ts=? WHERE id=?", (status, head, time.time(), it["id"]))
        return it, status, head

    if parallel:
        from . import parallel as _par
        results = [r for _it, r in _par.pmap(_one, items, workers=3) if isinstance(r, tuple)]
    else:
        results = []
        for it in items:
            getattr(run, "log", lambda *a, **k: None)(f"📋 Queue #{it['id']}: {it['task'][:80]}")
            results.append(_one(it))
    for it, status, head in results:
        if status == "held":
            held += 1
        elif status == "done":
            done += 1
        heads.append(f"{'✅' if status == 'done' else '🔐' if status == 'held' else '❌'} #{it['id']} {it['task'][:60]} — {head}")
    summary = f"📋 Queue sesh: {done} kaj hoyeche" + (f", {held} ta tomar approval-er opekkhay (unattended-e deya jay ni)" if held else "") + "."
    return summary + "\n\n[[details]]\n" + "\n".join(heads)


def scheduled(run, llm=None):
    """Night routine entry: run the queue and notify with the summary."""
    res = run_all(run, llm)
    try:
        if getattr(run, "unattended", False):
            from .agent import notify
            from . import replies
            notify("📋 DreamOS raat-er kaj sesh", replies.short_part(res))
    except Exception:
        pass
    return res


def detect(text):
    import re
    m = re.match(r"^\s*(?:q|queue)\s+(?:add|jog)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("q_add", m.group(1).strip())
    if re.match(r"^\s*(?:q|queue)\s*(?:list)?\s*$", text, re.I):
        return ("q_list",)
    if re.match(r"^\s*(?:q|queue)\s+run\s+parallel\s*$", text, re.I):
        return ("q_run_par",)
    if re.match(r"^\s*(?:q|queue)\s+run\s*$", text, re.I) or re.match(r"^\s*kaj\s*gula\s*(koro|kore\s*felo|sesh\s*koro)\s*$", text, re.I):
        return ("q_run",)
    if re.match(r"^\s*(?:q|queue)\s+clear\s*$", text, re.I):
        return ("q_clear", "done")
    m = re.match(r"^\s*(?:q|queue)\s+del\s+(\d+)\s*$", text, re.I)
    if m:
        return ("q_del", int(m.group(1)))
    return None
