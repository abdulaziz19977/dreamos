"""Monthly client report as a ready-to-send PDF — built ONLY from what DreamOS has recorded (no AI, no invented numbers).

  client pdf <client> [2026-11 | this month | last month]      (also: monthly report <client> …)

Contains: work DreamOS did for the client that month (from the work log), invoices (issued / paid / unpaid / overdue), project status,
and ad numbers when `ads add` snapshots exist for the client's ad account. A section with nothing recorded says so honestly.
The PDF carries Noman's name (DreamLance IT). Nothing is sent: you read it and send it yourself.
"""
import datetime as dt
import json
import re
import time
from pathlib import Path

from . import clients, db, trackers

BRAND, OWNER, EMAIL = "DreamLance IT", "Noman", "dreamlanceit@gmail.com"
BD = dt.timezone(dt.timedelta(hours=6))
RX = re.compile(r"^\s*(?:client\s+(?:pdf|report\s+pdf|monthly)|monthly\s+(?:client\s+)?report|report\s+pdf|mashik\s+report)\s*[:\-]?\s*(.+?)\s*$", re.I)


def detect(text):
    m = RX.match(text or "")
    if m and len(text) < 160:
        return ("clientpdf", m.group(1).strip())
    return None


def parse_month(s):
    """'Rahim 2026-10' / 'Rahim last month' -> (client text, year, month)"""
    now = dt.datetime.now(BD)
    y, mo = now.year, now.month
    s = s.strip()
    m = re.search(r"\b(20\d{2})[-/](0?[1-9]|1[0-2])\b\s*$", s)
    if m:
        return s[:m.start()].strip(" :-"), int(m.group(1)), int(m.group(2))
    m = re.search(r"\b(last\s+month|gotomash|ager\s+mash|prev(?:ious)?\s+month)\s*$", s, re.I)
    if m:
        y, mo = (y - 1, 12) if mo == 1 else (y, mo - 1)
        return s[:m.start()].strip(" :-"), y, mo
    m = re.search(r"\b(this\s+month|ei\s+mash)\s*$", s, re.I)
    if m:
        return s[:m.start()].strip(" :-"), y, mo
    if now.day <= 5:                                   # the first days of a month: the report people want is last month's
        y, mo = (y - 1, 12) if mo == 1 else (y, mo - 1)
    return s, y, mo


def _span(y, mo):
    a = dt.datetime(y, mo, 1, tzinfo=BD)
    b = dt.datetime(y + (mo == 12), 1 if mo == 12 else mo + 1, 1, tzinfo=BD)
    return a.timestamp(), b.timestamp()


def _host(site):
    return re.sub(r"^https?://(www\.)?", "", site or "").split("/")[0].lower()


def collect(ws_id, client, y, mo):
    a, b = _span(y, mo)
    cname = client["name"].lower()
    toks = [t for t in re.findall(r"\w{3,}", cname)]
    host = _host(client["site"])
    work = []
    try:
        from . import workmemory
        for r in workmemory._rows(ws_id, since=a, limit=400):
            if r["ts"] >= b:
                continue
            hay = " ".join([r["request"], r["headline"], r["detail"], r["paths"]]).lower()
            if (host and host in hay) or cname in hay or (toks and all(t in hay for t in toks)):
                work.append({"ts": r["ts"], "what": r["request"][:90], "result": (r["headline"] or "")[:110], "ok": r["status"] == "done"})
    except Exception:
        pass
    work.sort(key=lambda x: x["ts"])
    inv = []
    for r in trackers._list(ws_id, "invoice"):
        d = r["d"]
        cust = str(d.get("customer", "")).lower()
        if not (cname in cust or cust in cname or (toks and all(t in cust for t in toks))):
            continue
        ts = r["ts"]
        try:
            ts = dt.datetime.strptime(str(d.get("date", ""))[:10], "%Y-%m-%d").replace(tzinfo=BD).timestamp()
        except Exception:
            pass
        paid = str(r.get("status", "")).lower() == "paid"
        if a <= ts < b or (not paid and ts < b):
            inv.append({"no": d.get("no", ""), "amount": float(d.get("amount") or 0), "cur": d.get("currency", "BDT"), "due": d.get("due", ""),
                        "paid": paid, "date": str(d.get("date", ""))[:10], "ts": ts})
    clients.ensure()
    for r in db.q("SELECT * FROM invoices WHERE client_id=?", (client["id"],)):
        paid = r["status"] == "paid"
        if a <= r["ts"] < b or (not paid and r["ts"] < b):
            inv.append({"no": f"#{r['id']}", "amount": float(r["amount"]), "cur": r["currency"], "due": r["due"], "paid": paid,
                        "date": time.strftime("%Y-%m-%d", time.localtime(r["ts"])), "ts": r["ts"]})
    projects = db.q("SELECT name, status, due FROM projects WHERE client_id=?", (client["id"],))
    ads = None
    try:
        from . import adwatch
        if client["ad_account"]:
            ads = adwatch.month_totals(ws_id, client["ad_account"], a, b)
    except Exception:
        ads = None
    return {"work": work, "invoices": inv, "projects": projects, "ads": ads}


def _money(x, cur):
    return f"{cur} {x:,.0f}" if float(x).is_integer() else f"{cur} {x:,.2f}"


def build_pdf(path, client, y, mo, data):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    brand = colors.HexColor("#4f46e5")
    ss = getSampleStyleSheet()
    norm = ParagraphStyle("n", parent=ss["Normal"], fontSize=10, leading=14)
    small = ParagraphStyle("s", parent=norm, fontSize=8.5, textColor=colors.HexColor("#666666"), leading=11)
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=22, textColor=brand, alignment=0, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=13, textColor=brand, spaceBefore=12, spaceAfter=4)
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    month = dt.date(y, mo, 1).strftime("%B %Y")
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Monthly report - {client['name']} - {month}", author=f"{BRAND} - {OWNER}")
    st = [Paragraph(f"{esc(BRAND)}", ParagraphStyle("b", parent=norm, fontSize=11, textColor=brand)),
          Paragraph("Monthly Report", h1),
          Paragraph(f"<b>{esc(client['name'])}</b>" + (f" · {esc(client['site'])}" if client["site"] else "") + f" · {month}", norm),
          Paragraph(f"Prepared by {OWNER} · {EMAIL}", small), Spacer(1, 6)]
    inv = data["invoices"]
    issued = [i for i in inv if _span(y, mo)[0] <= i["ts"] < _span(y, mo)[1]]
    unpaid = [i for i in inv if not i["paid"]]
    today = dt.date.today().isoformat()
    cells = [["Jobs done", "Invoices this month", "Unpaid (all time)"],
             [str(len(data["work"])), str(len(issued)), str(len(unpaid))]]
    t = Table(cells, colWidths=[56 * mm] * 3)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff")), ("TEXTCOLOR", (0, 0), (-1, 0), brand),
                           ("FONTSIZE", (0, 0), (-1, 0), 8.5), ("FONTSIZE", (0, 1), (-1, 1), 18), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                           ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#c7d2fe")), ("TOPPADDING", (0, 1), (-1, 1), 8), ("BOTTOMPADDING", (0, 1), (-1, 1), 8)]))
    st += [t, Paragraph("Work done this month", h2)]
    if data["work"]:
        rows = [["Date", "Work", "Result"]] + [[dt.datetime.fromtimestamp(w["ts"], BD).strftime("%d %b"), Paragraph(esc(w["what"]), small),
                                                 Paragraph(("" if w["ok"] else "(failed) ") + esc(w["result"]), small)] for w in data["work"][:40]]
        wt = Table(rows, colWidths=[18 * mm, 80 * mm, 76 * mm], repeatRows=1)
        wt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), brand), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                                ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0"))]))
        st.append(wt)
    else:
        st.append(Paragraph("No work for this client was recorded in DreamOS this month.", norm))
    st.append(Paragraph("Invoices", h2))
    if inv:
        rows = [["No", "Date", "Amount", "Due", "Status"]]
        for i in sorted(inv, key=lambda x: x["ts"]):
            late = (not i["paid"]) and i["due"] and i["due"] < today
            rows.append([i["no"], i["date"], _money(i["amount"], i["cur"]), i["due"] or "-", "Paid" if i["paid"] else ("OVERDUE" if late else "Unpaid")])
        it = Table(rows, colWidths=[40 * mm, 28 * mm, 40 * mm, 30 * mm, 30 * mm], repeatRows=1)
        it.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), brand), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                                ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0"))]))
        st.append(it)
        tot = {}
        for i in unpaid:
            tot[i["cur"]] = tot.get(i["cur"], 0) + i["amount"]
        if tot:
            st.append(Paragraph("<b>Outstanding:</b> " + ", ".join(_money(v, k) for k, v in tot.items()), norm))
    else:
        st.append(Paragraph("No invoices recorded for this month.", norm))
    if data["projects"]:
        st.append(Paragraph("Projects", h2))
        st.append(Table([["Project", "Status", "Due"]] + [[Paragraph(esc(p["name"]), small), p["status"], p["due"] or "-"] for p in data["projects"]],
                        colWidths=[100 * mm, 35 * mm, 35 * mm], style=TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff")), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                                                                                  ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0"))])))
    st.append(Paragraph("Ads", h2))
    ads = data["ads"]
    if ads and ads["days"]:
        st.append(Paragraph(f"Spend {ads['spend']:,.0f} · Clicks {ads['clicks']:,.0f} · Results {ads['conversions']:,.0f}"
                            + (f" · Cost per result {ads['spend'] / ads['conversions']:,.1f}" if ads["conversions"] else "") + f" ({ads['days']} days recorded)", norm))
    else:
        st.append(Paragraph("No ad numbers recorded for this month.", norm))
    st += [Spacer(1, 10), Paragraph(f"This report lists only what was recorded in {BRAND}'s DreamOS. Generated {time.strftime('%d %b %Y')}.", small)]
    doc.build(st)


def run(ctx, arg):
    cname, y, mo = parse_month(arg)
    c = clients.find(ctx.ws_id, cname)
    if not c:
        return f"Client '{cname}' nai. `clients` bole list dekho ba `client add: …`."
    try:
        import reportlab  # noqa: F401
    except ImportError:
        return "PDF library (reportlab) nei: `pip install reportlab` kore abar bolo."
    data = collect(ctx.ws_id, c, y, mo)
    d = db.DATA / f"ws{ctx.ws_id}" / "reports"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"client-report-{re.sub(r'[^a-z0-9]+', '-', c['name'].lower()).strip('-')}-{y}-{mo:02d}.pdf"
    build_pdf(path, c, y, mo, data)
    inv = data["invoices"]
    return (f"📄 {c['name']} — {dt.date(y, mo, 1):%B %Y} report ready: {len(data['work'])} ta kaj, {len(inv)} ta invoice"
            f"{', ads ' + str(data['ads']['days']) + ' din' if data['ads'] and data['ads']['days'] else ''}.\n"
            "Shob number DreamOS-er record theke (AI banay ni). Pathanor age ekbar dekhe nao — ami pathai na.\n\n[[details]]\n[[path:" + str(path) + "]]")
