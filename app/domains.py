"""Fleet Watch — one daily look at everything that can silently expire or break (DreamLance IT, Noman).

 domain add <domain> [YYYY-MM-DD]   track a domain (expiry date from RDAP if it supports it, else the date you give)
 domain remove <domain>             stop tracking
 domains                            list with days left (🔴 <7 · 🟠 <30 · 🟡 <60 · 🟢)
 domain check                       refresh dates + alert on the ones about to expire
 fleet watch                        site health (HTTP/SSL/updates, `fleet health`) + domain expiry, in one report
 routine on fleetwatch              runs `fleet watch` every morning 08:00 and pushes only problems to phone / Telegram

Alerts fire when a domain crosses 30 / 14 / 7 / 3 days (and once it has expired), not every day. Read-only: nothing is renewed or paid by DreamOS —
renewal is always Noman's action at the registrar.
"""
import datetime as dt
import re
import time

from . import db

WARN_AT = (30, 14, 7, 3, 0)
DOM_RX = re.compile(r"^(?:https?://)?([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+)(?:/.*)?$", re.I)


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS domains(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, domain TEXT, expires TEXT DEFAULT '', "
         "source TEXT DEFAULT '', last_check REAL DEFAULT 0, last_warn INTEGER DEFAULT 9999, UNIQUE(ws_id, domain))")


def norm_domain(s):
    m = DOM_RX.match((s or "").strip().lower())
    if not m:
        return ""
    d = m.group(1)
    return d[4:] if d.startswith("www.") else d


def parse_date(s):
    """'2027-03-01' / '01-03-2027' / '1 Mar 2027' / 'Mar 1, 2027' -> 'YYYY-MM-DD' or ''."""
    s = (s or "").strip()
    for f in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return dt.datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass
    return ""


def days_left(expires, today=None):
    try:
        return (dt.date.fromisoformat(expires) - (today or dt.date.today())).days
    except Exception:
        return None


def _default_rdap(domain):
    import httpx
    r = httpx.get(f"https://rdap.org/domain/{domain}", timeout=15, follow_redirects=True, headers={"User-Agent": "DreamOS-Fleet/1.0"})
    r.raise_for_status()
    return r.json()


def rdap_expiry(domain, rdap=None):
    """-> 'YYYY-MM-DD' from RDAP, or '' when the registry does not offer it (many ccTLDs, .bd included)."""
    try:
        j = (rdap or _default_rdap)(domain)
    except Exception:
        return ""
    for ev in (j or {}).get("events", []) or []:
        if str(ev.get("eventAction", "")).lower() in ("expiration", "expiry"):
            return str(ev.get("eventDate", ""))[:10]
    return ""


def add(ws_id, domain, date="", rdap=None):
    ensure()
    d = norm_domain(domain)
    if not d:
        return "Domain-er naam thik na. Jemon: `domain add example.com 2027-03-01`"
    exp, src = parse_date(date) if date else "", "manual"
    if date and not exp:
        return f"Tarikh bujhi ni ('{date}'). Format: 2027-03-01 ba 01-03-2027."
    if not exp:
        exp, src = rdap_expiry(d, rdap), "rdap"
    db.x("INSERT INTO domains(ws_id,domain,expires,source,last_check,last_warn) VALUES(?,?,?,?,?,9999) "
         "ON CONFLICT(ws_id,domain) DO UPDATE SET expires=excluded.expires, source=excluded.source, last_check=excluded.last_check, last_warn=9999",
         (ws_id, d, exp, src, time.time()))
    if not exp:
        return (f"✅ {d} track-e rakhlam, kintu registry theke expiry date pai ni (ei TLD RDAP dey na). "
                f"Registrar-er panel theke dekhe: `domain add {d} 2027-03-01`.")
    n = days_left(exp)
    return f"✅ {d} — expiry {exp} ({n} din baki){'' if src == 'manual' else ' [auto]'}."


def remove(ws_id, domain):
    ensure()
    d = norm_domain(domain)
    n = db.q("SELECT COUNT(*) n FROM domains WHERE ws_id=? AND domain=?", (ws_id, d), one=True)["n"]
    db.x("DELETE FROM domains WHERE ws_id=? AND domain=?", (ws_id, d))
    return f"🗑 {d} track bondho." if n else f"{d} track kora chhilo na."


def icon(n):
    return "⚪" if n is None else "🔴" if n < 7 else "🟠" if n < 30 else "🟡" if n < 60 else "🟢"


def listing(ws_id, today=None):
    ensure()
    rows = db.q("SELECT * FROM domains WHERE ws_id=?", (ws_id,))
    if not rows:
        return "Kono domain track kora nei. `domain add example.com 2027-03-01`."
    rows.sort(key=lambda r: (days_left(r["expires"], today) is None, days_left(r["expires"], today) or 0))
    out = [f"🌐 Domains ({len(rows)}):"]
    for r in rows:
        n = days_left(r["expires"], today)
        out.append(f"{icon(n)} {r['domain']} — " + (f"{r['expires']} ({n} din)" if n is not None else "expiry jana nai (`domain add` diye date dao)"))
    return "\n".join(out)


def _bucket(n):
    """The smallest warning threshold this many days have crossed (None = still safe)."""
    hit = [w for w in WARN_AT if n <= w]
    return min(hit) if hit else None


def check(ws_id, rdap=None, today=None):
    """Refresh auto dates and work out which domains need a NEW warning. -> (lines, alerts)."""
    ensure()
    lines, alerts = [], []
    for r in db.q("SELECT * FROM domains WHERE ws_id=?", (ws_id,)):
        exp = r["expires"]
        if r["source"] == "rdap":
            new = rdap_expiry(r["domain"], rdap)
            if new and new != exp:
                exp = new
                db.x("UPDATE domains SET expires=?, last_check=?, last_warn=9999 WHERE id=?", (exp, time.time(), r["id"]))
                r["last_warn"] = 9999
        n = days_left(exp, today)
        if n is None:
            continue
        b = _bucket(n)
        text = f"{icon(n)} {r['domain']} — " + (f"{n} din baki ({exp})" if n >= 0 else f"EXPIRE hoye geche ({exp})!")
        lines.append(text)
        if b is not None and b < int(r["last_warn"] if r["last_warn"] is not None else 9999):
            alerts.append(text)
            db.x("UPDATE domains SET last_warn=? WHERE id=?", (b, r["id"]))
    return lines, alerts


def run_check(ctx, rdap=None):
    lines, alerts = check(ctx.ws_id, rdap)
    if not lines:
        return listing(ctx.ws_id)
    if alerts and getattr(ctx, "unattended", False):
        try:
            from .agent import notify
            notify("🌐 Domain expire hobe", "\n".join(alerts[:8]))
        except Exception:
            pass
    head = "🌐 Domain check:\n" + "\n".join(lines)
    return head + (f"\n\n⚠️ Notun warning: {len(alerts)} ta — renew korte registrar-e jao (DreamOS nijer theke renew kore na)." if alerts else "")


def watch(ctx, fetch=None, ssl_fn=None, t_for=None, rdap=None):
    """Sites + domains in one report. Problems first."""
    from . import wpbulk
    sites = wpbulk.health(ctx, fetch, ssl_fn, t_for)
    ensure()
    doms = ""
    if db.q("SELECT 1 FROM domains WHERE ws_id=? LIMIT 1", (ctx.ws_id,), one=True):
        doms = "\n\n" + run_check(ctx, rdap)
    else:
        hosts = sorted({wpbulk._host(s["url"]) for s in wpbulk.all_sites() if s.get("url")})
        if hosts:
            doms = "\n\n🌐 Domain expiry track hoy na — ekta ekta kore dao: " + ", ".join(f"`domain add {h}`" for h in hosts[:6])
    return sites + doms


def detect(text):
    t = (text or "").strip()
    m = re.match(r"^domain\s+add\s+(\S+)(?:\s+(.+?))?\s*$", t, re.I)
    if m:
        return ("domain_add", m.group(1), (m.group(2) or "").strip())
    m = re.match(r"^domain\s+(?:remove|rm|delete|del)\s+(\S+)\s*$", t, re.I)
    if m:
        return ("domain_rm", m.group(1))
    if re.match(r"^domains?(?:\s+list)?\s*$", t, re.I):
        return ("domain_list",)
    if re.match(r"^domains?\s+check\s*$", t, re.I):
        return ("domain_check",)
    if re.match(r"^fleet\s+watch\s*$", t, re.I):
        return ("fleet_watch",)
    return None
