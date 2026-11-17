"""Branded invoice PDF for DreamLance IT (Noman).

  invoice pdf <customer>: <item> <amount>; <item> <amount> [due 2026-12-05] [usd|aed|bdt]
  invoice pdf <customer> <amount> [for <what>]
  invoice pdf DLIT-2026-003            make the PDF again from a saved invoice
  invoice pay info: bKash 01XXXXXXXXX (Personal) / Bank … — printed on every invoice (set once)
  invoice mark DLIT-2026-003 paid      (after you checked the money really arrived)
Nothing is sent or charged: you get the PDF and send it yourself. Each invoice is saved with its number so `reconcile` can match payments."""
import json
import re
import time
from pathlib import Path

from . import db, trackers

BRAND = "DreamLance IT"
OWNER = "Noman"
EMAIL = "dreamlanceit@gmail.com"
SYMBOL = {"BDT": "BDT", "USD": "USD", "AED": "AED", "SAR": "SAR", "EUR": "EUR"}


def _money(x, cur):
    return f"{cur} {x:,.2f}".replace(".00", "") if float(x).is_integer() else f"{cur} {x:,.2f}"


def _out_dir(ws_id):
    d = db.DATA / f"ws{ws_id}" / "invoices"
    d.mkdir(parents=True, exist_ok=True)
    return d


def next_no(ws_id):
    trackers.ensure()
    n = db.q("SELECT COUNT(*) n FROM records WHERE ws_id=? AND kind='invoice'", (ws_id,), one=True)["n"] + 1
    return f"DLIT-{time.strftime('%Y')}-{n:03d}"


def parse_items(s):
    """'Logo design 5000; Hosting 2,000' -> [('Logo design', 5000.0), ('Hosting', 2000.0)]"""
    items = []
    for part in re.split(r"[;\n]|,(?=\s*[A-Za-z])", s):
        m = re.match(r"^\s*(.*?)\s*[:\-–]?\s*([\d][\d,]*(?:\.\d+)?)\s*(?:tk|taka|bdt|usd|aed|\$)?\s*$", part.strip(), re.I)
        if m and float(m.group(2).replace(",", "")) > 0:
            items.append((m.group(1).strip() or "Service", float(m.group(2).replace(",", ""))))
    return items


def parse_cmd(text):
    """-> dict(customer, items, due, currency) or error string"""
    t = text.strip()
    cur = "BDT"
    m = re.search(r"\b(usd|aed|bdt|sar|eur)\b\s*$", t, re.I)
    if m:
        cur, t = m.group(1).upper(), t[:m.start()].strip()
    due = ""
    m = re.search(r"\bdue\s+(\d{4}-\d{2}-\d{2})\s*$", t, re.I)
    if m:
        due, t = m.group(1), t[:m.start()].strip()
    m = re.search(r"\b(usd|aed|bdt|sar|eur)\b\s*$", t, re.I)       # currency may also come before "due"
    if m:
        cur, t = m.group(1).upper(), t[:m.start()].strip()
    if ":" in t:
        cust, rest = t.split(":", 1)
        items = parse_items(rest)
    else:
        m = re.match(r"^(.+?)\s+([\d][\d,]*(?:\.\d+)?)(?:\s+for\s+(.+))?$", t, re.I)
        if not m:
            return "Format: `invoice pdf Rahim: Logo design 5000; Hosting 2000 due 2026-12-05` ba `invoice pdf Rahim 5000 for Logo`"
        cust, items = m.group(1), [((m.group(3) or "Service").strip(), float(m.group(2).replace(",", "")))]
    cust = cust.strip()
    if not cust or not items:
        return "Customer-er naam ar kom-pokkhe ekta item+amount lagbe: `invoice pdf Rahim: Logo 5000`"
    return {"customer": cust, "items": items, "due": due, "currency": cur}


def pay_info():
    return (db.get_setting("invoice_pay_info") or "").strip()


def render_pdf(path, inv):
    """inv: {no, date, due, customer, items:[(desc, amt)], currency, status}. Writes a PDF (reportlab) -> path. Raises ImportError if missing."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    brand = colors.HexColor("#4f46e5")
    ss = getSampleStyleSheet()
    small = ParagraphStyle("s", parent=ss["Normal"], fontSize=9, textColor=colors.HexColor("#555555"), leading=12)
    norm = ParagraphStyle("n", parent=ss["Normal"], fontSize=10, leading=14)
    h1 = ParagraphStyle("h", parent=ss["Title"], fontSize=26, textColor=brand, alignment=0, spaceAfter=2)
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                            title=f"Invoice {inv['no']}", author=f"{BRAND} — {OWNER}")
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    cur = inv["currency"]
    story = []
    head = Table([[Paragraph(f"<b>{BRAND}</b>", ParagraphStyle("b", parent=norm, fontSize=15, textColor=brand)),
                   Paragraph("INVOICE", ParagraphStyle("i", parent=h1, alignment=2))]], colWidths=[95 * mm, 75 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [head, Paragraph(f"{OWNER} · {EMAIL}", small), Spacer(1, 8 * mm)]
    meta = [[Paragraph("<b>Bill to</b>", small), Paragraph("<b>Invoice no</b>", small), Paragraph("<b>Date</b>", small), Paragraph("<b>Due</b>", small)],
            [Paragraph(esc(inv["customer"]), norm), Paragraph(esc(inv["no"]), norm), Paragraph(esc(inv["date"]), norm), Paragraph(esc(inv.get("due") or "On receipt"), norm)]]
    mt = Table(meta, colWidths=[70 * mm, 40 * mm, 30 * mm, 30 * mm])
    mt.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.HexColor("#dddddd")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [mt, Spacer(1, 8 * mm)]
    rows = [["#", "Description", "Amount"]]
    total = 0.0
    for i, (d, a) in enumerate(inv["items"], 1):
        rows.append([str(i), Paragraph(esc(d), norm), _money(a, cur)])
        total += a
    right = ParagraphStyle("r", parent=norm, alignment=2)
    rows.append(["", Paragraph("<b>Total</b>", norm), Paragraph(f"<b>{_money(total, cur)}</b>", right)])
    tb = Table(rows, colWidths=[12 * mm, 108 * mm, 50 * mm])
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), brand), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#f6f6fb")]),
                            ("LINEABOVE", (0, -1), (-1, -1), 1, brand), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 6),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story += [tb, Spacer(1, 10 * mm)]
    pi = pay_info()
    story.append(Paragraph("<b>Payment details</b>", norm))
    story.append(Paragraph(esc(pi) if pi else f"Please contact {EMAIL} for payment details.", small))
    if inv.get("status") == "paid":
        story += [Spacer(1, 6 * mm), Paragraph("<b>PAID — thank you!</b>", ParagraphStyle("p", parent=norm, textColor=colors.HexColor("#15803d"), fontSize=13))]
    story += [Spacer(1, 14 * mm), Paragraph(f"Thank you for your business. — {OWNER}, {BRAND}", small)]
    doc.build(story)
    return total


def render_docx(path, inv):
    import docx
    d = docx.Document()
    d.add_heading(f"{BRAND} — INVOICE", 0)
    d.add_paragraph(f"{OWNER} · {EMAIL}\nInvoice no: {inv['no']}   Date: {inv['date']}   Due: {inv.get('due') or 'On receipt'}\nBill to: {inv['customer']}")
    t = d.add_table(rows=1, cols=3)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text, t.rows[0].cells[2].text = "#", "Description", "Amount"
    total = 0.0
    for i, (desc, a) in enumerate(inv["items"], 1):
        c = t.add_row().cells
        c[0].text, c[1].text, c[2].text = str(i), desc, _money(a, inv["currency"])
        total += a
    d.add_paragraph(f"Total: {_money(total, inv['currency'])}")
    d.add_paragraph("Payment: " + (pay_info() or f"contact {EMAIL}"))
    d.save(str(path))
    return total


def make(ws_id, inv, force_docx=False):
    """Write the file; -> (path, total, note)."""
    base = _out_dir(ws_id) / f"invoice-{inv['no']}"
    if not force_docx:
        try:
            tot = render_pdf(base.with_suffix(".pdf"), inv)
            return str(base.with_suffix(".pdf")), tot, ""
        except ImportError:
            pass
    tot = render_docx(base.with_suffix(".docx"), inv)
    return str(base.with_suffix(".docx")), tot, "PDF library (reportlab) nei — Word file dilam. `pip install reportlab` dile PDF hobe."


def _save(ws_id, inv):
    total = sum(a for _, a in inv["items"])
    trackers._add(ws_id, "invoice", f"{inv['no']} — {inv['customer']}",
                  {"no": inv["no"], "customer": inv["customer"], "amount": total, "desc": "; ".join(d for d, _ in inv["items"]),
                   "kind": "Invoice", "items": inv["items"], "currency": inv["currency"], "due": inv.get("due", ""), "date": inv["date"]}, "draft")


def _load(ws_id, no):
    trackers.ensure()
    for r in db.q("SELECT * FROM records WHERE ws_id=? AND kind='invoice' ORDER BY id DESC", (ws_id,)):
        try:
            d = json.loads(r["data"] or "{}")
        except Exception:
            continue
        if (d.get("no") or "").upper() == no.upper():
            return r, d
    return None, None


def create(ctx, text):
    p = parse_cmd(text)
    if isinstance(p, str):
        return p
    if not ctx.need("files.write", "invoices", f"'{p['customer']}'-er invoice PDF banabe (shudhu file, kichu pathay na)"):
        return "DENIED"
    inv = {"no": next_no(ctx.ws_id), "date": time.strftime("%d %b %Y"), "due": p["due"], "customer": p["customer"], "items": p["items"],
           "currency": p["currency"], "status": "draft"}
    path, total, note = make(ctx.ws_id, inv)
    _save(ctx.ws_id, inv)
    extra = "" if pay_info() else "\n💡 Payment line-e tomar bKash/bank detail boshate: `invoice pay info: bKash 01XXXXXXXXX (Personal)` (ekbar dilei hobe)."
    return (f"🧾 Invoice {inv['no']} ready — {inv['customer']}, {_money(total, inv['currency'])}" + (f", due {inv['due']}" if inv["due"] else "")
            + (f"\nℹ️ {note}" if note else "") + extra + f"\n\n[[details]]\n[[path:{path}]]\nPathanor age ekbar dekhe nao — ami pathai na.")


def regenerate(ctx, no):
    r, d = _load(ctx.ws_id, no)
    if not d:
        return f"'{no}' naame invoice nei. `invoices` dekho."
    if not ctx.need("files.write", "invoices", f"{no} invoice abar file-e banabe"):
        return "DENIED"
    inv = {"no": d["no"], "date": d.get("date") or time.strftime("%d %b %Y"), "due": d.get("due", ""), "customer": d["customer"],
           "items": [tuple(x) for x in (d.get("items") or [(d.get("desc") or "Service", float(d.get("amount") or 0))])],
           "currency": d.get("currency", "BDT"), "status": "paid" if r["status"] == "paid" else "draft"}
    path, total, note = make(ctx.ws_id, inv)
    return f"🧾 {no} abar toiri ({_money(total, inv['currency'])}){' — ' + note if note else ''}\n\n[[details]]\n[[path:{path}]]"


def mark_paid(ctx, no):
    r, d = _load(ctx.ws_id, no)
    if not d:
        return f"'{no}' naame invoice nei."
    db.x("UPDATE records SET status='paid' WHERE id=?", (r["id"],))
    return f"✅ {no} ({d['customer']}) paid hishebe mark holo. `invoice pdf {no}` dile ‘PAID’ stamp-shoho notun PDF pabe."


def set_pay_info(text):
    db.set_setting("invoice_pay_info", text.strip()[:400])
    return "✅ Payment detail save — ekhon theke shob invoice PDF-e thakbe."


def detect(text):
    m = re.match(r"^\s*invoice\s+pay\s+info\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("invoice_payinfo", m.group(1).strip())
    m = re.match(r"^\s*invoice\s+mark\s+(DLIT-\d{4}-\d+)\s+paid\s*$", text, re.I)
    if m:
        return ("invoice_mark", m.group(1).upper())
    m = re.match(r"^\s*invoice\s+pdf\s+(DLIT-\d{4}-\d+)\s*$", text, re.I)
    if m:
        return ("invoice_regen", m.group(1).upper())
    m = re.match(r"^\s*invoice\s+pdf\s+(.+)$", text, re.I | re.S)
    if m:
        return ("invoice_pdf", m.group(1).strip())
    return None
