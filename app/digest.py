"""Weekly business digest for DreamLance IT (Noman) — one short Banglish page of how the week went: money to chase, leads, licences,
projects/deadlines, SEO rank moves, competitor changes, the overnight queue, and what needs Noman next. Every section is pulled
defensively, so a missing module/table never breaks the digest. Read-only. `digest` shows it now; `routine on digest` sends it every
Sunday evening (Telegram / notification)."""
import re
import time

from . import db


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def _money(ws_id):
    from . import clients
    lines = _safe(clients.attention, []) or []
    unpaid = _safe(lambda: db.q("SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM invoices WHERE status='unpaid'", (), one=True))
    out = []
    if unpaid and unpaid["n"]:
        out.append(f"• {unpaid['n']} ta invoice unpaid (mot ~{unpaid['s']:g})")
    return out + lines


def _sales(ws_id):
    from . import trackers
    c = _safe(lambda: trackers.counts(ws_id)) or {}
    out = []
    if c.get("leads"):
        out.append(f"• Leads: {c['leads']} ta ({c.get('leads_won', 0)} won)")
    if c.get("licences"):
        out.append(f"• Licence/sale record: {c['licences']} ta")
    week_ago = time.time() - 7 * 86400
    new = _safe(lambda: db.q("SELECT COUNT(*) n FROM records WHERE ws_id=? AND kind='lead' AND ts>?", (ws_id, week_ago), one=True))
    if new and new["n"]:
        out.append(f"• Ei shoptah-e notun lead: {new['n']}")
    return out


def _seo(ws_id):
    rows = _safe(lambda: db.q("SELECT site, keyword FROM rank_kw WHERE ws_id=?", (ws_id,)), []) or []
    out = []
    for r in rows[:8]:
        h = _safe(lambda r=r: db.q("SELECT pos FROM rank_hist WHERE ws_id=? AND site=? AND keyword=? AND pos>0 ORDER BY id DESC LIMIT 2",
                                   (ws_id, r["site"], r["keyword"])), []) or []
        if len(h) == 2 and h[0]["pos"] != h[1]["pos"]:
            a = "🔼" if h[0]["pos"] < h[1]["pos"] else "🔽"
            out.append(f"• {r['site']} \"{r['keyword']}\": #{h[1]['pos']} → #{h[0]['pos']} {a}")
        elif h:
            out.append(f"• {r['site']} \"{r['keyword']}\": #{h[0]['pos']}")
    return out


def _competitors(ws_id):
    week_ago = time.time() - 7 * 86400
    rows = _safe(lambda: db.q("SELECT url, change FROM pagewatch_hist WHERE ws_id=? AND ts>? ORDER BY id DESC LIMIT 6", (ws_id, week_ago)), []) or []
    return [f"• {r['url']}: {r['change'][:90]}" for r in rows]


def _queue(ws_id):
    n = _safe(lambda: db.q("SELECT COUNT(*) n FROM agent_queue WHERE ws_id=? AND status='pending'", (ws_id,), one=True))
    return [f"• Queue-e {n['n']} ta kaj pending (`q run`)"] if n and n["n"] else []


def _insights(ws_id):
    from . import insights
    return insights.digest_lines(ws_id)


def build(ws_id):
    sections = [("💰 Taka", _money(ws_id)), ("🎯 Sales / lead", _sales(ws_id)), ("📈 SEO rank", _seo(ws_id)),
                ("👁 Competitor change", _competitors(ws_id)), ("🌙 Queue", _queue(ws_id)), ("🔎 Ojanabhabik / renewal", _safe(lambda: _insights(ws_id), []) or [])]
    parts, todo = [], []
    for title, lines in sections:
        if lines:
            parts.append(f"{title}\n" + "\n".join(lines))
    if any("Overdue" in l or "unpaid" in l for _, ls in sections for l in ls):
        todo.append("Overdue/unpaid invoice-er client-ke follow-up")
    if any("pending" in l for l in _queue(ws_id)):
        todo.append("Queue-r pending kaj chalano")
    if any("🔽" in l for l in _seo(ws_id)):
        todo.append("Je keyword-er rank poreche oi page-er SEO dekha")
    head = f"📊 DreamLance IT — shoptaher digest ({time.strftime('%d %b %Y')})\n"
    if not parts:
        return head + "\nEkhono digest-er moto data nei — lead/invoice/rank/nojor add korle ekhane dekhabe. (`help` dekho)"
    body = "\n\n".join(parts)
    if todo:
        body += "\n\n✅ Ei shoptah-e korar:\n" + "\n".join(f"{i+1}. {t}" for i, t in enumerate(todo))
    return head + "\n" + body


def run(ctx, llm=None, push=False):
    ws_id = getattr(ctx, "ws_id", 0)
    text = build(ws_id)
    if push:
        try:
            from . import agent
            agent.notify("📊 Shoptaher digest", text[:900])
        except Exception:
            pass
    return text


def detect(text):
    if re.match(r"^\s*(?:digest|weekly digest|shoptaher hishab digest|weekly report)\s*$", text, re.I):
        return ("digest",)
    return None
