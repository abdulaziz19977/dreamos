"""Playbooks — a named, ordered list of DreamOS commands for one project, run with one word.

  playbook add <name>: <command 1> ; <command 2> ; <command 3>     (separate steps with ;  or  &&  or a new line)
  playbook run <name>        runs the steps in order, stops at the first one that fails
  playbook show <name>   ·   playbook list   ·   playbook remove <name>

Example:  playbook add weekly-seo: seo audit shopnowbd.net ; fleet watch ; client pdf Rahim last month
Each project (workspace) has its own playbooks. Every step still asks its own permissions; steps that publish / deploy / send / delete
(deploy, publish, send, delete, restore, install, ship …) are refused inside a playbook — you do those yourself. Use `routine` to run a playbook on a schedule.
"""
import re
import time

from . import db

MAX_STEPS = 12


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS playbooks(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, name TEXT, steps TEXT, runs INTEGER DEFAULT 0, "
         "last_run REAL DEFAULT 0, ts REAL, UNIQUE(ws_id, name))")


BLOCK = re.compile(r"^\s*(deploy|rollback|seo\s+(?:apply|publish)|publish|send|delete|remove|restore|install|uninstall|ship|wp\s+publish|message|whatsapp|email\s+send)\b", re.I)


def blocked(cmd):
    from . import brain
    return bool(brain.FORBIDDEN.match(cmd) or BLOCK.match(cmd))


def _slug(n):
    return re.sub(r"[^a-z0-9\-_]+", "-", (n or "").lower().strip()).strip("-")[:40]


def split_steps(s):
    parts = re.split(r"\s*(?:;|&&|\n|\s->\s)\s*", s or "")
    return [p.strip() for p in parts if p.strip()][:MAX_STEPS]


def add(ws_id, name, body):
    ensure()
    n, steps = _slug(name), split_steps(body)
    if not n or not steps:
        return "Format: `playbook add weekly-seo: seo audit site.com ; fleet watch ; client pdf Rahim`"
    bad = [s for s in steps if blocked(s)]
    if bad:
        return f"⛔ Ei step playbook-e rakha jabe na (publish/deploy/send/delete tumi nije korbe): {bad[0][:80]}"
    import json
    db.x("INSERT INTO playbooks(ws_id,name,steps,ts) VALUES(?,?,?,?) ON CONFLICT(ws_id,name) DO UPDATE SET steps=excluded.steps",
         (int(ws_id), n, json.dumps(steps, ensure_ascii=False), time.time()))
    return f"📒 Playbook '{n}' save ({len(steps)} step):\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)) + f"\n\nChalate: `playbook run {n}`"


def get(ws_id, name):
    ensure()
    import json
    r = db.q("SELECT * FROM playbooks WHERE ws_id=? AND name=?", (int(ws_id), _slug(name)), one=True)
    if not r:
        r = next((x for x in db.q("SELECT * FROM playbooks WHERE ws_id=?", (int(ws_id),)) if _slug(name) and _slug(name) in x["name"]), None)
    if r:
        r["steps"] = json.loads(r["steps"] or "[]")
    return r


def listing(ws_id):
    ensure()
    import json
    rows = db.q("SELECT * FROM playbooks WHERE ws_id=? ORDER BY name", (int(ws_id),))
    if not rows:
        return "Ei project-e kono playbook nai. `playbook add <nam>: step1 ; step2`"
    return "📒 Playbook gulo:\n" + "\n".join(f"• {r['name']} — {len(json.loads(r['steps']))} step, {r['runs']} bar chalano" for r in rows) + "\n\n`playbook run <nam>` · `playbook show <nam>`"


def show(ws_id, name):
    p = get(ws_id, name)
    if not p:
        return f"'{name}' playbook nai."
    return f"📒 {p['name']}:\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(p["steps"], 1))


def remove(ws_id, name):
    ensure()
    n = db.q("SELECT COUNT(*) n FROM playbooks WHERE ws_id=? AND name=?", (int(ws_id), _slug(name)), one=True)["n"]
    db.x("DELETE FROM playbooks WHERE ws_id=? AND name=?", (int(ws_id), _slug(name)))
    return f"🗑️ Playbook '{_slug(name)}' muche dilam." if n else f"'{name}' playbook nai."


def run(run_, name, dispatch, detect):
    """Execute the steps in order through the normal command dispatcher. Stops on the first failure."""
    p = get(run_.ws_id, name)
    if not p:
        return f"'{name}' playbook nai. `playbook list` dekho."
    db.x("UPDATE playbooks SET runs=runs+1, last_run=? WHERE id=?", (time.time(), p["id"]))
    out = [f"📒 Playbook '{p['name']}' — {len(p['steps'])} step"]
    for i, cmd in enumerate(p["steps"], 1):
        run_.log(f"▶ playbook {i}/{len(p['steps'])}: {cmd[:80]}")
        if blocked(cmd):
            out.append(f"{i}. `{cmd}` — 👤 eta tumi nije chalao")
            continue
        it = detect(cmd)
        if not it:
            out.append(f"{i}. `{cmd}` — ❌ command bujhini, playbook thamlo")
            break
        try:
            r = str(dispatch(run_, it))
        except Exception as e:
            r = f"Error: {e}"
        failed = r.startswith(("Error", "DENIED", "❌", "⛔"))
        out.append(f"{i}. `{cmd}` — {'❌' if failed else '✅'} {r[:600]}")
        if failed:
            out.append("⏹ Step fail, tai baki step gulo chollo na.")
            break
    return "\n\n".join(out)


RX = re.compile(r"^\s*playbooks?\s*(?:(add|run|show|remove|rm|delete|list)\b)?\s*(.*)$", re.I | re.S)


def detect(text):
    t = (text or "").strip()
    if not re.match(r"^playbooks?\b", t, re.I) or len(t) > 1500:
        return None
    m = RX.match(t)
    verb, rest = (m.group(1) or "").lower(), (m.group(2) or "").strip()
    if not verb or verb == "list":
        return ("pb_list",) if not rest else ("pb_run", rest.lstrip(":- "))
    if verb == "add":
        mm = re.match(r"^([\w\-\s]{1,40}?)\s*:\s*(.+)$", rest, re.S)
        return ("pb_add", mm.group(1), mm.group(2)) if mm else ("pb_add", rest, "")
    if verb in ("remove", "rm", "delete"):
        return ("pb_rm", rest.lstrip(":- "))
    return ("pb_" + verb, rest.lstrip(":- "))
