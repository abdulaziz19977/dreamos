"""Ads anomaly alert — watches the daily numbers of your Meta (and manually entered Google) ad accounts and warns when something looks wrong.

  ads watch [act_123]    pull the last 7 days from Meta (needs the Meta token) and from Google Ads accounts (gads_1234567890, via the google_ads
                         connector) -> save daily numbers -> check -> alert   (routine `adswatch`, daily 10:00)
                         give a Google account to a client with `ad: gads_123-456-7890`, or `ads add gads_1234567890 <spend> <click> <result>`
  ads add <account> <spend> <clicks> <results> [YYYY-MM-DD]     type one day yourself (Google Ads, or when no token) — also: ads add <client> …
  ads check [account]    check the saved numbers now (no network)
  ads history [account]  last 10 days

Alerts (never changes or pauses anything — you decide):
  • spend but ZERO results for 2 days after days that had results      • spend jumped to 2x+ of the 7-day average
  • cost per result 2x+ higher than usual                               • clicks/results fell by half+ (needs 4 days of history)
  • statistical outliers on spend / results / cost-per-result (EWMA, needs 7+ days)
Numbers are saved per ad account so the monthly client PDF can use them too.
"""
import datetime as dt
import re
import time

from . import algos, db

BD = dt.timezone(dt.timedelta(hours=6))


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS ad_daily(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, account TEXT, day TEXT, spend REAL DEFAULT 0, "
         "clicks REAL DEFAULT 0, impressions REAL DEFAULT 0, conversions REAL DEFAULT 0, src TEXT DEFAULT 'manual', ts REAL, UNIQUE(ws_id, account, day))")


def _acct(a):
    """Meta: act_123… · Google Ads: gads_1234567890 (customer id, dashes allowed: 123-456-7890)."""
    a = (a or "").strip()
    g = re.fullmatch(r"(?:gads[_:\s-]*)?(\d{3}-\d{3}-\d{4})", a, re.I) or re.fullmatch(r"gads[_:\s-]*(\d{10})", a, re.I)
    if g:
        return "gads_" + g.group(1).replace("-", "")
    return "act_" + a.replace("act_", "") if re.fullmatch(r"(?:act_)?\d{5,}", a) else a


def is_google(account):
    return str(account).startswith("gads_")


def save(ws_id, account, day, spend, clicks=0, conversions=0, impressions=0, src="manual"):
    ensure()
    db.x("INSERT INTO ad_daily(ws_id,account,day,spend,clicks,impressions,conversions,src,ts) VALUES(?,?,?,?,?,?,?,?,?) "
         "ON CONFLICT(ws_id,account,day) DO UPDATE SET spend=excluded.spend, clicks=excluded.clicks, impressions=excluded.impressions, "
         "conversions=excluded.conversions, src=excluded.src, ts=excluded.ts",
         (int(ws_id), _acct(account), day, float(spend), float(clicks), float(impressions), float(conversions), src, time.time()))


def series(ws_id, account, days=45):
    ensure()
    return db.q("SELECT * FROM ad_daily WHERE ws_id=? AND account=? ORDER BY day DESC LIMIT ?", (int(ws_id), _acct(account), days))[::-1]


def month_totals(ws_id, account, a_ts, b_ts):
    a, b = dt.datetime.fromtimestamp(a_ts, BD).strftime("%Y-%m-%d"), dt.datetime.fromtimestamp(b_ts, BD).strftime("%Y-%m-%d")
    ensure()
    rows = db.q("SELECT * FROM ad_daily WHERE ws_id=? AND account=? AND day>=? AND day<?", (int(ws_id), _acct(account), a, b))
    return {"days": len(rows), "spend": sum(r["spend"] for r in rows), "clicks": sum(r["clicks"] for r in rows), "conversions": sum(r["conversions"] for r in rows)}


def _cpr(r):
    return r["spend"] / r["conversions"] if r["conversions"] else None


def analyze(rows):
    """rows oldest->newest daily dicts. -> list of alert strings for the LATEST day(s)."""
    out = []
    if len(rows) < 3:
        return out
    last, prev = rows[-1], rows[:-1]
    base = prev[-7:]
    avg_sp = sum(r["spend"] for r in base) / len(base)
    avg_cv = sum(r["conversions"] for r in base) / len(base)
    avg_ck = sum(r["clicks"] for r in base) / len(base)
    day = last["day"]
    had_results = sum(r["conversions"] for r in prev[-7:-1]) > 0 or avg_cv >= 0.5
    if last["spend"] > 0 and last["conversions"] == 0 and rows[-2]["spend"] > 0 and rows[-2]["conversions"] == 0 and had_results:
        out.append(f"🚨 {rows[-2]['day']} ar {day}: khoroch hoyeche ({rows[-2]['spend'] + last['spend']:,.0f}) kintu 0 result — age normal chilo (gor ~{avg_cv:.1f}/din). Pixel/form/ad disapproved check koro.")
    if avg_sp > 0 and last["spend"] >= 2 * avg_sp and last["spend"] - avg_sp >= 1:
        out.append(f"⚠️ {day}: spend {last['spend']:,.0f} — gorer {last['spend'] / avg_sp:.1f}x (7 diner gor {avg_sp:,.0f}). Budget/bid thik ache ki?")
    cprs = [c for c in (_cpr(r) for r in base) if c]
    cl = _cpr(last)
    if cprs and cl and cl >= 2 * (sum(cprs) / len(cprs)):
        out.append(f"⚠️ {day}: cost per result {cl:,.1f} — normal-er {cl / (sum(cprs) / len(cprs)):.1f}x (gor {sum(cprs) / len(cprs):,.1f}).")
    if len(prev) >= 3 and avg_ck >= 10 and last["clicks"] <= 0.5 * avg_ck:
        out.append(f"⚠️ {day}: click {last['clicks']:,.0f} — gorer ordhek-er kom (gor {avg_ck:,.0f}).")
    if len(prev) >= 3 and avg_cv >= 2 and last["conversions"] <= 0.5 * avg_cv and last["conversions"] > 0:
        out.append(f"⚠️ {day}: result {last['conversions']:,.0f} — gorer ordhek-er kom (gor {avg_cv:.1f}).")
    if len(rows) >= 8 and not out:                       # statistical outlier on the latest day only
        for name, vals in (("spend", [r["spend"] for r in rows]), ("result", [r["conversions"] for r in rows]),
                           ("cost/result", [c or 0 for c in (_cpr(r) for r in rows)])):
            for i, x, m, z in algos.ewma_anomalies(vals):
                if i == len(vals) - 1 and m > 0:
                    out.append(f"📈 {day}: {name} {x:,.1f} shadharon-er cheye {'beshi' if z > 0 else 'kom'} (normal ~{m:,.1f}).")
    return out


def check(ws_id, account):
    rows = series(ws_id, account)
    if not rows:
        return None, f"{account}: kono daily number nai (`ads add` ba `ads watch`)."
    al = analyze(rows)
    last = rows[-1]
    head = f"{account}: shesh din {last['day']} — spend {last['spend']:,.0f}, click {last['clicks']:,.0f}, result {last['conversions']:,.0f}"
    return al, head


def accounts(ws_id, only=""):
    from . import clients
    clients.ensure()
    names = {}
    for c in db.q("SELECT name, ad_account FROM clients WHERE ws_id IN (?,0) AND ad_account<>''", (ws_id,)):
        names[_acct(c["ad_account"])] = c["name"]
    mine = db.get_setting_ws(ws_id, "meta_ad_account")
    if mine:
        names.setdefault(_acct(mine), "")
    for r in db.q("SELECT DISTINCT account FROM ad_daily WHERE ws_id=?", (int(ws_id),)):
        names.setdefault(r["account"], "")
    if only:
        o = only.lower()
        hit = {a: n for a, n in names.items() if o in a.lower() or (n and o in n.lower())}
        return hit or ({_acct(only): ""} if (re.fullmatch(r"(?:act_)?\d{5,}", only.strip()) or is_google(_acct(only))) else {})
    return names


def pull_meta(ws_id, account, days=7):
    """Daily rows from the Meta Insights API. -> (n_days, error). Written against the public Graph API docs (needs a real token to verify live)."""
    import httpx
    from .tools import meta
    tok = db.get_setting_ws(ws_id, "meta_token")
    if not tok:
        return 0, "Meta token nai (Settings > Integrations)."
    r = httpx.get(f"{meta.GRAPH}/{meta._ver()}/{meta._acct(account)}/insights", timeout=60, params={
        "access_token": tok, "level": "account", "time_increment": 1, "date_preset": "last_7d" if days <= 7 else "last_30d",
        "fields": "spend,impressions,clicks,actions,date_start"})
    if r.status_code >= 400:
        return 0, f"Meta error: {r.text[:200]}"
    n = 0
    for d in r.json().get("data", []):
        acts = {a["action_type"]: float(a["value"]) for a in d.get("actions", []) or []}
        conv = (acts.get("purchase") or acts.get("offsite_conversion.fb_pixel_purchase") or acts.get("lead")
                or acts.get("onsite_conversion.messaging_conversation_started_7d") or 0)
        save(ws_id, account, d["date_start"], d.get("spend", 0) or 0, d.get("clicks", 0) or 0, conv, d.get("impressions", 0) or 0, src="meta")
        n += 1
    return n, ""


def pull_google(ctx, account, days=7):
    """Daily rows from the Google Ads API (searchStream, GAQL) through the 'google_ads' connector (OAuth + developer token). -> (n_days, error).
    Written against the public Google Ads REST docs (needs your connector to verify live)."""
    from .tools import connect, gads
    row = gads.find_preset(ctx.ws_id, "google_ads")
    if not row:
        return 0, "Google Ads connector nai (Control center > Connectors > Google Ads)."
    cid = account.replace("gads_", "")
    q = ("SELECT segments.date, metrics.cost_micros, metrics.clicks, metrics.impressions, metrics.conversions FROM customer "
         f"WHERE segments.date DURING {'LAST_7_DAYS' if days <= 7 else 'LAST_30_DAYS'}")
    r = str(connect.call(ctx, row["name"], "POST", f"/customers/{cid}/googleAds:searchStream", None, {"query": q}))
    if not r.startswith("HTTP 200"):
        return 0, f"Google Ads error: {r[:200]}"
    try:
        import json
        chunks = json.loads(r.split("\n", 1)[1])
    except Exception:
        return 0, "Google Ads response bujhini."
    n = 0
    for ch in chunks if isinstance(chunks, list) else [chunks]:
        for x in ch.get("results", []):
            m, d = x.get("metrics", {}), x.get("segments", {}).get("date")
            if not d:
                continue
            save(ctx.ws_id, account, d, float(m.get("costMicros", 0) or 0) / 1e6, float(m.get("clicks", 0) or 0),
                 float(m.get("conversions", 0) or 0), float(m.get("impressions", 0) or 0), src="google")
            n += 1
    return n, ""


# ------------------------------------------------------------------ commands
RX_ADD = re.compile(r"^\s*ads?\s+add\s*[:\-]?\s*(.+?)\s+(\d[\d,.]*)\s+(\d[\d,.]*)\s+(\d[\d,.]*)(?:\s+(\d{4}-\d{2}-\d{2}))?\s*$", re.I)
RX_CMD = re.compile(r"^\s*ads?\s+(watch|check|alerts?|history)\s*[:\-]?\s*(.*?)\s*$", re.I)


def detect(text):
    t = (text or "").strip()
    if len(t) > 200:
        return None
    m = RX_ADD.match(t)
    if m:
        return ("adwatch_add", m.group(1).strip(), [float(m.group(i).replace(",", "")) for i in (2, 3, 4)], m.group(5) or "")
    m = RX_CMD.match(t)
    if m:
        k = m.group(1).lower()
        return ("adwatch_" + ("check" if k.startswith("alert") else k), m.group(2).strip())
    return None


def run(ctx, it):
    k, ws = it[0], ctx.ws_id
    if k == "adwatch_add":
        accs = accounts(ws, it[1])
        acct = next(iter(accs)) if accs else _acct(it[1])
        day = it[3] or (dt.datetime.now(BD) - dt.timedelta(days=1)).strftime("%Y-%m-%d")
        sp, ck, cv = it[2]
        save(ws, acct, day, sp, ck, cv)
        al, head = check(ws, acct)
        return f"📝 {acct} · {day}: spend {sp:,.0f}, click {ck:,.0f}, result {cv:,.0f} save korlam.\n" + ("\n".join(al) if al else "✅ Kono ojanabhabik poriborton nei (ba aro din-er data lagbe).")
    if k == "adwatch_history":
        accs = accounts(ws, it[1])
        if not accs:
            return "Kono ad account pai ni. `ads add act_123 500 80 6` diye shuru koro."
        out = []
        for a, n in accs.items():
            rows = series(ws, a, 10)
            out.append(f"📊 {n + ' · ' if n else ''}{a}\n" + ("\n".join(f"{r['day']}  spend {r['spend']:,.0f} · click {r['clicks']:,.0f} · result {r['conversions']:,.0f}" for r in rows) or "data nai"))
        return "\n\n".join(out)
    accs = accounts(ws, it[1])
    if not accs:
        return "Ad account pai ni. Client-e `ad: act_123` dao ba Settings-e meta_ad_account, ba `ads add act_123 <spend> <click> <result>`."
    pulled = []
    if k == "adwatch_watch":
        if db.get_setting_ws(ws, "meta_token"):
            if not ctx.need("api.call", "meta-insights", "Meta ads-er daily number porte (shudhu pora, kichu bodlay na)"):
                return "⛔ Meta theke poRar permission pai nai."
            for a in accs:
                if is_google(a):
                    continue
                n, err = pull_meta(ws, a)
                pulled.append(f"{a}: {n} din" if not err else f"{a}: {err}")
        else:
            pulled.append("Meta token nai — Meta account-er jonno shudhu manual (`ads add`) number-er upor check korlam.")
        for a in accs:                                  # Google Ads accounts (gads_…) come through the connector
            if is_google(a):
                n, err = pull_google(ctx, a)
                pulled.append(f"{a}: {n} din (Google)" if not err else f"{a}: {err}")
    alerts, lines = [], []
    for a, n in accs.items():
        al, head = check(ws, a)
        lines.append(("• " if al is None or not al else "🚨 ") + (f"{n} — " if n else "") + head)
        for x in al or []:
            alerts.append(f"[{n or a}] {x}")
    txt = ("🚨 Ads alert:\n" + "\n".join(alerts) + "\n\n" if alerts else "✅ Ads: kono ojanabhabik poriborton nai.\n") + "\n".join(lines)
    if pulled:
        txt += "\n\n" + "\n".join(pulled)
    return txt
