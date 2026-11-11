"""Self-improvement loop — once a week (and on `improve`) DreamOS looks at its own mistakes:
👎 with your notes, failed runs, weak eval cases, notes from the week's chats — and PROPOSES up to 5 new working rules.
Nothing changes until you approve:  improve list · improve ok 2 · improve no 2
Approved rules become memory rules that every AI call sees (all projects)."""
import json
import re
import time
from . import db

SYS = """You review an AI work agent's mistakes from the last week for Noman (DreamLance IT, Bangladesh).
From the evidence, propose at most 5 short, specific, testable working rules that would have prevented the problems.
Reply with ONE JSON object only: {"rules":[{"rule":"imperative sentence (max 25 words)","why":"one line","evidence":"which item"}]}
No vague rules ("be better"), no rules that reduce honesty or safety, nothing about publishing/sending/paying automatically.
If there is nothing useful, return {"rules":[]}."""


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS improve_props(id INTEGER PRIMARY KEY AUTOINCREMENT, rule TEXT, why TEXT, evidence TEXT, status TEXT DEFAULT 'pending', ts REAL)")


def evidence(days=7):
    since = time.time() - days * 86400
    ev = []
    for r in db.q("SELECT text FROM memories WHERE kind='rule' AND text LIKE 'Correction:%' AND ts>?", (since,)):
        ev.append("👎 " + r["text"][:300])
    for r in db.q("SELECT f.task_type, m.content FROM feedback f JOIN messages m ON m.id=f.msg_id WHERE f.score<0 AND f.ts>? LIMIT 15", (since,)):
        ev.append(f"👎 ({r['task_type']}) answer started: {(r['content'] or '')[:200]}")
    for r in db.q("SELECT text, result FROM runs WHERE status='error' AND ts>? ORDER BY ts DESC LIMIT 10", (since,)):
        ev.append(f"❌ run '{(r['text'] or '')[:80]}': {(r['result'] or '')[-200:]}")
    try:
        last = db.q("SELECT details FROM eval_runs ORDER BY id DESC LIMIT 1", one=True)
        if last:
            for d in json.loads(last["details"]):
                if d.get("score", 10) < 6:
                    ev.append(f"🧪 weak eval #{d['id']} {d['kind']} {d['score']}/10: {'; '.join(d.get('missing', [])[:2])}")
    except Exception:
        pass
    for r in db.q("SELECT text FROM memories WHERE kind='daylog' AND ts>? ORDER BY ts DESC LIMIT 5", (since,)):
        if "Open:" in r["text"]:
            ev.append("❓ " + r["text"][:200])
    return ev


def propose(llm, days=7):
    ensure()
    ev = evidence(days)
    if not ev:
        return "Ei shoptahe shekhar moto bhul pai ni (👎, fail, durbol eval nai). 👍"
    from . import privacy
    masked, _ = privacy.mask("\n".join(ev))
    raw = llm(0, SYS, "Evidence:\n" + masked, "strategy") or ""
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        rules = json.loads(m.group(0)).get("rules", [])[:5]
    except Exception:
        return "AI-er proposal bujhte parini, pore abar `improve` chalao."
    added = []
    for r in rules:
        rule = str(r.get("rule", "")).strip()[:200]
        if len(rule) < 8 or re.search(r"\b(publish|auto.?send|spend|pay|skip (approval|permission))\b", rule, re.I):
            continue
        if db.q("SELECT 1 FROM improve_props WHERE rule=?", (rule,), one=True):
            continue
        i = db.x("INSERT INTO improve_props(rule,why,evidence,ts) VALUES(?,?,?,?)", (rule, str(r.get("why", ""))[:200], str(r.get("evidence", ""))[:200], time.time()))
        added.append((i, rule, r.get("why", "")))
    if not added:
        return "Notun kono rule proposal nai (ager gulor moto-i)."
    return (f"🧠 {len(ev)} ta bhul/durbol jayga dekhe {len(added)} ta notun rule propose korchhi:\n" +
            "\n".join(f"#{i} {rule}\n    keno: {why}" for i, rule, why in added) +
            "\n\nRakhte: `improve ok <#>` · bad: `improve no <#>` (tumi approve na korle kichu bodlabe na)")


def listing():
    ensure()
    rows = db.q("SELECT * FROM improve_props ORDER BY status='pending' DESC, id DESC LIMIT 20")
    if not rows:
        return "Kono proposal nai. `improve` chalao."
    icon = {"pending": "⏳", "approved": "✅", "rejected": "✕"}
    return "🧠 Rule proposal:\n" + "\n".join(f"{icon.get(r['status'], '?')} #{r['id']} {r['rule']}" for r in rows)


def decide(pid, ok):
    ensure()
    r = db.q("SELECT * FROM improve_props WHERE id=?", (pid,), one=True)
    if not r:
        return f"#{pid} nai."
    if r["status"] != "pending":
        return f"#{pid} age-i {r['status']}."
    db.x("UPDATE improve_props SET status=? WHERE id=?", ("approved" if ok else "rejected", pid))
    if ok:
        db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(0,'rule',?,?)", ("Rule: " + r["rule"], time.time()))
        return f"✅ Rule rakhlam: {r['rule']}\n(Memory-te ache; muchte chaile bam-er Memory panel theke ✕)"
    return f"✕ #{pid} bad dilam."


def detect(text):
    if re.match(r"^\s*(improve|self improve|nije shikho|bhul theke shikho)\s*$", text, re.I):
        return ("improve_run",)
    if re.match(r"^\s*improve list\s*$", text, re.I):
        return ("improve_list",)
    m = re.match(r"^\s*improve\s+(ok|yes|no|na)\s+#?(\d+)\s*$", text, re.I)
    if m:
        return ("improve_ok" if m.group(1).lower() in ("ok", "yes") else "improve_no", int(m.group(2)))
    return None
