"""Project dashboard — one overview of everything DreamLance IT is running: projects (workspaces), the sites DreamOS watches /
manages (Site Guard + WordPress), the autonomous queue, recent agent work, and the computer's health. Read-only; it only reads what
DreamOS already stores."""
import time

from . import db


def data(ws_id=None):
    d = {}
    wss = db.q("SELECT id, name, kind, client, folder FROM workspaces ORDER BY id")
    rows = []
    for w in wss:
        last = db.q("SELECT text, status, ts FROM runs WHERE ws_id=? ORDER BY ts DESC LIMIT 1", (w["id"],), one=True)
        cnt = db.q("SELECT COUNT(*) c FROM runs WHERE ws_id=?", (w["id"],), one=True)["c"]
        pend = db.q("SELECT COUNT(*) c FROM agent_queue WHERE ws_id=? AND status='pending'", (w["id"],), one=True) if _has_queue() else {"c": 0}
        rows.append({"id": w["id"], "name": w["name"], "kind": w.get("kind") or "own", "client": w.get("client"),
                     "folder": w.get("folder"), "runs": cnt, "pending": pend["c"],
                     "last": (last["text"][:60] if last else ""), "last_status": (last["status"] if last else ""),
                     "last_ts": (last["ts"] if last else 0)})
    d["projects"] = rows
    try:
        from . import siteguard
        d["guard_sites"] = [{"name": s["name"], "url": (s.get("urls") or [s.get("host")])[0]} for s in siteguard.sites()]
    except Exception:
        d["guard_sites"] = []
    try:
        from . import wpagent
        d["wp_sites"] = [{"name": s["name"], "url": s["url"]} for s in wpagent._sites()]
    except Exception:
        d["wp_sites"] = []
    try:
        from . import pcdoctor
        h = pcdoctor.history()
        d["pc_health"] = h[-1]["score"] if h else None
    except Exception:
        d["pc_health"] = None
    try:
        from . import cost
        c = cost.summary()
        d["cost7"] = round(c["total"]["cost"], 2)
        d["cost_today"] = round(c["today"]["cost"], 3)
    except Exception:
        d["cost7"] = d["cost_today"] = None
    try:
        from . import trackers
        d["biz"] = trackers.counts(ws_id or (rows[0]["id"] if rows else 1))
    except Exception:
        d["biz"] = {}
    d["generated"] = int(time.time())
    return d


def _has_queue():
    try:
        return bool(db.q("SELECT name FROM sqlite_master WHERE type='table' AND name='agent_queue'", one=True))
    except Exception:
        return False


def text(ws_id=None):
    d = data(ws_id)
    lines = ["📊 DreamLance IT — dashboard"]
    pj = d["projects"]
    own = [p for p in pj if p["kind"] != "client"]
    cli = [p for p in pj if p["kind"] == "client"]
    lines.append(f"\n🗂 Project: {len(pj)} ({len(own)} nijer, {len(cli)} client)")
    for p in pj[:20]:
        when = time.strftime("%d %b", time.localtime(p["last_ts"])) if p["last_ts"] else "—"
        tag = f" · {p['pending']} queue" if p["pending"] else ""
        cl = f" [client: {p['client']}]" if p.get("client") else ""
        lines.append(f"  • {p['name']}{cl} — {p['runs']} run, shesh {when}{tag}")
    if d["wp_sites"]:
        lines.append(f"\n🌐 WordPress: " + ", ".join(s["name"] for s in d["wp_sites"]))
    if d["guard_sites"]:
        lines.append(f"🛡 Site Guard: " + ", ".join(s["name"] for s in d["guard_sites"]))
    if d["pc_health"] is not None:
        lines.append(f"🩺 PC health: {d['pc_health']}/100")
    if d.get("cost7") is not None:
        lines.append(f"💰 Khoroch: aj ${d.get('cost_today', 0)} · shesh 7 din ${d['cost7']}")
    b = d.get("biz") or {}
    if any(b.values()):
        lines.append(f"🔑 Licence: {b.get('licences', 0)} · 👥 Lead: {b.get('leads', 0)} ({b.get('leads_won', 0)} won)")
    tot_pending = sum(p["pending"] for p in pj)
    if tot_pending:
        lines.append(f"\n📋 Queue-te {tot_pending} ta pending kaj (`q run` diye koro)")
    lines.append("\n[[details]]\nEta read-only overview — DreamOS ja track kore ta ek jaygay. Control center → Dashboard-eo ache.")
    return "\n".join(lines)


def detect(text_):
    import re
    if re.match(r"^\s*(dashboard|overview|project\s*dashboard|shob\s*project|project\s*gula|status\s*board)\s*$", text_, re.I):
        return ("dashboard",)
    return None
