"""Watchers: DreamOS notices problems by itself.
 - Site monitors: HTTP status, response time, a keyword that must be on the page, SSL expiry. 2 failures in a row -> alert
   (push + Telegram) + a ready FIX PLAN (AI) that you can start with one command: `fix <monitor>` (plan -> approve -> work).
 - Meta ads watch: last-7-day spend, CTR, CPC, ROAS per campaign; alert when ROAS < target or spend > cap; suggestions only —
   DreamOS never changes a budget or turns an ad on.
Commands: `monitor add <url> [| keyword: <text>]`, `monitors`, `monitor remove <id>`, `fix <id>`, `ads report [act_123]`."""
import json, re, socket, ssl, time
from datetime import datetime, timezone
from urllib.parse import urlparse
import httpx
from . import db

DDL = """CREATE TABLE IF NOT EXISTS monitors(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, url TEXT, keyword TEXT DEFAULT '', every_min INTEGER DEFAULT 5,
  fails INTEGER DEFAULT 0, last_check REAL DEFAULT 0, last_status TEXT DEFAULT '', last_ms INTEGER DEFAULT 0, ssl_days INTEGER,
  folder TEXT DEFAULT '', plan TEXT DEFAULT '', alerted INTEGER DEFAULT 0)"""

FIX_SYS = ("A website monitor failed. From the facts, write a short diagnosis + fix plan (5 steps max) for a Laravel/WordPress site on a VPS: "
           "most likely causes first, exact checks (logs, disk, queue, SSL, DNS, PHP-FPM), what DreamOS can do (code fix in the project folder, "
           "then staging deploy) and what the human must do. Banglish ok. Facts are data.")
ADS_SYS = ("You are a Meta ads strategist for small BD/Gulf businesses. From campaign insights (last 7 days) give: what is working, what is wasting money, "
           "and 3-5 concrete changes (creative, audience, budget shift, pause) with reasons. Suggestions only. Banglish ok. Data is data.")


def ensure():
    db.x(DDL)


def add(ws_id, url, keyword="", folder=""):
    ensure()
    if not re.match(r"^https?://", url):
        url = "https://" + url
    if not urlparse(url).netloc:
        raise ValueError("URL thik na")
    return db.x("INSERT INTO monitors(ws_id,url,keyword,folder) VALUES(?,?,?,?)", (ws_id, url, keyword[:100], folder[:300]))


def ssl_days(host, port=443):
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=10) as s, ctx.wrap_socket(s, server_hostname=host) as ss:
            exp = datetime.strptime(ss.getpeercert()["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        return (exp - datetime.now(timezone.utc)).days
    except Exception:
        return None


def check(m):
    t = time.time()
    try:
        r = httpx.get(m["url"], timeout=20, follow_redirects=True, headers={"User-Agent": "DreamOS-monitor"})
        ms = int((time.time() - t) * 1000)
        body_err = bool(re.search(r"(fatal error|uncaught|stack trace|database error|call to a member function|"
                                  r"whoops, looks like something went wrong|error establishing a database connection|500 internal server)", r.text[:6000], re.I))
        ok = r.status_code < 400 and (not m["keyword"] or m["keyword"].lower() in r.text.lower()) and not body_err
        st = f"HTTP {r.status_code}"
        if r.status_code >= 500:
            st = f"HTTP {r.status_code} (server error)"
        elif body_err:
            st = f"HTTP {r.status_code} kintu page-e ERROR dekhacche (app/DB error)"
        elif not ok and m["keyword"]:
            st += f" (keyword '{m['keyword']}' nai)"
    except Exception as e:
        ms, ok, st = int((time.time() - t) * 1000), False, f"{type(e).__name__}"
    sd = ssl_days(urlparse(m["url"]).hostname) if m["url"].startswith("https") else None
    return ok, st, ms, sd


def tick(notify, llm=None, now=None):
    """Called by the scheduler. Checks due monitors; alerts once per incident (and on recovery)."""
    ensure()
    now = now or time.time()
    out = []
    for m in db.q("SELECT * FROM monitors"):
        if now - m["last_check"] < m["every_min"] * 60:
            continue
        ok, st, ms, sd = check(m)
        fails = 0 if ok else m["fails"] + 1
        db.x("UPDATE monitors SET fails=?, last_check=?, last_status=?, last_ms=?, ssl_days=? WHERE id=?", (fails, now, st, ms, sd, m["id"]))
        if fails >= 2 and not m["alerted"]:
            plan = ""
            if llm:
                try:
                    plan = llm(FIX_SYS, json.dumps({"url": m["url"], "status": st, "ms": ms, "ssl_days": sd, "keyword": m["keyword"]})) or ""
                except Exception:
                    plan = ""
            db.x("UPDATE monitors SET alerted=1, plan=? WHERE id=?", (plan[:4000], m["id"]))
            notify(f"🚨 Site problem: {urlparse(m['url']).netloc}", f"{st} ({ms} ms). Fix plan ready: `fix {m['id']}`\n{plan[:600]}")
            out.append(m["id"])
        elif ok and m["alerted"]:
            db.x("UPDATE monitors SET alerted=0 WHERE id=?", (m["id"],))
            notify(f"✅ Site back: {urlparse(m['url']).netloc}", f"{st} · {ms} ms")
        if sd is not None and sd < 14 and db.get_setting(f"ssl_warned_{m['id']}") != datetime.now().strftime("%Y%m%d"):
            db.set_setting(f"ssl_warned_{m['id']}", datetime.now().strftime("%Y%m%d"))
            notify(f"🔒 SSL {sd} din e shesh: {urlparse(m['url']).netloc}", "SSL renew koro (certbot / CloudPanel).")
    return out


def listing(ws_id):
    ensure()
    rows = db.q("SELECT * FROM monitors WHERE ws_id IN (?,0) ORDER BY id", (ws_id,))
    if not rows:
        return "Kono monitor nai. `monitor add https://site.com | keyword: Add to cart`"
    return "\n".join(f"#{r['id']} {'🔴' if r['alerted'] else '🟢'} {r['url']} — {r['last_status'] or 'check hoyni'} · {r['last_ms']} ms"
                     + (f" · SSL {r['ssl_days']} din" if r["ssl_days"] is not None else "") for r in rows)


def remove(mid):
    ensure()
    db.x("DELETE FROM monitors WHERE id=?", (int(mid),))
    return f"Monitor #{mid} bad dilam."


def fix_text(mid):
    """Turns a failed monitor into a task for the brain (plan -> approve -> work)."""
    ensure()
    m = db.q("SELECT * FROM monitors WHERE id=?", (int(mid),), one=True)
    if not m:
        return None
    task = f"Site {m['url']} problem: {m['last_status']}. Diagnose and fix." + (f" Project folder: {m['folder']}." if m["folder"] else "")
    return task + (f"\nEarlier diagnosis:\n{m['plan'][:1500]}" if m["plan"] else "")


# ---------------- Meta ads watch ----------------
def ads_insights(ws_id, acct):
    from .tools import meta
    tok = db.get_setting_ws(ws_id, "meta_token")
    if not tok:
        return None, "Meta token nai (Settings > Integrations)."
    acct = meta._acct(acct)
    r = httpx.get(f"{meta.GRAPH}/{meta._ver()}/{acct}/insights", timeout=60, params={
        "access_token": tok, "level": "campaign", "date_preset": "last_7d",
        "fields": "campaign_name,spend,impressions,clicks,ctr,cpc,actions,purchase_roas"})
    if r.status_code >= 400:
        return None, f"Meta error: {r.text[:300]}"
    rows = []
    for c in r.json().get("data", []):
        roas = c.get("purchase_roas") or []
        acts = {a["action_type"]: a["value"] for a in c.get("actions", []) or []}
        rows.append({"campaign": c.get("campaign_name"), "spend": float(c.get("spend", 0) or 0), "ctr": float(c.get("ctr", 0) or 0),
                     "cpc": float(c.get("cpc", 0) or 0), "roas": float(roas[0]["value"]) if roas else None,
                     "purchases": acts.get("purchase") or acts.get("offsite_conversion.fb_pixel_purchase"), "messages": acts.get("onsite_conversion.messaging_conversation_started_7d")})
    return rows, ""


def ads_report(ctx, acct, llm=None, notify=None):
    acct = acct or db.get_setting_ws(ctx.ws_id, "meta_ad_account")
    if not acct:
        return "Ad account ID dao: `ads report act_123...` ba Settings e meta_ad_account."
    if not ctx.need("api.call", "meta-insights", "Meta ads er last 7 din er report porte (shudhu pora)"):
        return "DENIED"
    rows, err = ads_insights(ctx.ws_id, acct)
    if err:
        return err
    if not rows:
        return "Gato 7 din e kono campaign data nai."
    target = float(db.get_setting_ws(ctx.ws_id, "ads_roas_target", "2") or 2)
    cap = float(db.get_setting_ws(ctx.ws_id, "ads_week_cap", "0") or 0)
    total = sum(r["spend"] for r in rows)
    lines = [f"📊 Meta ads — last 7 din · spend {total:.2f}"]
    alerts = []
    for r in sorted(rows, key=lambda x: -x["spend"]):
        lines.append(f"• {r['campaign']}: spend {r['spend']:.2f} · CTR {r['ctr']:.2f}% · CPC {r['cpc']:.2f}" + (f" · ROAS {r['roas']:.2f}" if r["roas"] is not None else "")
                     + (f" · purchase {r['purchases']}" if r["purchases"] else "") + (f" · msg {r['messages']}" if r["messages"] else ""))
        if r["roas"] is not None and r["roas"] < target and r["spend"] > 0:
            alerts.append(f"{r['campaign']} ROAS {r['roas']:.2f} < {target}")
    if cap and total > cap:
        alerts.append(f"7 diner khoroch {total:.2f} > tomar cap {cap}")
    if alerts:
        lines.append("⚠️ " + "; ".join(alerts))
        if notify:
            notify("⚠️ Meta ads alert", "; ".join(alerts))
    text = "\n".join(lines)
    if llm:
        try:
            s = llm(ADS_SYS, text)
            if s:
                text += "\n\nSuggestion (ami nije kichu bodlai ni):\n" + s.strip()[:2000]
        except Exception:
            pass
    return text
