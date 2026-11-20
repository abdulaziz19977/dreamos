"""Incoming webhooks — your other systems (EcomSuite, DreamSchool, a WooCommerce site, a server script) tell DreamOS that something happened.

  hook add <name> notify: Notun order #{order_id} — {total} taka ({customer.name})      -> a notification (DreamOS + Telegram if connected)
  hook add <name> task: Order #{order_id} pack koro                                      -> a task in your task list
  hook add <name> queue: sitecheck {site}                                                -> a job in the autonomous queue (runs only with permissions you already gave "always")
  hook list   ·   hook log <name>   ·   hook remove <name>   ·   hook test <name> {"order_id": 5}

`hook add` gives you the URL (…/hook/<name>) and a secret. The sender POSTs JSON with header  X-Hook-Secret: <secret>
(or, better, X-Hook-Signature: sha256=<HMAC-SHA256 of the raw body with the secret>).
Safety: the payload is DATA. It can only fill the {placeholders} of the text YOU wrote when you made the hook — it can never choose the action or the command.
Values are cut to 200 chars, line breaks removed, key-shaped strings masked. Wrong secret = 401 (constant-time compare); max 30 calls a minute per hook; body max 64 KB;
the secret is stored hashed (shown once). Every call is logged (last 100 per hook).
Honest limits: the sender must be able to reach this PC (same network, or your public_url / tunnel). A `queue` hook does nothing risky by itself — queue jobs run
unattended, so anything that needs a permission you did not give "always" is skipped."""
import hashlib
import hmac
import json
import re
import secrets
import time

from . import db

KINDS = ("notify", "task", "queue")
RATE, WINDOW, MAX_BODY = 30, 60, 64_000
_hits = {}


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS hooks(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, name TEXT UNIQUE, kind TEXT, template TEXT, secret_hash TEXT, secret_enc TEXT, calls INTEGER DEFAULT 0, ts REAL)")
    db.x("CREATE TABLE IF NOT EXISTS hook_log(id INTEGER PRIMARY KEY AUTOINCREMENT, hook TEXT, ts REAL, ok INTEGER, note TEXT)")


def _h(s):
    return hashlib.sha256(s.encode()).hexdigest()


def flatten(d, pre="", out=None, depth=0):
    out = {} if out is None else out
    if isinstance(d, dict) and depth < 4:
        for k, v in list(d.items())[:80]:
            flatten(v, f"{pre}{k}.", out, depth + 1)
    elif isinstance(d, list) and depth < 4:
        out[pre[:-1] + ".count"] = len(d)
        for i, v in enumerate(d[:5]):
            flatten(v, f"{pre}{i}.", out, depth + 1)
    else:
        out[pre[:-1]] = d
    return out


def clean(v):
    s = re.sub(r"[\r\n\t]+", " ", "" if v is None else str(v))
    s = re.sub(r"\[\[|\]\]|```", " ", s)[:200]
    try:
        from . import readconn
        s = readconn.mask(s)
    except Exception:
        pass
    return s


def render(template, payload):
    flat = flatten(payload if isinstance(payload, (dict, list)) else {})
    return re.sub(r"\{([\w.\-]{1,60})\}", lambda m: clean(flat[m.group(1)]) if m.group(1) in flat else "?", template)[:900]


def add(ws_id, name, kind, template):
    ensure()
    name = re.sub(r"[^\w-]", "", (name or "").lower())[:30]
    if not name or kind not in KINDS or len(template.strip()) < 3:
        return "Format: `hook add neworder notify: Notun order #{order_id} — {total} taka`  (notify | task | queue)"
    sec = secrets.token_urlsafe(24)
    from . import vault
    db.x("DELETE FROM hooks WHERE name=?", (name,))
    db.x("INSERT INTO hooks(ws_id,name,kind,template,secret_hash,secret_enc,ts) VALUES(?,?,?,?,?,?,?)", (ws_id, name, kind, template.strip()[:600], _h(sec), vault.enc(sec), time.time()))
    base = (db.get_setting("public_url", "") or f"http://<ei-PC-r-IP>:{__import__('os').environ.get('DREAMOS_PORT', '8000')}").rstrip("/")
    return (f"✅ Hook `{name}` ({kind}) ready.\nURL: `{base}/hook/{name}`\nSecret (EKBAR-i dekhacchi, ekhon-i copy koro): `{sec}`\n\n"
            f"Pathano: POST JSON, header `X-Hook-Secret: <secret>` (ba `X-Hook-Signature: sha256=<HMAC>`).\n"
            f"Example: `curl -X POST {base}/hook/{name} -H \"X-Hook-Secret: …\" -H \"Content-Type: application/json\" -d '{{\"order_id\": 5}}'`\n"
            f"Template: {template.strip()[:200]}")


def _rate_ok(name, now):
    q = [t for t in _hits.get(name, []) if now - t < WINDOW]
    if len(q) >= RATE:
        _hits[name] = q
        return False
    q.append(now)
    _hits[name] = q
    return True


def _log(name, ok, note):
    db.x("INSERT INTO hook_log(hook,ts,ok,note) VALUES(?,?,?,?)", (name, time.time(), 1 if ok else 0, note[:300]))
    db.x("DELETE FROM hook_log WHERE hook=? AND id NOT IN (SELECT id FROM hook_log WHERE hook=? ORDER BY id DESC LIMIT 100)", (name, name))


def fire(row, payload, notify):
    text = render(row["template"], payload)
    if row["kind"] == "notify":
        notify(f"DreamOS — {row['name']}", text)
    elif row["kind"] == "task":
        from . import tasks
        tasks.add(row["ws_id"], text)
    else:
        from . import queue_work
        queue_work.add(row["ws_id"], text)
    db.x("UPDATE hooks SET calls=calls+1 WHERE id=?", (row["id"],))
    return text


def receive(name, raw, headers, notify, now=None):
    """-> (http status, dict). Called by the /hook/<name> endpoint (no login — the secret is the login)."""
    ensure()
    now = now or time.time()
    name = re.sub(r"[^\w-]", "", (name or "").lower())[:30]
    row = db.q("SELECT * FROM hooks WHERE name=?", (name,), one=True)
    h = {k.lower(): v for k, v in (headers or {}).items()}
    if not _rate_ok(name or "?", now):
        return 429, {"error": "too many calls"}
    if len(raw or b"") > MAX_BODY:
        return 413, {"error": "body too large"}
    ok = False
    if row:
        sec_h = _h(h.get("x-hook-secret", "")) if h.get("x-hook-secret") else ""
        ok = bool(sec_h) and hmac.compare_digest(sec_h, row["secret_hash"])
        sig = h.get("x-hook-signature", "")
        if not ok and sig.startswith("sha256="):
            from . import vault
            try:
                want = hmac.new(vault.dec(row["secret_enc"]).encode(), raw or b"", hashlib.sha256).hexdigest()
                ok = hmac.compare_digest(sig[7:].strip().lower(), want)
            except Exception:
                ok = False
    if not ok:
        if row:
            _log(name, False, "wrong secret")
        return 401, {"error": "unauthorized"}
    try:
        payload = json.loads((raw or b"{}").decode("utf-8", "replace") or "{}")
    except Exception:
        _log(name, False, "invalid json")
        return 400, {"error": "invalid json"}
    try:
        text = fire(dict(row), payload, notify)
    except Exception as e:
        _log(name, False, f"{type(e).__name__}: {e}")
        return 500, {"error": "failed"}
    _log(name, True, text)
    return 200, {"ok": True}


RX = re.compile(r"^\s*(?:web)?hooks?\b\s*(.*)$", re.I | re.S)


def detect(text):
    t = (text or "").strip()
    m = RX.match(t)
    if not m or len(t) > 3000:
        return None
    rest = m.group(1).strip()
    if not rest or rest.lower() == "list":
        return ("hook", "list", "", "", "")
    a = re.match(r"^add\s+([\w-]+)\s+(notify|task|queue)\s*:\s*(.+)$", rest, re.I | re.S)
    if a:
        return ("hook", "add", a.group(1), a.group(2).lower(), a.group(3).strip())
    b = re.match(r"^(log|remove|rm|delete|test)\s+([\w-]+)\s*(.*)$", rest, re.I | re.S)
    if b:
        sub = b.group(1).lower()
        return ("hook", "remove" if sub in ("rm", "delete") else sub, b.group(2), "", b.group(3).strip())
    return ("hook", "help", "", "", "") if rest.lower().startswith("add") else None


def run(ctx, sub, name, kind, arg, notify=None):
    ensure()
    if sub == "add":
        if getattr(ctx, "unattended", False):
            return "⛔ Background kaje hook banai na."
        return add(ctx.ws_id, name, kind, arg)
    if sub == "help":
        return "Format: `hook add neworder notify: Notun order #{order_id} — {total} taka`  (notify | task | queue)"
    if sub == "list":
        rows = db.q("SELECT * FROM hooks ORDER BY name")
        return ("🪝 Hooks:\n" + "\n".join(f"• **{r['name']}** ({r['kind']}) · {r['calls']} call · {r['template'][:80]}" for r in rows)) if rows else "Kono hook nai. `hook add neworder notify: Notun order #{order_id}`"
    row = db.q("SELECT * FROM hooks WHERE name=?", (name.lower(),), one=True)
    if not row:
        return f"`{name}` hook nai."
    if sub == "remove":
        db.x("DELETE FROM hooks WHERE id=?", (row["id"],))
        return f"🗑 Hook `{name}` muchlam — oi URL ar kaj korbe na."
    if sub == "log":
        ls = db.q("SELECT * FROM hook_log WHERE hook=? ORDER BY id DESC LIMIT 15", (row["name"],))
        return (f"🪝 `{name}` — shesh {len(ls)} call:\n" + "\n".join(f"• {time.strftime('%d %b %H:%M', time.localtime(x['ts']))} {'✅' if x['ok'] else '❌'} {x['note'][:120]}" for x in ls)) if ls else "Ekhono kono call ashe ni."
    if sub == "test":
        try:
            payload = json.loads(arg) if arg else {}
        except Exception:
            return "Test payload valid JSON na."
        return f"🧪 Ei payload ashle ja hobe ({row['kind']}):\n{render(row['template'], payload)}\n\n(Kichu pathano/banano hoy ni — shudhu preview.)"
    return "hook list | add | log | remove | test"
