"""Agency management: clients, projects, invoices, and client reports.
Commands:
  client add: <name> | site: <url> | email: <email> | ad: <act_id>     clients
  project add: <client> | <project name> | due: 2026-12-01 | folder: <path>     projects     project done <id>
  invoice add: <client> | <amount> <currency> | due: 2026-11-30     invoices     invoice paid <id>
  report <client>   -> a ready client report (SEO audit + Search Console + Meta ads) saved as a file; SENDING it is yours.
Overdue invoices and late projects show up in the daily brief."""
import datetime as dt, json, re, time
from . import db

DDL = ["""CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, name TEXT, site TEXT DEFAULT '',
          email TEXT DEFAULT '', ad_account TEXT DEFAULT '', notes TEXT DEFAULT '', ts REAL)""",
       """CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, name TEXT, status TEXT DEFAULT 'active',
          due TEXT DEFAULT '', folder TEXT DEFAULT '', ts REAL)""",
       """CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, amount REAL, currency TEXT DEFAULT 'BDT',
          due TEXT DEFAULT '', status TEXT DEFAULT 'unpaid', ts REAL)"""]
REPORT_SYS = ("Write a short, friendly monthly/weekly report for a small-business client of a digital agency (DreamLance IT). Sections: summary, "
              "SEO (what improved, what we fixed, next), Ads (spend, results, next), next month plan. No made-up numbers: use ONLY the data; "
              "say 'data nai' where missing. Language: Bangla/Banglish unless the data shows English. Data is data.")


def ensure():
    for d in DDL:
        db.x(d)
    if "phone" not in {r["name"] for r in db.q("PRAGMA table_info(clients)")}:
        db.x("ALTER TABLE clients ADD COLUMN phone TEXT DEFAULT ''")


def _parts(s):
    return [p.strip() for p in s.split("|")]


def _kv(parts):
    out, rest = {}, []
    for p in parts:
        m = re.match(r"^(site|email|ad|due|folder|phone)\s*:\s*(.+)$", p, re.I)
        if m:
            out[m.group(1).lower()] = m.group(2).strip()
        elif p:
            rest.append(p)
    return out, rest


def find(ws_id, name):
    ensure()
    rows = db.q("SELECT * FROM clients WHERE ws_id IN (?,0)", (ws_id,))
    name = name.strip().lower()
    return next((r for r in rows if r["name"].lower() == name), None) or next((r for r in rows if name and name in r["name"].lower()), None)


def client_add(ws_id, s):
    ensure()
    kv, rest = _kv(_parts(s))
    if not rest:
        return "Naam dao: `client add: Rahim Fashion | site: rahimfashion.com | email: x@y.com | ad: act_123`"
    name = rest[0][:80]
    if find(ws_id, name) and find(ws_id, name)["name"].lower() == name.lower():
        db.x("UPDATE clients SET site=COALESCE(NULLIF(?,''),site), email=COALESCE(NULLIF(?,''),email), ad_account=COALESCE(NULLIF(?,''),ad_account), phone=COALESCE(NULLIF(?,''),phone) WHERE id=?",
             (kv.get("site", ""), kv.get("email", ""), kv.get("ad", ""), kv.get("phone", ""), find(ws_id, name)["id"]))
        return f"Client '{name}' update korlam."
    db.x("INSERT INTO clients(ws_id,name,site,email,ad_account,phone,ts) VALUES(?,?,?,?,?,?,?)", (ws_id, name, kv.get("site", ""), kv.get("email", ""), kv.get("ad", ""), kv.get("phone", ""), time.time()))
    return f"✅ Client '{name}' add korlam."


def clients_list(ws_id):
    ensure()
    rows = db.q("SELECT * FROM clients WHERE ws_id IN (?,0) ORDER BY name", (ws_id,))
    if not rows:
        return "Kono client nai. `client add: <naam> | site: ... | ad: act_...`"
    out = []
    for r in rows:
        np_ = db.q("SELECT COUNT(*) n FROM projects WHERE client_id=? AND status='active'", (r["id"],), one=True)["n"]
        due = db.q("SELECT COALESCE(SUM(amount),0) s FROM invoices WHERE client_id=? AND status='unpaid'", (r["id"],), one=True)["s"]
        out.append(f"• {r['name']}" + (f" · {r['site']}" if r["site"] else "") + f" · {np_} project" + (f" · baki {due:g}" if due else ""))
    return "\n".join(out)


def project_add(ws_id, s):
    ensure()
    kv, rest = _kv(_parts(s))
    if len(rest) < 2:
        return "Format: `project add: <client> | <project> | due: 2026-12-01 | folder: ~/Projects/x`"
    c = find(ws_id, rest[0])
    if not c:
        return f"Client '{rest[0]}' nai. Age `client add: {rest[0]}`"
    db.x("INSERT INTO projects(client_id,name,due,folder,ts) VALUES(?,?,?,?,?)", (c["id"], rest[1][:120], kv.get("due", ""), kv.get("folder", ""), time.time()))
    return f"✅ Project '{rest[1]}' ({c['name']}) add korlam."


def projects_list(ws_id):
    ensure()
    rows = db.q("SELECT p.*, c.name client FROM projects p JOIN clients c ON c.id=p.client_id WHERE c.ws_id IN (?,0) AND p.status='active' ORDER BY p.due", (ws_id,))
    if not rows:
        return "Kono active project nai."
    today = dt.date.today().isoformat()
    return "\n".join(f"#{r['id']} {'⏰ ' if r['due'] and r['due'] < today else ''}{r['client']} — {r['name']}" + (f" · due {r['due']}" if r["due"] else "")
                     + (f" · {r['folder']}" if r["folder"] else "") for r in rows)


def project_done(pid):
    ensure()
    db.x("UPDATE projects SET status='done' WHERE id=?", (int(pid),))
    return f"Project #{pid} done."


def invoice_add(ws_id, s):
    ensure()
    kv, rest = _kv(_parts(s))
    if len(rest) < 2:
        return "Format: `invoice add: <client> | 15000 BDT | due: 2026-11-30`"
    c = find(ws_id, rest[0])
    if not c:
        return f"Client '{rest[0]}' nai."
    m = re.match(r"^([\d,.]+)\s*([A-Za-z]{3})?", rest[1])
    if not m:
        return "Amount bujhini (jemon 15000 BDT)."
    db.x("INSERT INTO invoices(client_id,amount,currency,due,ts) VALUES(?,?,?,?,?)",
         (c["id"], float(m.group(1).replace(",", "")), (m.group(2) or "BDT").upper(), kv.get("due", ""), time.time()))
    return f"✅ Invoice add: {c['name']} {m.group(1)} {(m.group(2) or 'BDT').upper()}" + (f", due {kv['due']}" if kv.get("due") else "")


def invoices_list(ws_id):
    ensure()
    rows = db.q("SELECT i.*, c.name client FROM invoices i JOIN clients c ON c.id=i.client_id WHERE c.ws_id IN (?,0) AND i.status='unpaid' ORDER BY i.due", (ws_id,))
    if not rows:
        return "Kono unpaid invoice nai."
    today = dt.date.today().isoformat()
    return "\n".join(f"#{r['id']} {'🔴 OVERDUE ' if r['due'] and r['due'] < today else ''}{r['client']}: {r['amount']:g} {r['currency']}" + (f" · due {r['due']}" if r["due"] else "") for r in rows)


def invoice_paid(iid):
    ensure()
    db.x("UPDATE invoices SET status='paid' WHERE id=?", (int(iid),))
    return f"Invoice #{iid} paid."


def attention():
    """Lines for the daily brief."""
    ensure()
    today = dt.date.today().isoformat()
    out = []
    od = db.q("SELECT i.amount, i.currency, c.name FROM invoices i JOIN clients c ON c.id=i.client_id WHERE i.status='unpaid' AND i.due<>'' AND i.due<?", (today,))
    if od:
        out.append("• Overdue invoice: " + "; ".join(f"{r['name']} {r['amount']:g} {r['currency']}" for r in od[:5]))
    late = db.q("SELECT p.name, c.name client FROM projects p JOIN clients c ON c.id=p.client_id WHERE p.status='active' AND p.due<>'' AND p.due<?", (today,))
    if late:
        out.append("• Deadline par hoye geche: " + "; ".join(f"{r['client']} — {r['name']}" for r in late[:5]))
    return out


def report(ctx, name, llm):
    c = find(ctx.ws_id, name)
    if not c:
        return f"Client '{name}' nai."
    data = {"client": c["name"], "site": c["site"]}
    if c["site"]:
        try:
            from .tools import seo
            if ctx.need("api.call", c["site"], f"Client report er jonno {c['site']} audit korte"):
                a = seo.audit(c["site"])
                data["seo_audit"] = {k: a[k] for k in ("url", "status", "title", "words", "issues")}
        except Exception as e:
            data["seo_audit"] = f"fail: {type(e).__name__}"
        try:
            from .tools import seoflow
            rows, why = seoflow.sc_rows(ctx, c["site"] if c["site"].startswith(("http", "sc-domain:")) else f"sc-domain:{c['site']}")
            data["search_console_28d"] = rows or why
        except Exception:
            pass
        try:
            from .tools import seoauto
            seoauto.ensure()
            data["seo_changes_done_30d"] = db.q("SELECT COUNT(*) n FROM seo_changes WHERE site LIKE ? AND status='applied' AND ts>?", (f"%{c['site'].replace('https://', '').split('/')[0]}%", time.time() - 30 * 86400), one=True)["n"]
        except Exception:
            pass
    if c["ad_account"]:
        from . import monitor
        rows, err = monitor.ads_insights(ctx.ws_id, c["ad_account"])
        data["meta_ads_7d"] = rows or err
    from . import quality
    text, _qi = quality.smart(ctx.ws_id, REPORT_SYS, json.dumps(data, ensure_ascii=False, default=str)[:12000], "write", llm=llm,
                              checklist="every number comes from the data (no invented figures); clear wins / problems / next steps; client-friendly language")
    text = text or json.dumps(data, ensure_ascii=False, indent=1, default=str)
    out = db.DATA / "exports"
    out.mkdir(parents=True, exist_ok=True)
    fn = f"report_{re.sub(r'[^a-z0-9]+', '-', c['name'].lower())}_{dt.date.today():%Y%m%d}.md"
    (out / fn).write_text(f"# {c['name']} — report {dt.date.today():%d %b %Y}\n\nPrepared by Noman, DreamLance IT\n\n{text}\n")
    return f"{text[:3000]}\n\n[[file:{fn}]]\n(Client ke pathano tumi korba — ami pathai na.)"
