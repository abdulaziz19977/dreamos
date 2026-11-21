"""Crash log + bug report — when something breaks, DreamOS keeps the real technical reason and can hand it over in one file.

  errors                 the recent failures (grouped: same error = one line with a count)
  error <id>             the full technical trace of one
  bug report             writes ONE file (data/reports/bugreport-….md) with: version, Windows/Linux + Python version, the real self-test result,
                         the last failures with traces, and the last 150 log lines. Download it and give it to Claude (or any developer) to get it fixed.
  errors clear

Recorded automatically: a run that ended in an error, and a server error on any page / API call. Before, only the one-line message was kept.
Privacy: the report contains NO chat messages, NO customer data, NO file contents. Emails, phone numbers, tokens and key-shaped strings are masked, your user folder
is written as ~, and secrets from Settings are never included. It is only written to your disk — nothing is uploaded or sent by DreamOS.
Honest limits: a trace shows where it broke, not always why; a problem that gives a wrong ANSWER without an error is not here (use 👎 / `mistake:` for those)."""
import hashlib
import os
import platform
import re
import sys
import time
import traceback
from pathlib import Path

from . import db

MAX = 300


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS crashes(id INTEGER PRIMARY KEY AUTOINCREMENT, sig TEXT UNIQUE, origin TEXT, kind TEXT, msg TEXT, trace TEXT, n INTEGER DEFAULT 1, ts REAL, last REAL, version TEXT)")


def scrub(s):
    s = str(s or "")
    try:
        home = str(Path.home())
        if len(home) > 3:
            s = s.replace(home, "~").replace(home.replace("\\", "/"), "~").replace(home.replace("\\", "\\\\"), "~")
    except Exception:
        pass
    try:
        from . import logwatch
        s = logwatch.mask(s)
    except Exception:
        pass
    return s


def version():
    try:
        return (Path(__file__).parent / "VERSION").read_text().strip()
    except Exception:
        return "?"


def capture(origin, exc, extra=""):
    """Store one failure (grouped by where it broke). Never raises. -> id or None"""
    try:
        ensure()
        tb = traceback.extract_tb(exc.__traceback__)
        ours = [f for f in tb if "dreamos" in f.filename.replace("\\", "/").lower() or "/app/" in f.filename.replace("\\", "/")]
        spot = (ours or list(tb) or [None])[-1]
        where = f"{Path(spot.filename).name}:{spot.lineno} {spot.name}" if spot else "?"
        kind = type(exc).__name__
        sig = hashlib.sha1(f"{kind}|{where}|{re.sub(r'[0-9]+', 'N', str(exc))[:80]}".encode()).hexdigest()[:16]
        trace = scrub("".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-4000:])
        now = time.time()
        old = db.q("SELECT id FROM crashes WHERE sig=?", (sig,), one=True)
        if old:
            db.x("UPDATE crashes SET n=n+1, last=?, trace=?, version=? WHERE id=?", (now, trace, version(), old["id"]))
            return old["id"]
        cid = db.x("INSERT INTO crashes(sig,origin,kind,msg,trace,ts,last,version) VALUES(?,?,?,?,?,?,?,?)",
                   (sig, scrub(f"{origin} {extra}".strip())[:160], kind, scrub(str(exc))[:400] + f"  @ {where}", trace, now, now, version()))
        n = db.q("SELECT COUNT(*) n FROM crashes", one=True)["n"]
        if n > MAX:
            db.x("DELETE FROM crashes WHERE id IN (SELECT id FROM crashes ORDER BY last LIMIT ?)", (n - MAX,))
        return cid
    except Exception:
        return None


def listing(limit=15):
    ensure()
    rows = db.q("SELECT * FROM crashes ORDER BY last DESC LIMIT ?", (limit,))
    if not rows:
        return "✅ Kono error record nai."
    return (f"🧯 Shesh error ({len(rows)} dhoroner):\n" + "\n".join(f"#{r['id']} ×{r['n']} · {time.strftime('%d %b %H:%M', time.localtime(r['last']))} · v{r['version']} · {r['kind']}: {r['msg'][:150]}" for r in rows)
            + "\n\n`error <id>` = puro trace · `bug report` = shob ek file-e\n\n[[chips:📄 Bug report banao|bug report;;🧪 Self-test|selftest]]")


def show(cid):
    ensure()
    r = db.q("SELECT * FROM crashes WHERE id=?", (int(cid),), one=True)
    return f"🧯 #{r['id']} {r['kind']} ×{r['n']} ({r['origin']}) v{r['version']}\n{r['msg']}\n```\n{r['trace'][-2500:]}\n```" if r else f"#{cid} nai."


def build(ctx):
    """-> (path, text) of the report file."""
    ensure()
    L = [f"# DreamOS bug report — {time.strftime('%Y-%m-%d %H:%M')}", "",
         f"- DreamOS: {version()}", f"- OS: {platform.system()} {platform.release()} ({platform.machine()})", f"- Python: {sys.version.split()[0]} ({'frozen' if getattr(sys, 'frozen', False) else Path(sys.executable).name})",
         f"- Port: {os.environ.get('DREAMOS_PORT', '8000')} · data folder size: {_size(db.DATA)} MB", ""]
    try:
        from . import selftest
        rows = selftest.collect(ctx)
        L += ["## Self-test (real, ekhon)", ""] + [f"- {st} {n}: {scrub(d)}" for n, st, d in rows if st != selftest.OK] + [f"- ✅ {sum(1 for r in rows if r[1] == selftest.OK)} ta check thik", ""]
    except Exception as e:
        L += [f"## Self-test chalano jay ni: {type(e).__name__}: {scrub(str(e))[:200]}", ""]
    rows = db.q("SELECT * FROM crashes ORDER BY last DESC LIMIT 15")
    L += [f"## Shesh error ({len(rows)})", ""]
    for r in rows:
        L += [f"### #{r['id']} {r['kind']} ×{r['n']} — {time.strftime('%d %b %H:%M', time.localtime(r['last']))} — v{r['version']} — {r['origin']}", r["msg"], "```", r["trace"][-2200:], "```", ""]
    try:
        from .log import tail
        L += ["## Log (shesh 150 line, masked)", "```", scrub(tail(150))[-14000:], "```"]
    except Exception:
        pass
    text = "\n".join(L)
    d = db.DATA / "reports"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"bugreport-{time.strftime('%Y%m%d-%H%M%S')}.md"
    p.write_text(text, encoding="utf-8")
    return p, text


def _size(p):
    try:
        return round(sum(f.stat().st_size for f in Path(p).rglob("*") if f.is_file()) / 1048576)
    except Exception:
        return "?"


RX = re.compile(r"^\s*(?:(bug\s*report|report\s+bug)|(errors?)\s*(clear|#?\d+)?)\s*$", re.I)


def detect(text):
    m = RX.match((text or "").strip())
    if not m:
        return None
    if m.group(1):
        return ("bugreport", "report", "")
    a = (m.group(3) or "").lstrip("#").lower()
    return ("bugreport", "clear" if a == "clear" else ("show" if a else "list"), a)


def run(ctx, sub, arg):
    ensure()
    if sub == "list":
        return listing()
    if sub == "show":
        return show(arg)
    if sub == "clear":
        n = db.q("SELECT COUNT(*) n FROM crashes", one=True)["n"]
        db.x("DELETE FROM crashes")
        return f"🧹 {n} ta error record muchlam."
    p, text = build(ctx)
    bad = text.count("- ❌")
    return (f"📄 Bug report ready ({len(text) // 1024 + 1} KB) — self-test-e ❌ {bad} ta, shesh error gulo trace shoho.\n"
            f"Ete chat / customer data / secret NEI (email, phone, token mask kora). File-ta download kore Claude-ke dao.\n\n[[path:{p}]]")
