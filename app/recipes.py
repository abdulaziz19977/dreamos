"""Saved recipes — give a name to a command (or a short web/agent task) Noman runs again and again, then replay it with one word. A recipe is
just the saved command text; running it re-dispatches that command through DreamOS exactly as if typed. Great for repeated web tasks:
`recipe add rank: browse google.com and search 'dreamlance it'` then later just `recipe rank`."""
import re
import time

from . import db


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS recipes(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, name TEXT, command TEXT, runs INTEGER DEFAULT 0, ts REAL, UNIQUE(ws_id, name))")


def save(ws_id, name, command):
    ensure()
    name = (name or "").strip().lower()
    command = (command or "").strip()
    if not name or not command:
        return "Nam ar command duitoi dao: `recipe add <nam>: <ja korbe>`."
    db.x("INSERT INTO recipes(ws_id, name, command, ts) VALUES(?,?,?,?) "
         "ON CONFLICT(ws_id, name) DO UPDATE SET command=excluded.command, ts=excluded.ts",
         (ws_id, name, command, time.time()))
    return f"✅ Recipe '{name}' save korlam. Ekhon `recipe {name}` dilei eita abar chalabo:\n  → {command[:120]}"


def get(ws_id, name):
    ensure()
    return db.q("SELECT * FROM recipes WHERE ws_id=? AND name=?", (ws_id, (name or "").strip().lower()), one=True)


def listing(ws_id):
    ensure()
    rows = db.q("SELECT name, command, runs FROM recipes WHERE ws_id=? ORDER BY runs DESC, name", (ws_id,))
    if not rows:
        return ("Kono recipe nei. Je kaj বারবার koro oita save koro:\n"
                "`recipe add <nam>: <command>` — jemon `recipe add rank: browse kore 'dreamlance it' google-e search koro`.")
    out = ["🔖 Recipes:"]
    for r in rows:
        out.append(f"• {r['name']} — {r['command'][:70]}" + (f"  ({r['runs']}x)" if r["runs"] else ""))
    return "\n".join(out) + "\n\n`recipe <nam>` diye chalao · `recipe del <nam>` muche fela."


def remove(ws_id, name):
    ensure()
    name = (name or "").strip().lower()
    row = get(ws_id, name)
    if not row:
        return f"'{name}' naame recipe nei."
    db.x("DELETE FROM recipes WHERE ws_id=? AND name=?", (ws_id, name))
    return f"'{name}' recipe muche felechi."


def run(ctx, name, llm=None):
    """Replay a saved recipe: look it up, re-detect its command, and dispatch it as if Noman typed it now."""
    ws_id = getattr(ctx, "ws_id", 0)
    row = get(ws_id, name)
    if not row:
        return f"'{name}' naame recipe nei. `recipes` diye dekho ki ki ache."
    cmd = row["command"]
    db.x("UPDATE recipes SET runs=runs+1 WHERE id=?", (row["id"],))
    from . import agent
    intent = agent.detect(cmd)
    if not intent:
        # No special command matched — run it as a free agent goal.
        intent = ("agent", cmd)
    try:
        ctx.text = cmd          # so any flow that reads the typed text sees the recipe's command
    except Exception:
        pass
    if hasattr(ctx, "log"):
        ctx.log(f"🔖 Recipe '{name}' chalacchi: {cmd[:80]}")
    return agent.dispatch(ctx, intent)


def detect(text):
    m = re.match(r"^\s*recipe\s+(?:add|save)\s+([\w\-]+)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("recipe_save", m.group(1).strip(), m.group(2).strip())
    m = re.match(r"^\s*recipe\s+(?:del|delete|remove|muche)\s+([\w\-]+)\s*$", text, re.I)
    if m:
        return ("recipe_del", m.group(1).strip())
    if re.match(r"^\s*recipes?\s*$", text, re.I):
        return ("recipe_list",)
    m = re.match(r"^\s*recipe\s+(?:run\s+)?([\w\-]+)\s*$", text, re.I)
    if m:
        return ("recipe_run", m.group(1).strip())
    return None
