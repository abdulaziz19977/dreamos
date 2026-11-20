"""Per-client dashboard — ONE self-contained HTML page (no internet, no scripts) you can open, print or send to the client.

  client dashboard <client> [2026-11 | this month | last month]      (also: dashboard of <client> …)

Numbers come only from what DreamOS recorded (same source as the monthly PDF): jobs done from the work log, invoices (issued / paid / unpaid /
overdue), project status, and daily ad spend / results when `ads add` or `ads watch` saved them. A section with no data says so — nothing is invented.
The page carries Noman's name (DreamLance IT). Nothing is sent anywhere.
"""
import datetime as dt
import re

from . import clientreport as cr, clients, db

RX = re.compile(r"^\s*(?:client\s+dashboard|dashboard\s+(?:of|for)|client\s+dash)\s*[:\-]?\s*(.+?)\s*$", re.I)


def detect(text):
    m = RX.match(text or "")
    if m and len(text) < 160:
        return ("clientdash", m.group(1).strip())
    return None


def _e(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def ad_days(ws_id, account, y, mo):
    a, b = cr._span(y, mo)
    day_a = dt.datetime.fromtimestamp(a, cr.BD).strftime("%Y-%m-%d")
    day_b = dt.datetime.fromtimestamp(b, cr.BD).strftime("%Y-%m-%d")
    from . import adwatch
    adwatch.ensure()
    return db.q("SELECT * FROM ad_daily WHERE ws_id=? AND account=? AND day>=? AND day<? ORDER BY day", (int(ws_id), adwatch._acct(account), day_a, day_b))


def chart(rows, w=720, h=210):
    """Inline SVG: bars = daily spend, line = daily results. -> html"""
    if not rows:
        return '<p class="muted">Ei maashe ad-er daily number record kora nai.</p>'
    pad_l, pad_r, pad_t, pad_b = 46, 40, 14, 28
    iw, ih = w - pad_l - pad_r, h - pad_t - pad_b
    n = len(rows)
    mx_s = max(r["spend"] for r in rows) or 1
    mx_c = max(r["conversions"] for r in rows) or 1
    bw = max(2, iw / n * 0.62)
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Daily ad spend and results" class="chart">']
    for i in range(5):
        y = pad_t + ih * i / 4
        out.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w - pad_r}" y2="{y:.1f}" class="grid"/>')
        out.append(f'<text x="{pad_l - 6}" y="{y + 3:.1f}" text-anchor="end" class="ax">{mx_s * (4 - i) / 4:,.0f}</text>')
        out.append(f'<text x="{w - pad_r + 6}" y="{y + 3:.1f}" class="ax ax2">{mx_c * (4 - i) / 4:,.0f}</text>')
    pts = []
    for i, r in enumerate(rows):
        x = pad_l + iw * (i + 0.5) / n
        bh = ih * r["spend"] / mx_s
        out.append(f'<rect x="{x - bw / 2:.1f}" y="{pad_t + ih - bh:.1f}" width="{bw:.1f}" height="{max(bh, 0.5):.1f}" class="bar"><title>{_e(r["day"])}: spend {r["spend"]:,.0f}, clicks {r["clicks"]:,.0f}, results {r["conversions"]:,.0f}</title></rect>')
        pts.append((x, pad_t + ih - ih * r["conversions"] / mx_c))
        if n <= 16 or i % max(1, n // 8) == 0:
            out.append(f'<text x="{x:.1f}" y="{h - 10}" text-anchor="middle" class="ax">{_e(r["day"][8:])}</text>')
    out.append('<polyline fill="none" class="line" points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in pts) + '"/>')
    out += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" class="dot"/>' for x, y in pts]
    out.append("</svg>")
    out.append('<p class="legend"><i class="k bar"></i> Daily spend (left) &nbsp; <i class="k line"></i> Results (right)</p>')
    return "".join(out)


CSS = """
:root{--bg:#f6f7fb;--card:#fff;--ink:#1e293b;--mut:#64748b;--brand:#4f46e5;--soft:#eef2ff;--line:#e2e8f0;--ok:#16a34a;--bad:#dc2626;--warn:#d97706}
@media(prefers-color-scheme:dark){:root{--bg:#0f172a;--card:#1e293b;--ink:#e2e8f0;--mut:#94a3b8;--brand:#818cf8;--soft:#312e81;--line:#334155}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:860px;margin:0 auto;padding:20px 16px 40px}
header{display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:8px;margin-bottom:14px}
h1{font-size:24px;margin:0}.brand{color:var(--brand);font-weight:600;font-size:13px;letter-spacing:.04em;text-transform:uppercase}
.muted{color:var(--mut)}h2{font-size:15px;margin:0 0 10px;color:var(--brand)}
.grid4{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:12px}
.kpi,.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}
.kpi b{display:block;font-size:24px;line-height:1.2}.kpi span{font-size:12px;color:var(--mut)}
.card{margin-bottom:12px;overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13.5px}th{text-align:left;color:var(--mut);font-weight:600;border-bottom:1px solid var(--line);padding:6px 8px}
td{padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}tr:last-child td{border-bottom:0}
.tag{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;background:var(--soft);color:var(--brand)}
.tag.ok{background:#dcfce7;color:#166534}.tag.bad{background:#fee2e2;color:#991b1b}.tag.warn{background:#fef3c7;color:#92400e}
.chart{width:100%;height:auto}.grid{stroke:var(--line);stroke-width:1}.ax{font-size:10px;fill:var(--mut)}.ax2{fill:var(--ok)}
.bar{fill:var(--brand);opacity:.85}.line{stroke:var(--ok);stroke-width:2}.dot{fill:var(--ok)}
.legend{font-size:12px;color:var(--mut);margin:6px 0 0}.k{display:inline-block;width:10px;height:10px;border-radius:2px;vertical-align:-1px}
.k.line{height:3px;vertical-align:3px;background:var(--ok);stroke:none}
footer{font-size:12px;color:var(--mut);margin-top:16px}
@media print{body{background:#fff}.card,.kpi{break-inside:avoid}}
"""


def build_html(client, y, mo, data, rows):
    month = dt.date(y, mo, 1).strftime("%B %Y")
    inv = data["invoices"]
    a, b = cr._span(y, mo)
    issued = [i for i in inv if a <= i["ts"] < b]
    unpaid = [i for i in inv if not i["paid"]]
    today = dt.date.today().isoformat()
    overdue = [i for i in unpaid if i["due"] and i["due"] < today]
    ads = data["ads"] if data["ads"] and data["ads"]["days"] else None
    kp = [(len(data["work"]), "Jobs done"), (len(issued), "Invoices this month"), (len(unpaid), "Unpaid" + (f" ({len(overdue)} overdue)" if overdue else ""))]
    if ads:
        kp += [(f"{ads['spend']:,.0f}", "Ad spend"), (f"{ads['conversions']:,.0f}", "Ad results")]
        if ads["conversions"]:
            kp.append((f"{ads['spend'] / ads['conversions']:,.1f}", "Cost per result"))
    h = [f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         f'<title>{_e(client["name"])} — {month}</title><style>{CSS}</style></head><body><div class="wrap">',
         f'<header><div><div class="brand">{_e(cr.BRAND)}</div><h1>{_e(client["name"])}</h1>'
         f'<div class="muted">{_e(client["site"]) if client["site"] else ""}{" · " if client["site"] else ""}{month}</div></div>'
         f'<div class="muted">Prepared by {cr.OWNER} · {cr.EMAIL}</div></header>',
         '<div class="grid4">' + "".join(f'<div class="kpi"><b>{_e(v)}</b><span>{_e(l)}</span></div>' for v, l in kp) + "</div>"]
    h.append('<div class="card"><h2>Ads — day by day</h2>' + (chart(rows) if client["ad_account"] else '<p class="muted">Ei client-er ad account set kora nai (`client add … | ad: act_123` ba `gads_1234567890`).</p>') + "</div>")
    h.append('<div class="card"><h2>Work done this month</h2>')
    if data["work"]:
        fail = "<span class='tag bad'>failed</span> "
        h.append("<table><tr><th>Date</th><th>Work</th><th>Result</th></tr>" + "".join(
            f'<tr><td>{dt.datetime.fromtimestamp(w["ts"], cr.BD):%d %b}</td><td>{_e(w["what"])}</td><td>{"" if w["ok"] else fail}{_e(w["result"])}</td></tr>'
            for w in data["work"][:40]) + "</table>")
    else:
        h.append('<p class="muted">Ei maashe ei client-er kono kaj DreamOS-e record kora nai.</p>')
    h.append("</div>")
    h.append('<div class="card"><h2>Invoices</h2>')
    if inv:
        rws = []
        for i in sorted(inv, key=lambda x: x["ts"]):
            late = (not i["paid"]) and i["due"] and i["due"] < today
            tag = '<span class="tag ok">Paid</span>' if i["paid"] else ('<span class="tag bad">Overdue</span>' if late else '<span class="tag warn">Unpaid</span>')
            rws.append(f'<tr><td>{_e(i["no"])}</td><td>{_e(i["date"])}</td><td>{_e(cr._money(i["amount"], i["cur"]))}</td><td>{_e(i["due"] or "-")}</td><td>{tag}</td></tr>')
        h.append("<table><tr><th>No</th><th>Date</th><th>Amount</th><th>Due</th><th>Status</th></tr>" + "".join(rws) + "</table>")
        tot = {}
        for i in unpaid:
            tot[i["cur"]] = tot.get(i["cur"], 0) + i["amount"]
        if tot:
            h.append('<p><b>Outstanding:</b> ' + _e(", ".join(cr._money(v, k) for k, v in tot.items())) + "</p>")
    else:
        h.append('<p class="muted">Ei maashe kono invoice record kora nai.</p>')
    h.append("</div>")
    if data["projects"]:
        h.append('<div class="card"><h2>Projects</h2><table><tr><th>Project</th><th>Status</th><th>Due</th></tr>' + "".join(
            f'<tr><td>{_e(p["name"])}</td><td><span class="tag">{_e(p["status"])}</span></td><td>{_e(p["due"] or "-")}</td></tr>' for p in data["projects"]) + "</table></div>")
    h.append(f'<footer>Ei page-e shudhu {cr.BRAND}-er DreamOS-e record kora tothyo ache. Generated {dt.date.today():%d %b %Y}.</footer></div></body></html>')
    return "".join(h)


def run(ctx, arg):
    cname, y, mo = cr.parse_month(arg)
    c = clients.find(ctx.ws_id, cname)
    if not c:
        return f"Client '{cname}' nai. `clients` bole list dekho ba `client add: …`."
    data = cr.collect(ctx.ws_id, c, y, mo)
    rows = ad_days(ctx.ws_id, c["ad_account"], y, mo) if c["ad_account"] else []
    d = db.DATA / f"ws{ctx.ws_id}" / "reports"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"client-dashboard-{re.sub(r'[^a-z0-9]+', '-', c['name'].lower()).strip('-')}-{y}-{mo:02d}.html"
    path.write_text(build_html(c, y, mo, data, rows), encoding="utf-8")
    return (f"📊 {c['name']} — {dt.date(y, mo, 1):%B %Y} dashboard ready: {len(data['work'])} ta kaj, {len(data['invoices'])} ta invoice"
            f"{', ad chart ' + str(len(rows)) + ' din' if rows else ''}.\n"
            "Ekta HTML file (internet lage na) — browser-e khulo, print/PDF koro ba client-ke pathao. Shob number DreamOS record theke; ami pathai na.\n\n[[details]]\n[[path:" + str(path) + "]]")
