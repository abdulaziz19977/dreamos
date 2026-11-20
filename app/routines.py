"""Routine recipes: ready daily/weekly jobs you switch on with one line (they run by themselves and send the result
to Telegram + notifications). Nothing here publishes, sends or spends — the jobs only read, draft and remind.
 routines                      list + which are on
 routine on <name> [site]      e.g. `routine on morning`, `routine on seo shopnowbd.net`
 routine off <name>"""
import re
from . import db

TEMPLATES = {
    "morning": {"label": "Shokal-er routine", "desc": "9:00 ajker brief (kaj + problem), 9:05 calendar, 9:15 Gmail-er joruri mail + reply draft",
                "jobs": [("Ajker brief", "brief", "daily 09:00"), ("Calendar", "calendar", "daily 09:05"), ("Gmail", "gmail", "daily 09:15")]},
    "evening": {"label": "Rat-er review", "desc": "21:30 aj ki holo: shesh kaj, baki kaj, kal-er kaj",
                "jobs": [("Din shesh review", "aj ki holo", "daily 21:30")]},
    "inbox": {"label": "Customer inbox", "desc": "proti 3 ghontay Chatwoot-er open chat + reply draft (pathay na)",
              "jobs": [("Inbox draft", "inbox", "every 3 h")]},
    "ads": {"label": "Ads report", "desc": "protidin 10:00 Meta ads report + ki bodlano uchit",
            "jobs": [("Ads report", "ads report", "daily 10:00")]},
    "seo": {"label": "SEO weekly", "desc": "proti shombar 10:00 site-er SEO plan (Search Console theke); site dite hobe",
            "jobs": [("SEO plan {site}", "seo plan {site}", "weekly mon 10:00")], "needs_site": True},
    "money": {"label": "Taka-poisha", "desc": "proti shombar 11:00 unpaid invoice ar client-er obostha",
              "jobs": [("Invoice check", "invoices", "weekly mon 11:00"), ("Client check", "clients", "weekly mon 11:05")]},
    "weekly": {"label": "Shoptaher hishab", "desc": "robibar 20:00 team report (ke ki korlo, task, quality, khoroch); 20:30 bhul theke notun rule proposal",
               "jobs": [("Team report", "team report", "weekly sun 20:00"), ("Improve", "improve", "weekly sun 20:30")]},
    "digest": {"label": "Shoptaher digest", "desc": "robibar 21:00 business digest (taka, lead, SEO rank, competitor change, queue) phone-e",
               "jobs": [("Digest", "digest", "weekly sun 21:00")]},
    "siteguard": {"label": "Site Guard pahara", "desc": "proti rat 3:30 shob website-e malware / hacklink / spam scan; notun kichu pele phone-e alert (nijer theke kichu muchhe na)",
                  "jobs": [("Site Guard scan", "siteguard scan all", "daily 03:30")]},
    "night": {"label": "Raat-er autonomous kaj", "desc": "proti rat 2:00 queue-r shob pending kaj nijei kore (perfect loop shoho), shokale report; approval-lage-emon kaj hold kore rakhe",
              "jobs": [("Queue run", "q run", "daily 02:00")]},
    "audit": {"label": "Self-audit (problem pahara)", "desc": "proti shombar 10:00 nijer project + site + computer check kore; problem pele phone-e alert (nijer theke kichu bodlay na)",
              "jobs": [("Self audit", "self audit", "weekly mon 10:00")]},
    "fleetwatch": {"label": "Fleet Watch (site + domain pahara)", "desc": "proti shokal 8:00 shob site-er HTTP/SSL/update ar domain expiry dekhe; shomossha thakle phone-e alert (kichu bodlay na, renew kore na)",
                   "jobs": [("Fleet watch", "fleet watch", "daily 08:00")]},
    "leadfollow": {"label": "Lead follow-up", "desc": "proti shokal 9:30 kon lead-er follow-up baki ta dekhay (kono message pathay na)",
                   "jobs": [("Lead due", "leads due", "daily 09:30")]},
    "adswatch": {"label": "Ads alert (khoroch/result pahara)", "desc": "proti shokal 10:00 Meta ads-er gotokal-er number dhore anomaly (khoroch ache result nai, khoroch lafay othe, cost beshi) dekhe phone-e alert; kichu pause/bodlay na",
                 "jobs": [("Ads watch", "ads watch", "daily 10:00")]},
    "youtube": {"label": "YouTube weekly", "desc": "proti shukrobar 20:00 channel stats",
                "jobs": [("YouTube stats", "youtube", "weekly fri 20:00")]},
}
PREFIX = "🔁 "


def _rows(ws_id, key):
    return db.q("SELECT * FROM workflows WHERE ws_id=? AND name LIKE ?", (ws_id, f"{PREFIX}{key}:%"))


def listing(ws_id):
    out = ["🔁 Routine (ekbar chalu korle nijei chole, result Telegram/notification-e ashe):"]
    for k, t in TEMPLATES.items():
        on = bool(_rows(ws_id, k))
        out.append(f"{'🟢' if on else '⚪'} {k} — {t['label']}: {t['desc']}")
    out.append("\nChalu: `routine on morning` · `routine on seo shopnowbd.net` · bondho: `routine off morning`")
    return "\n".join(out)


def turn_on(ws_id, key, site=""):
    t = TEMPLATES.get(key)
    if not t:
        return f"'{key}' routine nai. `routines` dekho."
    if t.get("needs_site") and not re.match(r"^(https?://)?[\w.-]+\.[a-z]{2,}(/\S*)?$", site or ""):
        return f"Site-er naam dao: `routine on {key} shopnowbd.net`"
    turn_off(ws_id, key)
    for name, cmd, sch in t["jobs"]:
        db.x("INSERT INTO workflows(ws_id,name,command,schedule) VALUES(?,?,?,?)",
             (ws_id, f"{PREFIX}{key}: {name.format(site=site)}", cmd.format(site=site), sch))
    jobs = "\n".join(f"• {n.format(site=site)} — {s}" for n, _, s in t["jobs"])
    return f"✅ '{t['label']}' chalu:\n{jobs}\n(Control center > Workflows-e dekhte/bondho korte parbe.)"


def turn_off(ws_id, key):
    n = len(_rows(ws_id, key))
    db.x("DELETE FROM workflows WHERE ws_id=? AND name LIKE ?", (ws_id, f"{PREFIX}{key}:%"))
    return f"⏹ '{key}' routine bondho ({n} ta job)." if n else f"'{key}' chalu chhilo na."


def detect(text):
    if re.match(r"^\s*(routines?|routine list|rutin)\s*$", text, re.I):
        return ("routines",)
    m = re.match(r"^\s*routine\s+(on|off|chalu|bondho|start|stop)\s+([a-z]+)(?:\s+(\S+))?\s*$", text, re.I)
    if m:
        on = m.group(1).lower() in ("on", "chalu", "start")
        return ("routine_on", m.group(2).lower(), m.group(3) or "") if on else ("routine_off", m.group(2).lower())
    return None
