"""Cost / usage dashboard — how many tokens and how much money each model used, today / last 7 days / by model. Reads the usage
table DreamOS already writes on every AI call. Read-only."""
import time

from . import db


def summary(ws_id=None, days=7):
    since = time.time() - days * 86400
    day0 = time.time() - 86400
    rows = db.q("SELECT model, in_tok, out_tok, cost, ts FROM usage WHERE ts>?", (since,))
    tot = {"in": 0, "out": 0, "cost": 0.0, "calls": 0}
    today = {"cost": 0.0, "calls": 0}
    by_model = {}
    for r in rows:
        tot["in"] += r["in_tok"] or 0
        tot["out"] += r["out_tok"] or 0
        tot["cost"] += r["cost"] or 0
        tot["calls"] += 1
        m = (r["model"] or "?")[:40]
        bm = by_model.setdefault(m, {"cost": 0.0, "calls": 0, "in": 0, "out": 0})
        bm["cost"] += r["cost"] or 0
        bm["calls"] += 1
        bm["in"] += r["in_tok"] or 0
        bm["out"] += r["out_tok"] or 0
        if r["ts"] >= day0:
            today["cost"] += r["cost"] or 0
            today["calls"] += 1
    return {"days": days, "total": tot, "today": today,
            "by_model": sorted(by_model.items(), key=lambda x: -x[1]["cost"])}


def text(ws_id=None):
    d = summary(ws_id)
    t, td = d["total"], d["today"]
    lines = [f"💰 Khoroch (shesh {d['days']} din):",
             f"Total: ${t['cost']:.2f} · {t['calls']} AI call · {(t['in'] + t['out']) // 1000}K token",
             f"Aj: ${td['cost']:.3f} · {td['calls']} call"]
    if d["by_model"]:
        lines.append("\nModel onujayi:")
        for m, b in d["by_model"][:8]:
            lines.append(f"  • {m}: ${b['cost']:.3f} ({b['calls']} call, {(b['in'] + b['out']) // 1000}K tok)")
    cap = db.get_setting("strong_budget", "")
    if cap:
        lines.append(f"\nStrong-model budget cap: ${cap}")
    lines.append("\n[[details]]\nUsage DreamOS protita AI call-e likhe rakhe. Cheap model use korte: Control center → Cloud AI / saver brain (`quality_mode`).")
    return "\n".join(lines)


def detect(text_):
    import re
    if re.match(r"^\s*(cost|khoroch|usage|koto khoroch|token usage|bill)\s*$", text_, re.I):
        return ("cost",)
    m = re.match(r"^\s*policy\s+([\w.]+)\s+(auto|ask|chalu|bondho)\s*$", text_, re.I)
    if m:
        return ("policy_set", m.group(1), "auto" if m.group(2).lower() in ("auto", "chalu") else "ask")
    if re.match(r"^\s*(policy|policies|approval policy|permission policy)\s*$", text_, re.I):
        return ("policy_list",)
    return None
