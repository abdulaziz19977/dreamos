"""Agent run trace / replay — DeepSeek-Harness-style auditable session log.
Every agent run already saves its step-by-step timeline (data/runs/<id>.json) and a row in the runs table. This shows it back:
 agent runs                 the last runs (id, what, status)
 trace <id> | trace last    the full step-by-step log of one run (plan, tools, files, checks, result)
Read-only; changes nothing."""
import json
import re
import time

from . import db


def recent(ws_id, n=12):
    rows = db.q("SELECT id, ts, user, text, status FROM runs WHERE ws_id=? ORDER BY ts DESC LIMIT ?", (ws_id, n))
    if not rows:
        return "Kono agent run nei ekhono. `kaj: ...` ba `seo: ...` type kichu chalao."
    out = ["🗂 Shesh agent run gula (`trace <id>` diye detail dekho):"]
    ic = {"done": "✅", "error": "❌", "running": "⏳", "needs_permission": "🔐", "needs_input": "❓"}
    for r in rows:
        when = time.strftime("%d %b %H:%M", time.localtime(r["ts"])) if r.get("ts") else ""
        out.append(f"{ic.get(r['status'], '•')} `{r['id']}` — {(r['text'] or '')[:70]}  ({when})")
    return "\n".join(out)


def _last_id(ws_id):
    r = db.q("SELECT id FROM runs WHERE ws_id=? ORDER BY ts DESC LIMIT 1", (ws_id,), one=True)
    return r["id"] if r else None


def trace(ws_id, rid):
    if rid in ("last", "shesh", ""):
        rid = _last_id(ws_id)
    if not rid:
        return "Kono run pelam na."
    row = db.q("SELECT id, ws_id, user, text, status, result FROM runs WHERE id=?", (rid,), one=True)
    if not row or int(row["ws_id"]) != int(ws_id):
        return f"'{rid}' naame ei workspace-e kono run nei. `agent runs` diye list dekho."
    f = db.DATA / "runs" / f"{rid}.json"
    events = []
    if f.is_file():
        try:
            events = json.loads(f.read_text(encoding="utf-8")).get("events", [])
        except Exception:
            events = []
    head = f"🔍 Run `{rid}` — {(row['text'] or '')[:90]}  [{row['status']}]"
    lines = []
    for e in events:
        k = e.get("t")
        ts = time.strftime("%H:%M:%S", time.localtime(e["ts"])) if e.get("ts") else ""
        if k == "step":
            lines.append(f"{ts} • {e.get('text', '')[:160]}")
        elif k == "tool":
            lines.append(f"{ts} ▶ {e.get('name', '')} {str(e.get('arg', ''))[:80]}")
        elif k == "todo":
            done = sum(1 for i in e.get("items", []) if i.get("status") == "done")
            lines.append(f"{ts} 📝 todo ({done}/{len(e.get('items', []))})")
        elif k == "file":
            lines.append(f"{ts} 📄 {e.get('path', '')}")
        elif k == "cmd":
            lines.append(f"{ts} 💻 {str(e.get('cmd', ''))[:100]}")
        elif k == "check":
            lines.append(f"{ts} {'✅' if e.get('ok') else '⚠️'} check: {str(e.get('note', ''))[:120]}")
        elif k == "look":
            lines.append(f"{ts} 👁 look")
        elif k == "project":
            lines.append(f"{ts} 📁 {e.get('path', '')}")
    body = "\n".join(lines[-120:]) if lines else "(ei run-er step log save hoy ni — purono run ba restart-er age-r)"
    tail = f"\n\n[[details]]\nResult:\n{(row['result'] or '')[:2000]}"
    return head + "\n\n" + body + tail


def detect(text):
    if re.match(r"^\s*(agent runs?|run list|run history|kaj gula|agent list)\s*$", text, re.I):
        return ("agent_runs",)
    m = re.match(r"^\s*(?:trace|replay|dekho run|run dekho)\s+([\w-]+)\s*$", text, re.I)
    if m:
        return ("agent_trace", m.group(1))
    return None
