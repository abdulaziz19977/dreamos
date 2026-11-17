"""Payment reconcile — match a bKash / Nagad / bank statement CSV against your unpaid invoices.

  reconcile <statement.csv>

Reads the CSV (any column order; it finds Date / TrxID / Amount / Sender-or-Reference / Status by the header words), keeps only money
RECEIVED (completed credits), and matches each payment to an unpaid invoice (from `invoice add:` and `invoice pdf`):
  ✅ sure       same amount AND the customer's name/number/invoice no appears in the sender/reference
  🟡 maybe      same amount only (several invoices with that amount, or the name is not in the statement)
  ❓ no invoice a payment that matches nothing (maybe an advance or a new customer)
  ⏳ unpaid     invoices that no payment matched
It never marks anything paid by itself — it gives you the exact command (`invoice paid 12` / `invoice mark DLIT-… paid`) after YOU check."""
import csv
import io
import json
import re
from pathlib import Path

from . import db, trackers

H_AMOUNT = ("credit", "received", "amount", "cr", "deposit", "in")
H_DEBIT = ("debit", "withdraw", "paid out", "dr")
H_TRX = ("trxid", "trx id", "txn", "transaction id", "transactionid", "reference no", "txnid")
H_WHO = ("counterparty", "sender", "from", "name", "reference", "note", "details", "description", "narration", "merchant", "account", "msisdn", "number")
H_DATE = ("date", "time", "datetime", "completed")
H_STATUS = ("status", "state")


def parse_amount(s):
    s = str(s or "").strip().replace("৳", "").replace(",", "")
    s = re.sub(r"(?i)\b(tk|bdt|taka)\b", "", s).strip()
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    m = re.search(r"\d+(?:\.\d+)?", s)
    if not m:
        return None
    v = float(m.group(0))
    return -v if neg else v


def _col(headers, words):
    hl = [h.strip().lower() for h in headers]
    for w in words:                                   # exact header first, then "contains"
        for i, h in enumerate(hl):
            if h == w:
                return i
    for w in words:
        for i, h in enumerate(hl):
            if len(w) > 3 and w in h:
                return i
    return None


def read_statement(text):
    """-> (payments[list of dict], notes[list]). payments: {date, trx, who, amount, row}"""
    text = text.lstrip("﻿")
    lines = text.splitlines()
    hi = next((i for i, ln in enumerate(lines[:30]) if sum(w in ln.lower() for w in ("amount", "credit", "trx", "date", "status", "debit")) >= 2), None)
    if hi is None:
        return [], ["Header line pelam na (Date/TrxID/Amount/Credit column dhorte parlam na). bKash app/merchant portal-er CSV export dao."]
    sample = "\n".join(lines[hi:hi + 5])
    delim = ";" if sample.count(";") > sample.count(",") else ("\t" if sample.count("\t") > sample.count(",") else ",")
    rows = list(csv.reader(io.StringIO("\n".join(lines[hi:])), delimiter=delim))
    headers, body = rows[0], [r for r in rows[1:] if any(c.strip() for c in r)]
    ci_credit = _col(headers, ("credit", "received", "deposit", "cr"))
    ci_amount = _col(headers, ("amount",)) if ci_credit is None else ci_credit
    ci_debit = _col(headers, H_DEBIT)
    ci_trx, ci_date, ci_status = _col(headers, H_TRX), _col(headers, H_DATE), _col(headers, H_STATUS)
    who_cols = [i for i, h in enumerate(headers) if any(w in h.strip().lower() for w in H_WHO) and i not in (ci_amount, ci_debit, ci_trx, ci_date, ci_status)]
    notes = []
    if ci_amount is None:
        return [], ["Amount/Credit column pai ni."]
    pays = []
    for r in body:
        get = lambda i: (r[i].strip() if i is not None and i < len(r) else "")
        if ci_status is not None and get(ci_status) and not re.search(r"(?i)complet|success|done|paid|received", get(ci_status)):
            continue
        amt = parse_amount(get(ci_amount))
        if amt is None or amt <= 0:
            continue
        if ci_credit is None and ci_debit is None:       # single signed "Amount" column: only positives count as received
            pass
        if ci_debit is not None and (parse_amount(get(ci_debit)) or 0) > 0 and ci_credit is not None and amt <= 0:
            continue
        pays.append({"date": get(ci_date), "trx": get(ci_trx), "who": " ".join(get(i) for i in who_cols).strip(), "amount": amt})
    if ci_credit is None and ci_debit is None:
        notes.append("Credit/Debit alada column nei — shudhu positive amount-ke 'received' dhorlam. Tumi ekbar milie nio.")
    return pays, notes


def open_invoices(ws_id):
    """-> list of {src, id, label, customer, amount, currency}"""
    out = []
    try:
        from . import clients
        clients.ensure()
        for r in db.q("SELECT i.id, i.amount, i.currency, c.name client FROM invoices i JOIN clients c ON c.id=i.client_id "
                      "WHERE c.ws_id IN (?,0) AND i.status='unpaid'", (ws_id,)):
            out.append({"src": "client", "id": r["id"], "label": f"#{r['id']}", "customer": r["client"], "amount": float(r["amount"]), "currency": r["currency"],
                        "cmd": f"invoice paid {r['id']}"})
    except Exception:
        pass
    trackers.ensure()
    for r in db.q("SELECT * FROM records WHERE ws_id=? AND kind='invoice' AND status<>'paid'", (ws_id,)):
        try:
            d = json.loads(r["data"] or "{}")
        except Exception:
            continue
        if d.get("kind", "Invoice") != "Invoice" or not d.get("no"):
            continue
        try:
            amt = float(str(d.get("amount")).replace(",", ""))
        except Exception:
            continue
        out.append({"src": "draft", "id": r["id"], "label": d["no"], "customer": d.get("customer", ""), "amount": amt, "currency": d.get("currency", "BDT"),
                    "cmd": f"invoice mark {d['no']} paid"})
    return out


def _norm(s):
    return re.sub(r"[^a-z0-9ঀ-৿]+", " ", (s or "").lower()).strip()


def name_hit(customer, who):
    """True when the customer's name (any word >=3 letters) or the invoice number appears in the sender/reference text."""
    w = _norm(who)
    if not w:
        return False
    cn = _norm(customer)
    if cn and cn in w:
        return True
    return any(len(tok) >= 3 and tok in w.split() for tok in cn.split())


def match(payments, invoices):
    """-> dict(sure=[(pay, inv)], maybe=[(pay, [inv..])], orphan=[pay], unpaid=[inv])"""
    used, sure, maybe, orphan = set(), [], [], []
    for p in sorted(payments, key=lambda x: -x["amount"]):
        cands = [i for i in invoices if (i["src"], i["id"]) not in used and abs(i["amount"] - p["amount"]) < 0.01]
        ref_hit = [i for i in invoices if (i["src"], i["id"]) not in used and re.search(re.escape(i["label"]), p["who"], re.I) and i["src"] == "draft"]
        if ref_hit and abs(ref_hit[0]["amount"] - p["amount"]) < 0.01:
            used.add((ref_hit[0]["src"], ref_hit[0]["id"])); sure.append((p, ref_hit[0])); continue
        named = [i for i in cands if name_hit(i["customer"], p["who"])]
        if len(named) == 1:
            used.add((named[0]["src"], named[0]["id"])); sure.append((p, named[0]))
        elif cands:
            maybe.append((p, cands))
        else:
            orphan.append(p)
    unpaid = [i for i in invoices if (i["src"], i["id"]) not in used]
    return {"sure": sure, "maybe": maybe, "orphan": orphan, "unpaid": unpaid}


def render(res, n_pay, notes=()):
    f = lambda p: f"{p['amount']:,.0f} · {p['who'][:30] or '—'} · {p['trx'] or '—'} · {p['date'][:16]}"
    out = [f"💳 Reconcile — {n_pay} ta received payment, {len(res['sure'])} sure, {len(res['maybe'])} maybe, {len(res['orphan'])} unmatched"]
    if res["sure"]:
        out.append("\n✅ Sure (taka + naam/ref mile geche):")
        out += [f"• {f(p)}  →  {i['customer']} {i['label']} ({i['amount']:,.0f} {i['currency']})   ⟶ `{i['cmd']}`" for p, i in res["sure"]]
    if res["maybe"]:
        out.append("\n🟡 Maybe (shudhu taka mile, naam na — tumi dekho):")
        for p, cs in res["maybe"]:
            out.append(f"• {f(p)}  →  " + " / ".join(f"{c['customer']} {c['label']}" for c in cs[:4]))
    if res["orphan"]:
        out.append("\n❓ Kono invoice-er sathe mile ni:")
        out += [f"• {f(p)}" for p in res["orphan"][:15]]
    if res["unpaid"]:
        out.append("\n⏳ Ekhono unpaid:")
        out += [f"• {i['customer']} {i['label']} — {i['amount']:,.0f} {i['currency']}" for i in res["unpaid"][:20]]
    out += [f"ℹ️ {n}" for n in notes]
    out.append("\nAmi nijer theke kichu 'paid' kori ni — upor-er command gulo tumi dekhe chalaio.")
    return "\n".join(out)


def run(ctx, path):
    p = Path(path.strip().strip('"')).expanduser()
    if not p.is_file():
        return f"'{path}' file nei. bKash/Nagad statement CSV-r path dao (ba file attach koro)."
    if not ctx.need("files.read", str(p), "payment statement CSV porbe (kichu bodlay na)"):
        return "DENIED"
    try:
        text = p.read_text(encoding="utf-8-sig", errors="replace")
    except Exception as ex:
        return f"File porte parlam na: {str(ex)[:120]}"
    pays, notes = read_statement(text)
    if not pays:
        return "Kono received payment pelam na. " + " ".join(notes)
    inv = open_invoices(ctx.ws_id)
    if not inv:
        return render({"sure": [], "maybe": [], "orphan": pays, "unpaid": []}, len(pays), notes + ["Kono unpaid invoice nei — `invoice add:` ba `invoice pdf` age."])
    return render(match(pays, inv), len(pays), notes)


def detect(text):
    m = re.match(r"^\s*reconcile\s+(.+\.(?:csv|txt|tsv))\s*$", text, re.I)
    if m:
        return ("reconcile", m.group(1).strip().strip('"'))
    return None
