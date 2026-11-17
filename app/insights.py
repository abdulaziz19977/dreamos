"""Business insights for Noman — commands on top of app/algos.py:

  metric add <name> <value> / metric <name>   — log any number you track (followers, daily orders, ad spend…) and see if today is unusual
  anomalies                                   — scan sales, new leads, SEO ranks and your metrics for values far outside their normal range
  lead score [id]                             — rank open leads by how likely they are to close (explains why; learns from your won/lost)
  renewals                                    — which plugin/theme licences are likely to lapse soon
  keyword cluster: kw1, kw2, … | <site>       — group keywords into topics for a content/SEO plan
  ab test: A 12/200, B 25/210                 — Bayesian A/B: is B really better?
  ad split <budget>: A 12/200, B 25/210       — suggested way to divide an ad budget (Thompson sampling). Suggestion only.
Nothing here spends money or changes anything."""
import datetime as dt
import json
import re
import time

from . import algos, db


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS metric_hist(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, name TEXT, value REAL, ts REAL)")


# ---------------- metrics + anomalies ----------------
def metric_add(ws_id, name, value):
    ensure()
    name = name.strip().lower()
    db.x("INSERT INTO metric_hist(ws_id, name, value, ts) VALUES(?,?,?,?)", (ws_id, name, float(value), time.time()))
    s = _metric_series(ws_id, name)
    an = algos.ewma_anomalies(s)
    flag = ""
    if an and an[-1][0] == len(s) - 1:
        i, x, m, z = an[-1]
        flag = f"\n⚠️ Eta shadharon-er cheye {'beshi' if z > 0 else 'kom'}: {x:g} (normal ~{m:.1f}, z={z:+.1f})."
    return f"📈 {name} = {value:g} save korlam ({len(s)} ta record).{flag}"


def _metric_series(ws_id, name):
    ensure()
    return [r["value"] for r in db.q("SELECT value FROM metric_hist WHERE ws_id=? AND name=? ORDER BY id", (ws_id, name))]


def metric_show(ws_id, name):
    s = _metric_series(ws_id, name.strip().lower())
    if not s:
        return f"'{name}' naame kono metric nei. `metric add {name} <number>`."
    an = algos.ewma_anomalies(s)
    line = " → ".join(f"{x:g}" for x in s[-14:])
    msg = f"📈 {name}: {line}"
    if an:
        msg += "\n⚠️ Ojanabhabik: " + "; ".join(f"#{i + 1}={x:g} (normal ~{m:.1f})" for i, x, m, z in an[-3:])
    else:
        msg += "\n✅ Kono ojanabhabik poriborton nei." if len(s) > 6 else "\n(Anomaly dhorte aro kichu record lagbe — kom-e 7 ta.)"
    return msg


def _daily(ws_id, kind, value_key=None, days=30):
    """records of a kind -> list of per-day totals/counts for the last `days` days (oldest first)."""
    from . import trackers
    rows = trackers._list(ws_id, kind)
    start = dt.date.today() - dt.timedelta(days=days - 1)
    buckets = {start + dt.timedelta(days=i): 0.0 for i in range(days)}
    for r in rows:
        d = dt.date.fromtimestamp(r["ts"])
        if d in buckets:
            buckets[d] += float(r["d"].get(value_key) or 0) if value_key else 1.0
    return [buckets[k] for k in sorted(buckets)]


def scan(ws_id):
    """-> list of human lines describing current anomalies across every source."""
    out = []
    ensure()
    try:
        from . import market
        market.ensure()
    except Exception:
        pass

    def last_flag(label, series, unit=""):
        an = algos.ewma_anomalies(series)
        if an and an[-1][0] >= len(series) - 2:
            i, x, m, z = an[-1]
            out.append(f"• {label}: {x:g}{unit} (normal ~{m:.1f}) — {'🔺 onek beshi' if z > 0 else '🔻 onek kom'}")

    try:
        s = _daily(ws_id, "licence", "amount")
        if sum(1 for v in s if v) >= 3:
            last_flag("Din-er sales", s)
        s = _daily(ws_id, "lead")
        if sum(1 for v in s if v) >= 3:
            last_flag("Notun lead (din-e)", s)
    except Exception:
        pass
    try:
        for r in db.q("SELECT DISTINCT site, keyword FROM rank_kw WHERE ws_id=?", (ws_id,)):
            ser = [h["pos"] for h in db.q("SELECT pos FROM rank_hist WHERE ws_id=? AND site=? AND keyword=? AND pos>0 ORDER BY id",
                                          (ws_id, r["site"], r["keyword"]))]
            an = algos.ewma_anomalies(ser, z_thresh=2.5, warmup=5)
            if an and an[-1][0] == len(ser) - 1:
                i, x, m, z = an[-1]
                out.append(f"• SEO: {r['site']} \"{r['keyword']}\" #{x:g} (normal ~#{m:.0f}) — {'🔽 rank poreche' if z > 0 else '🔼 rank uthche'}")
    except Exception:
        pass
    try:
        for r in db.q("SELECT DISTINCT name FROM metric_hist WHERE ws_id=?", (ws_id,)):
            s = _metric_series(ws_id, r["name"])
            last_flag(r["name"], s)
    except Exception:
        pass
    return out


def anomalies(ws_id):
    lines = scan(ws_id)
    if not lines:
        return ("✅ Ekhon kono ojanabhabik poriborton dhora poreni. (Sales/lead-er jonno koyek din-er data, rank-er jonno 5+ check, "
                "metric-er jonno 7+ record lage.)")
    return "⚠️ Ojanabhabik poriborton:\n" + "\n".join(lines)


# ---------------- lead scoring ----------------
def _leads(ws_id):
    from . import trackers
    rows = trackers._list(ws_id, "lead")
    for r in rows:
        r["d"]["created"] = r["ts"]
        r["d"]["last"] = r["d"].get("last") or r["ts"]
    return rows


def _fit(rows):
    """Personalise the weights from closed leads when there are enough of both outcomes."""
    closed = [r for r in rows if r["status"] in ("won", "lost")]
    won = sum(1 for r in closed if r["status"] == "won")
    try:
        need = int(db.get_setting("lead_fit_min") or 15)
    except ValueError:
        need = 15
    if len(closed) < need or won < 3 or len(closed) - won < 3:
        return None, None, len(closed)
    X = [algos.lead_features({**r["d"], "stage": "talking", "last": time.time()}) for r in closed]
    y = [1.0 if r["status"] == "won" else 0.0 for r in closed]
    w, b = algos.fit_logistic(X, y)
    return w, b, len(closed)


def lead_scores(ws_id):
    rows = _leads(ws_id)
    w, b, nclosed = _fit(rows)
    out = []
    for r in rows:
        if r["status"] in ("won", "lost"):
            continue
        f = algos.lead_features(r["d"])
        out.append((algos.lead_score(f, w, b), r, algos.explain_lead(f, w)))
    out.sort(key=lambda t: -t[0])
    return out, (w is not None), nclosed


def lead_score_text(ws_id, rid=None):
    scored, fitted, nclosed = lead_scores(ws_id)
    if rid is not None:
        scored = [t for t in scored if t[1]["id"] == rid]
        if not scored:
            return f"Lead #{rid} open-e nei (ba ageই won/lost)."
    if not scored:
        return "Score korar moto open lead nei. `lead add <naam>: <note>`."
    out = ["🎯 Lead score (ke kinbe — shombhabona):"]
    for sc, r, why in scored[:12]:
        d = r["d"]
        icon = "🔥" if sc >= 65 else "🙂" if sc >= 40 else "🧊"
        out.append(f"{icon} #{r['id']} {d.get('name')} — {sc:.0f}/100" + (f"  ({', '.join(why)})" if why else ""))
    out.append("\n" + (f"Tomar {nclosed} ta won/lost lead theke shikhe score kora." if fitted else
                      f"Ekhon rule-based (note-er kotha, kotha-bartar gobhirota, koto din chup). {nclosed} ta lead close hole (15+) nijer data theke shikhbe."))
    return "\n".join(out) + "\nSobcheye upore-r ta-ke age call/message koro."


# ---------------- licence renewals ----------------
def _parse_date(s):
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def renewals(ws_id):
    from . import trackers
    rows = trackers._list(ws_id, "licence")
    if not rows:
        return "Kono licence nei. `licence add <product> <customer> [amount] [expires YYYY-MM-DD]`."
    per_customer = {}
    for r in rows:
        c = (r["d"].get("customer") or "").lower()
        per_customer[c] = per_customer.get(c, 0) + 1
    today = dt.date.today()
    res = []
    for r in rows:
        d = r["d"]
        exp = _parse_date(d.get("expires"))
        days = (exp - today).days if exp else None
        try:
            amt = float(d.get("amount") or 0)
        except (TypeError, ValueError):
            amt = 0.0
        risk, why = algos.renewal_risk(days, per_customer.get((d.get("customer") or "").lower(), 1), amt, r["status"] == "active")
        if days is not None or r["status"] != "active":
            res.append((risk, r, why, days))
    if not res:
        return "Kono licence-e expiry date nei, tai risk bola jacche na. `licence add ... 2026-12-31` diye date dao."
    res.sort(key=lambda t: -t[0])
    out = ["🔑 Renewal risk (kon licence age dhorte hobe):"]
    for risk, r, why, days in res[:12]:
        d = r["d"]
        icon = "🔴" if risk >= 70 else "🟠" if risk >= 40 else "🟢"
        out.append(f"{icon} #{r['id']} {d.get('product')} → {d.get('customer')} — {risk:.0f}/100 ({why})")
    out.append("\n🔴/🟠 customer-ke renewal reminder pathao (`best 2: <customer>-ke renewal reminder message likho` diye draft nao).")
    return "\n".join(out)


# ---------------- keyword clusters / A-B / ad split ----------------
def keyword_clusters(ws_id, arg):
    from . import market
    market.ensure()                                  # rank_kw may not exist yet on a fresh install
    arg = (arg or "").strip()
    if "," in arg or "\n" in arg or " " in arg.strip():
        kws = [k for k in re.split(r"[,\n;]+", arg) if k.strip()]
    else:
        kws = [r["keyword"] for r in db.q("SELECT DISTINCT keyword FROM rank_kw WHERE ws_id=? AND site=?", (ws_id, re.sub(r"^https?://(www\.)?", "", arg.lower()).split("/")[0]))] if arg else []
    if len(kws) < 2:
        return "Kom-e 2 ta keyword dao: `keyword cluster: arabic course, learn arabic online, gulf arabic` — ba `keyword cluster <site>` (tracked keyword theke)."
    cl = algos.cluster_keywords(kws)
    out = [f"🧩 {len(kws)} keyword → {len(cl)} topic:"]
    for c in cl:
        out.append(f"\n**{c['label']}** ({len(c['keywords'])})\n" + "\n".join(f"  • {k}" for k in c["keywords"]))
    out.append("\nProti topic-e ekta pillar page + chhoto article — ei plan-e content calendar banano jay.")
    return "\n".join(out)


def ab_text(arg):
    arms = algos.parse_arms(arg)
    if len(arms) != 2:
        return "Thik duita variant dao: `ab test: A 12/200, B 25/210` (conversion/visitor)."
    (na, (sa, ta)), (nb, (sb, tb)) = list(arms.items())
    r = algos.bayes_ab(sa, ta, sb, tb)
    p = r["p_b_better"] * 100
    head = f"🧪 {na}: {r['rate_a']*100:.1f}% ({sa}/{ta})  vs  {nb}: {r['rate_b']*100:.1f}% ({sb}/{tb})"
    body = f"\n{nb} {na}-er cheye bhalo hoyar shombhabona: {p:.0f}%\nExpected lift: {r['lift']*100:+.0f}% (95% range {r['lift_lo']*100:+.0f}% … {r['lift_hi']*100:+.0f}%)"
    if r["verdict"] == "B":
        v = f"\n✅ Shiddhanto: **{nb}** jitche — chalu rakho."
    elif r["verdict"] == "A":
        v = f"\n✅ Shiddhanto: **{na}** e thako, {nb} bhalo na."
    else:
        v = "\n⏳ Ekhono nishchit na — aro data nao (aro visitor/click-er por abar dekho)."
    return head + body + v


def ad_split_text(budget, arg):
    arms = algos.parse_arms(arg)
    if len(arms) < 2:
        return "Kom-e 2 ta ad dao: `ad split 1000: A 12/200, B 25/210, C 3/90` (conversion/click ba click/impression)."
    split = algos.thompson_split(arms)
    out = [f"💰 Budget {budget:g} bhag kora (shudhu poramorsho — taka khoroch tumi korba):"]
    for k, share in sorted(split.items(), key=lambda t: -t[1]):
        s, t = arms[k]
        out.append(f"• {k}: {share*100:.0f}% = {budget*share:,.0f}   (ekhon {100*s/t:.1f}%, {s}/{t})")
    out.append("\nKono ad-er data kom hole o 5% shikhar jonno rakha hoy. Prottek 2-3 din por notun data diye abar chalao.")
    return "\n".join(out)


def digest_lines(ws_id):
    """For the weekly digest: anomalies + top renewal risks."""
    out = list(scan(ws_id))[:4]
    try:
        from . import trackers
        rows = trackers._list(ws_id, "licence")
        today = dt.date.today()
        soon = []
        for r in rows:
            exp = _parse_date(r["d"].get("expires"))
            if exp and 0 <= (exp - today).days <= 30 and r["status"] == "active":
                soon.append(f"{r['d'].get('product')} → {r['d'].get('customer')} ({(exp - today).days} din)")
        if soon:
            out.append("• Licence expire hocche: " + "; ".join(soon[:4]))
    except Exception:
        pass
    return out


def detect(text):
    m = re.match(r"^\s*metric\s+add\s+(.+?)\s+(-?\d+(?:\.\d+)?)\s*$", text, re.I)
    if m:
        return ("metric_add", m.group(1).strip(), float(m.group(2)))
    m = re.match(r"^\s*metric\s+(.+?)\s*$", text, re.I)
    if m and not m.group(1).lower().startswith("add "):
        return ("metric_show", m.group(1).strip())
    if re.match(r"^\s*(anomal(?:y|ies)|ojanabhabik)\s*$", text, re.I):
        return ("anomalies",)
    m = re.match(r"^\s*lead\s+score(?:\s+#?(\d+))?\s*$", text, re.I)
    if m:
        return ("lead_score", int(m.group(1)) if m.group(1) else None)
    if re.match(r"^\s*(renewals?|licen[cs]e\s+risk)\s*$", text, re.I):
        return ("renewals",)
    m = re.match(r"^\s*keywords?\s+cluster\s*[:\-]?\s*(.+)$", text, re.I | re.S)
    if m:
        return ("kw_cluster", m.group(1).strip())
    m = re.match(r"^\s*ab\s+test\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("ab_test", m.group(1).strip())
    m = re.match(r"^\s*ad\s+split\s+([\d,.]+)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("ad_split", float(m.group(1).replace(",", "")), m.group(2).strip())
    return None
