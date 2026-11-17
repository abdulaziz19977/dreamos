"""Model bandit routing — DreamOS learns, per kind of task, which connected model gets the job done at the lowest cost.

Every outcome is a data point: the agent's own quality gate pass/fail, 👍/👎 feedback, and a model failing over to another. For each
(task, model) we keep Beta(wins, losses) plus the average cost per call. To choose, Thompson sampling draws a plausible success rate
for each candidate and subtracts a small cost penalty, so a cheap model that keeps passing the gate gradually takes over, while an
expensive one is used only where it really pays off — and an under-tested model still gets a fair try now and then.

Safety rails: the preference order is the PRIOR (it dominates until real data says otherwise), the 'action' task type is never
bandit-routed, a model that is busy/unavailable is never picked (the router filters first), and `bandit off` restores the fixed order.
Commands: `bandit` (what it learned), `bandit off|on`, `bandit reset`."""
import random
import re

from . import db

NEVER = {"action"}
PRIOR_STRENGTH = 3.0


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS bandit(task TEXT, provider TEXT, wins REAL DEFAULT 0, losses REAL DEFAULT 0, cost_sum REAL DEFAULT 0, n INTEGER DEFAULT 0, "
         "PRIMARY KEY(task, provider))")


def enabled():
    return (db.get_setting("bandit_routing") or "on") == "on"


def record(task, provider, success, cost=0.0, weight=1.0):
    """success: True/False for a quality outcome, or None when only the cost of a call is being logged."""
    if not task or not provider:
        return
    ensure()
    db.x("INSERT OR IGNORE INTO bandit(task, provider) VALUES(?,?)", (task, provider))
    if success is True:
        db.x("UPDATE bandit SET wins=wins+? WHERE task=? AND provider=?", (weight, task, provider))
    elif success is False:
        db.x("UPDATE bandit SET losses=losses+? WHERE task=? AND provider=?", (weight, task, provider))
    if cost:
        db.x("UPDATE bandit SET cost_sum=cost_sum+?, n=n+1 WHERE task=? AND provider=?", (float(cost), task, provider))


def stats(task):
    ensure()
    return {r["provider"]: r for r in db.q("SELECT * FROM bandit WHERE task=?", (task,))}


def _cost_norm(st, cands):
    """Average cost per call mapped to 0..1 among the candidates (unknown cost = middle)."""
    avg = {}
    for p in cands:
        r = st.get(p)
        avg[p] = (r["cost_sum"] / r["n"]) if r and r["n"] else None
    known = [v for v in avg.values() if v is not None]
    if len(known) < 2 or max(known) == min(known):
        return {p: 0.5 for p in cands}
    lo, hi = min(known), max(known)
    return {p: (0.5 if avg[p] is None else (avg[p] - lo) / (hi - lo)) for p in cands}


def _weight():
    try:
        return max(0.0, min(float(db.get_setting("bandit_cost_weight") or 0.25), 1.0))
    except ValueError:
        return 0.25


def pick(task, cands, rng=None):
    """cands is already ordered by preference (best first). Returns the chosen provider."""
    if not cands:
        return None
    if len(cands) == 1 or task in NEVER or not enabled():
        return cands[0]
    rng = rng or random
    st = stats(task)
    cn = _cost_norm(st, cands)
    lam = _weight()
    best, best_u = cands[0], -1e9
    for i, p in enumerate(cands):
        r = st.get(p) or {"wins": 0.0, "losses": 0.0}
        prior_w = PRIOR_STRENGTH * (len(cands) - i) / len(cands)       # first choice gets the strongest prior
        prior_l = PRIOR_STRENGTH - prior_w
        a = 1.0 + prior_w + r["wins"]
        b = 1.0 + prior_l + r["losses"]
        u = rng.betavariate(a, b) - lam * cn[p]
        if u > best_u:
            best, best_u = p, u
    return best


def report(task=None):
    ensure()
    rows = db.q("SELECT * FROM bandit ORDER BY task, wins DESC") if not task else db.q("SELECT * FROM bandit WHERE task=?", (task,))
    if not rows:
        return "🎰 Bandit routing ekhono kichu shikhe ni — kaj korle (quality gate, 👍/👎) nijei shikhbe."
    out = [f"🎰 Model routing — {'chalu' if enabled() else 'bondho'} (cost weight {_weight():g})"]
    cur = None
    for r in rows:
        if r["task"] != cur:
            cur = r["task"]
            out.append(f"\n{cur}:")
        tot = r["wins"] + r["losses"]
        rate = f"{100 * r['wins'] / tot:.0f}% pass ({int(tot)} baar)" if tot else "ekhono outcome nei"
        c = f", ~${r['cost_sum'] / r['n']:.4f}/call" if r["n"] else ""
        out.append(f"  • {r['provider']}: {rate}{c}")
    return "\n".join(out) + "\n\n`bandit off` dile fixed order-e fire jabe · `bandit reset` dile shob bhule jabe."


def reset():
    ensure()
    db.x("DELETE FROM bandit")
    return "Bandit-er shob shikha muchechi."


def detect(text):
    m = re.match(r"^\s*bandit(?:\s+(on|off|reset|stats))?\s*$", text, re.I)
    if m:
        return ("bandit", (m.group(1) or "stats").lower())
    return None
