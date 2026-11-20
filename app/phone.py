"""Phone dashboard data — one small JSON for the `/m` page (big buttons, works on a phone). Read-only: counts and one-line facts DreamOS
already stores; commands and approvals go through the normal chat / permission endpoints, so the same rules apply as on the PC."""
import json
import time

from . import db

QUICK = [("📊 Dashboard", "dashboard"), ("🗞️ Digest", "digest"), ("🚦 Fleet health", "fleet health"), ("🔎 Anomalies", "anomalies"),
         ("🔑 Renewals", "renewals"), ("🧾 Invoices", "invoices"), ("📈 Rank check", "rank check"), ("📋 Queue", "q"),
         ("🧬 Baseline all", "baseline check all"), ("🛡️ Site Guard", "siteguard"),
         ("🌐 Fleet watch", "fleet watch"), ("📞 Lead follow-up", "leads due"), ("📊 Ads watch", "ads watch"), ("💾 Backup", "backup now"), ("🤫 Chup", "chup thako"), ("🔊 Kotha bole", "kotha bolo")]


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def _money(ws_id):
    def f():
        from . import clients
        clients.ensure()
        today = time.strftime("%Y-%m-%d")
        rows = db.q("SELECT i.amount, i.currency, i.due FROM invoices i JOIN clients c ON c.id=i.client_id WHERE c.ws_id IN (?,0) AND i.status='unpaid'", (ws_id,))
        by = {}
        for r in rows:
            by[r["currency"]] = by.get(r["currency"], 0) + float(r["amount"])
        return {"unpaid_n": len(rows), "overdue_n": sum(1 for r in rows if r["due"] and r["due"] < today),
                "unpaid": {k: round(v) for k, v in by.items()}}
    return _safe(f, {"unpaid_n": 0, "overdue_n": 0, "unpaid": {}})


def data(ws_id=1, waiting=()):
    from . import dashboard
    d = _safe(lambda: dashboard.data(ws_id), {}) or {}
    queue = sum(p.get("pending", 0) for p in d.get("projects", []))
    biz = d.get("biz") or {}
    return {
        "ts": int(time.time()),
        "cards": [
            {"k": "queue", "icon": "📋", "label": "Queue", "value": queue, "cmd": "q"},
            {"k": "leads", "icon": "👥", "label": "Leads", "value": biz.get("leads", 0), "sub": f"{biz.get('leads_won', 0)} won", "cmd": "lead score"},
            {"k": "licences", "icon": "🔑", "label": "Licence", "value": biz.get("licences", 0), "cmd": "renewals"},
            {"k": "cost", "icon": "💰", "label": "AI khoroch aj", "value": ("$" + str(d.get("cost_today"))) if d.get("cost_today") is not None else "—", "sub": f"7 din ${d.get('cost7')}" if d.get("cost7") is not None else "", "cmd": "cost"},
            {"k": "pc", "icon": "🩺", "label": "PC health", "value": (str(d["pc_health"]) + "/100") if d.get("pc_health") is not None else "—", "cmd": "pc doctor"},
            {"k": "sites", "icon": "🌐", "label": "Sites", "value": len(d.get("wp_sites", [])) + len(d.get("guard_sites", [])), "cmd": "fleet health"},
        ],
        "money": _money(ws_id),
        "waiting": [{"id": w.get("id"), "label": (w.get("pending") or {}).get("label", ""), "why": ((w.get("pending") or {}).get("why") or "")[:200],
                     "risk": (w.get("pending") or {}).get("risk", ""), "once_only": bool((w.get("pending") or {}).get("once_only")), "text": (w.get("text") or "")[:80]}
                    for w in waiting],
        "projects": [{"id": p["id"], "name": p["name"], "pending": p.get("pending", 0), "last": p.get("last", "")} for p in d.get("projects", [])[:12]],
        "quick": [{"label": a, "cmd": b} for a, b in QUICK],
    }
