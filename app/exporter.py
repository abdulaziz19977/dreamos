"""Export your DreamOS business data to a spreadsheet — opens in Excel and Google Sheets.

  export leads | licences | invoices | clients | ranks | metrics | all   [csv]

Default is one .xlsx (header row, frozen, auto column width, numbers as real numbers). `csv` writes one CSV per sheet instead.
Google Sheets: DreamOS has no Google login, so upload/open the .xlsx from Google Drive (Drive → New → File upload → Open with Google Sheets).
Read-only on your data; the file lands in DreamOS's data folder and is handed to you."""
import csv
import json
import re
import time
from pathlib import Path

from . import db

WHAT = ("leads", "licences", "invoices", "clients", "ranks", "metrics")


def _records(ws_id, kind):
    from . import trackers
    trackers.ensure()
    out = []
    for r in db.q("SELECT * FROM records WHERE ws_id=? AND kind=? ORDER BY id", (ws_id, kind)):
        try:
            r["d"] = json.loads(r["data"] or "{}")
        except Exception:
            r["d"] = {}
        out.append(r)
    return out


def _date(ts):
    try:
        return time.strftime("%Y-%m-%d", time.localtime(float(ts))) if ts else ""
    except Exception:
        return ""


def _num(x):
    try:
        return float(str(x).replace(",", ""))
    except Exception:
        return x if x not in (None,) else ""


def sheet_leads(ws_id):
    rows = []
    for r in _records(ws_id, "lead"):
        d = r["d"]
        notes = d.get("notes") or []
        rows.append([r["id"], d.get("name") or r["title"], r["status"], len(notes), "; ".join(str(n) for n in notes[-3:]), _date(d.get("last") or r["ts"]), _date(r["ts"])])
    return ["ID", "Name", "Stage", "Notes (count)", "Latest notes", "Last activity", "Added"], rows


def sheet_licences(ws_id):
    rows = []
    for r in _records(ws_id, "licence"):
        d = r["d"]
        rows.append([r["id"], d.get("product", ""), d.get("customer", ""), _num(d.get("amount")), d.get("expires", ""), r["status"], _date(r["ts"])])
    return ["ID", "Product", "Customer", "Amount", "Expires", "Status", "Added"], rows


def sheet_invoices(ws_id):
    rows = []
    for r in _records(ws_id, "invoice"):
        d = r["d"]
        rows.append([d.get("no", ""), d.get("customer", ""), _num(d.get("amount")), d.get("currency", "BDT"), d.get("due", ""), r["status"], d.get("desc", ""), _date(r["ts"])])
    try:
        from . import clients
        clients.ensure()
        for r in db.q("SELECT i.id, i.amount, i.currency, i.due, i.status, i.ts, c.name client FROM invoices i JOIN clients c ON c.id=i.client_id "
                      "WHERE c.ws_id IN (?,0) ORDER BY i.id", (ws_id,)):
            rows.append([f"#{r['id']}", r["client"], _num(r["amount"]), r["currency"], r["due"], r["status"], "", _date(r["ts"])])
    except Exception:
        pass
    return ["Invoice", "Customer", "Amount", "Currency", "Due", "Status", "Description", "Created"], rows


def sheet_clients(ws_id):
    from . import clients
    clients.ensure()
    rows = [[r["id"], r["name"], r["site"], r["email"], r["notes"], _date(r["ts"])]
            for r in db.q("SELECT * FROM clients WHERE ws_id IN (?,0) ORDER BY id", (ws_id,))]
    return ["ID", "Name", "Site", "Email", "Notes", "Added"], rows


def sheet_ranks(ws_id):
    from . import market
    market.ensure()
    rows = [[r["site"], r["keyword"], r["pos"] if r["pos"] else "", _date(r["ts"])]
            for r in db.q("SELECT * FROM rank_hist WHERE ws_id=? ORDER BY ts, id", (ws_id,))]
    return ["Site", "Keyword", "Position", "Date"], rows


def sheet_metrics(ws_id):
    from . import insights
    insights.ensure()
    rows = [[r["name"], r["value"], _date(r["ts"])] for r in db.q("SELECT * FROM metric_hist WHERE ws_id=? ORDER BY name, ts", (ws_id,))]
    return ["Metric", "Value", "Date"], rows


SHEETS = {"leads": sheet_leads, "licences": sheet_licences, "invoices": sheet_invoices, "clients": sheet_clients, "ranks": sheet_ranks, "metrics": sheet_metrics}


def _out_dir(ws_id):
    d = db.DATA / f"ws{ws_id}" / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_xlsx(path, sheets):
    """sheets: {name: (headers, rows)}"""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, (head, rows) in sheets.items():
        ws = wb.create_sheet(name[:31])
        ws.append(head)
        for r in rows:
            ws.append(["" if v is None else v for v in r])
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="4F46E5")
            c.alignment = Alignment(vertical="center")
        ws.freeze_panes = "A2"
        for i, col in enumerate(ws.columns, 1):
            w = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[get_column_letter(i)].width = min(max(w + 2, 8), 60)
    wb.save(str(path))


def write_csv(dirpath, stamp, sheets):
    made = []
    for name, (head, rows) in sheets.items():
        p = Path(dirpath) / f"{name}-{stamp}.csv"
        with open(p, "w", newline="", encoding="utf-8-sig") as f:      # utf-8-sig so Excel shows Bangla correctly
            w = csv.writer(f)
            w.writerow(head)
            w.writerows(rows)
        made.append(str(p))
    return made


def run(ctx, what, fmt="xlsx"):
    what = (what or "all").lower()
    names = list(WHAT) if what == "all" else [what]
    if any(n not in SHEETS for n in names):
        return "Ki export korbo? `export leads | licences | invoices | clients | ranks | metrics | all` (+ `csv`)."
    if not ctx.need("files.write", "exports", f"{what} spreadsheet-e export korbe (shudhu notun file, data bodlay na)"):
        return "DENIED"
    sheets = {n: SHEETS[n](ctx.ws_id) for n in names}
    total = sum(len(r) for _, r in sheets.values())
    stamp = time.strftime("%Y%m%d-%H%M%S")
    d = _out_dir(ctx.ws_id)
    if fmt == "csv":
        made = write_csv(d, stamp, sheets)
    else:
        p = d / f"dreamos-{what}-{stamp}.xlsx"
        try:
            write_xlsx(p, sheets)
            made = [str(p)]
        except ImportError:
            made = write_csv(d, stamp, sheets)
    lines = ", ".join(f"{n} {len(r)}" for n, (_, r) in sheets.items())
    if not total:
        return f"Export-er moto kono data nei ({lines}). Age `lead add`, `licence add`, `invoice pdf` ityadi diye data rakho."
    return (f"📊 Export ready — {total} row ({lines})\n\n[[details]]\n" + "\n".join(f"[[path:{m}]]" for m in made)
            + "\nGoogle Sheets-e: Drive-e upload kore 'Open with Google Sheets'. (DreamOS-er Google login nei, tai nijer theke Sheet-e likhte pari na.)")


def detect(text):
    m = re.match(r"^\s*export\s+(leads?|licen[cs]es?|invoices?|clients?|ranks?|rankings?|metrics?|all)(?:\s+(?:to\s+)?(xlsx|excel|csv|sheets?))?\s*$", text, re.I)
    if not m:
        return None
    w = m.group(1).lower()
    w = {"lead": "leads", "licence": "licences", "license": "licences", "licenses": "licences", "invoice": "invoices", "client": "clients",
         "rank": "ranks", "rankings": "ranks", "metric": "metrics"}.get(w, w)
    return ("export", w, "csv" if (m.group(2) or "").lower() == "csv" else "xlsx")
