"""Share a chat as a read-only link.

  share chat [<days>]     make a link to a frozen COPY of this chat (default 7 days, max 90) — owner only
  shares                  your links, with views and expiry
  unshare <id>|all        switch a link off right away
What the link shows: the messages as they are now (later messages are NOT added), plain text with code blocks and https links — no scripts, no
images from other sites, nothing is loaded from anywhere. Before saving, passwords/API keys found in the text are replaced by [hidden], your local
folder paths are shortened, and file/path/button markers are removed. An incognito chat can never be shared.
The page has an unguessable address (128-bit random), `noindex`, a strict Content-Security-Policy and can be revoked any time.
It opens from outside only if DreamOS is reachable from outside (set `public url https://your-tunnel` — DreamOS never opens a tunnel by itself)."""
import html
import json
import re
import secrets
import time

from . import db

TOKEN_RX = re.compile(r"^[A-Za-z0-9_\-]{16,40}$")
MAX_MSGS, MAX_BYTES, DEFAULT_DAYS, MAX_DAYS = 300, 400_000, 7, 90
CMD_RX = re.compile(r"^\s*(?:share\s+(?:this\s+)?chat(?:\s+(?:for\s+)?(\d{1,3})\s*(?:days?|din|d))?|shares|share\s+list|unshare\s+(\S+))\s*[.!]*\s*$", re.I)
MARKS = re.compile(r"\s*\[\[[^\]]*\]\]")
ATTACH = re.compile(r"\s+\[📎[^\]]*\]\s*$")
PATHS = [(re.compile(r"(?i)\b([A-Z]:\\Users\\)[^\\\s]+"), r"\1…"), (re.compile(r"/(home|Users)/[^/\s]+"), r"/\1/…")]


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS shares(id TEXT PRIMARY KEY, ws_id INTEGER, thread INTEGER, title TEXT DEFAULT '', data TEXT, created REAL, "
         "expires REAL, views INTEGER DEFAULT 0, revoked INTEGER DEFAULT 0)")


def redact(text):
    """-> (clean text, number of secrets hidden)"""
    from . import secretscan
    n = 0
    for kind, rx in secretscan.PATTERNS:
        def rep(m, kind=kind):
            nonlocal n
            val = m.group(1) if m.groups() else m.group(0)
            if secretscan.PLACEHOLDER.search(val):
                return m.group(0)
            n += 1
            return m.group(0).replace(val, "[hidden]") if m.groups() else "[hidden]"
        text = rx.sub(rep, text)
    for rx, to in PATHS:
        text = rx.sub(to, text)
    return text, n


def clean(text):
    return MARKS.sub("", ATTACH.sub("", text or "")).strip()


def create(ws_id, days=DEFAULT_DAYS, user=None):
    """-> (token, info) or (None, reason)"""
    from . import profile, threads
    ensure()
    if user and user != profile.owner():
        return None, "⛔ Chat share shudhu admin (Noman) korte pare."
    th = threads.cur(ws_id)
    if threads.is_temp(ws_id):
        return None, "🕶️ Incognito chat share kora jay na."
    days = max(1, min(MAX_DAYS, int(days or DEFAULT_DAYS)))
    rows = db.q("SELECT role, content, ts FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? ORDER BY id DESC LIMIT ?", (int(ws_id), th, MAX_MSGS))[::-1]
    msgs, hidden, size = [], 0, 0
    for r in rows:
        if r["role"] not in ("user", "assistant"):
            continue
        t, n = redact(clean(r["content"].split("[[details]]")[0]))
        hidden += n
        if not t:
            continue
        size += len(t)
        if size > MAX_BYTES:
            break
        msgs.append({"role": r["role"], "content": t, "ts": r["ts"]})
    if not msgs:
        return None, "Share korar moto message nai."
    row = db.q("SELECT title FROM threads WHERE id=?", (th,), one=True) if th else None
    title = redact((row or {}).get("title") or "DreamOS chat")[0][:80]
    tok = secrets.token_urlsafe(16)
    now = time.time()
    db.x("INSERT INTO shares(id,ws_id,thread,title,data,created,expires) VALUES(?,?,?,?,?,?,?)",
         (tok, int(ws_id), th, title, json.dumps(msgs, ensure_ascii=False), now, now + days * 86400))
    return tok, {"days": days, "messages": len(msgs), "hidden": hidden, "title": title}


def link(tok, base=""):
    base = (base or db.get_setting("public_url", "") or "").rstrip("/")
    return f"{base}/s/{tok}"


def get(tok):
    ensure()
    if not TOKEN_RX.match(tok or ""):
        return None
    r = db.q("SELECT * FROM shares WHERE id=?", (tok,), one=True)
    if not r or r["revoked"] or r["expires"] < time.time():
        return None
    return r


def listing(ws_id):
    ensure()
    return [{"id": r["id"], "short": r["id"][:6], "title": r["title"], "views": r["views"], "expires": r["expires"], "created": r["created"],
             "live": not r["revoked"] and r["expires"] > time.time()}
            for r in db.q("SELECT * FROM shares WHERE ws_id=? ORDER BY created DESC LIMIT 30", (int(ws_id),))]


def revoke(ws_id, ref):
    ensure()
    ref = (ref or "").strip()
    if ref.lower() == "all":
        n = db.q("SELECT COUNT(*) n FROM shares WHERE ws_id=? AND revoked=0", (int(ws_id),), one=True)["n"]
        db.x("UPDATE shares SET revoked=1 WHERE ws_id=? AND revoked=0", (int(ws_id),))
        return n
    rows = [r for r in db.q("SELECT id FROM shares WHERE ws_id=? AND revoked=0", (int(ws_id),)) if r["id"].startswith(ref)]   # plain prefix match: ids contain _ and -, which LIKE would treat as wildcards
    if len(rows) != 1 or len(ref) < 4:
        return -1 if len(rows) > 1 else 0
    db.x("UPDATE shares SET revoked=1 WHERE id=?", (rows[0]["id"],))
    return 1


# ------------------------------------------------------------------ the page
def _inline(s):
    s = html.escape(s)
    s = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", lambda m: f'<a href="{m.group(2)}" rel="noopener nofollow ugc" target="_blank">{m.group(1)}</a>', s)
    s = re.sub(r'(?<!["=>])(https?://[^\s<)]+)', lambda m: f'<a href="{m.group(1)}" rel="noopener nofollow ugc" target="_blank">{m.group(1)}</a>', s)
    return s.replace("\n", "<br>")


def md(text):
    out, pos = [], 0
    for m in re.finditer(r"```[^\n`]*\n(.*?)```", text, re.S):
        out.append(_inline(text[pos:m.start()]))
        out.append(f"<pre><code>{html.escape(m.group(1).rstrip())}</code></pre>")
        pos = m.end()
    out.append(_inline(text[pos:]))
    return "".join(out)


CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
HEADERS = {"Content-Security-Policy": CSP, "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
           "X-Content-Type-Options": "nosniff"}


def render(tok):
    """-> HTML string or None."""
    r = get(tok)
    if not r:
        return None
    from . import profile
    db.x("UPDATE shares SET views=views+1 WHERE id=?", (tok,))
    msgs = json.loads(r["data"])
    body = "".join(f'<div class="m {m["role"]}"><div class="w">{html.escape(profile.owner()) if m["role"] == "user" else "DreamOS"}</div>'
                   f'<div class="b">{md(m["content"])}</div></div>' for m in msgs)
    exp = time.strftime("%d %b %Y", time.localtime(r["expires"]))
    return ('<!doctype html><html lang="bn"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer">'
            f'<title>{html.escape(r["title"])} — DreamOS</title><style>'
            'body{margin:0;background:#0f1218;color:#e8ecf3;font:16px/1.55 system-ui,"Noto Sans Bengali",sans-serif}main{max-width:760px;margin:0 auto;padding:24px 16px 60px}'
            'h1{font-size:20px;margin:0 0 4px}.sub{color:#8b95a7;font-size:13px;margin-bottom:20px}.m{margin:14px 0;padding:12px 14px;border-radius:12px;background:#171c26}'
            '.m.user{background:#1d2b3a}.w{font-size:12px;color:#8b95a7;margin-bottom:4px}pre{background:#0a0d12;padding:10px;border-radius:8px;overflow:auto}'
            'code{font-family:ui-monospace,Consolas,monospace;font-size:14px}a{color:#6cc4ff}footer{color:#8b95a7;font-size:12px;margin-top:30px}</style></head><body><main>'
            f'<h1>{html.escape(r["title"])}</h1><div class="sub">Read-only copy · {len(msgs)} messages · link valid till {exp}</div>{body}'
            '<footer>Shared from DreamOS (DreamLance IT). This is a frozen copy; it can be switched off by the owner at any time.</footer></main></body></html>')


# ------------------------------------------------------------------ commands
def detect(text):
    m = CMD_RX.match(text or "")
    if not m:
        return None
    t = text.strip().lower()
    if t.startswith("unshare"):
        return ("share_off", m.group(2))
    if t in ("shares", "share list"):
        return ("share_list",)
    return ("share_make", int(m.group(1)) if m.group(1) else DEFAULT_DAYS)


def handle(ws_id, it, user=None):
    k = it[0]
    if k == "share_list":
        rows = listing(ws_id)
        if not rows:
            return "Kono share link nai. `share chat` dile ei chat-er read-only link hobe."
        return "🔗 Share link-gulo:\n" + "\n".join(
            f"• {r['short']} — {r['title']} · {r['views']} view · {'valid ' + time.strftime('%d %b', time.localtime(r['expires'])) if r['live'] else 'bondho/expired'}" for r in rows) + \
            "\nBondho korte: `unshare <id>` ba `unshare all`."
    if k == "share_off":
        try:
            from . import profile
            if user and user != profile.owner():
                return "⛔ Eta shudhu admin (Noman) korte pare."
        except Exception:
            pass
        n = revoke(ws_id, it[1])
        return {0: "Oi id-r kono live link pai ni (`shares` dekho).", -1: "Ekadhik link mile gese — id-r aro boro ongsho dao."}.get(n, f"✅ {n} ta link bondho holo — ar khulbe na.")
    tok, info = create(ws_id, it[1] if len(it) > 1 else DEFAULT_DAYS, user)
    if not tok:
        return info
    base = db.get_setting("public_url", "")
    out = (f"🔗 Read-only link ({info['messages']} ta message, {info['days']} din valid):\n{link(tok)}\n"
           + (f"🔒 {info['hidden']} ta password/key [hidden] kore diyechi.\n" if info["hidden"] else "")
           + "Eta chat-er ekta ‘freeze kora copy’ — pore notun message ashle link-e jabe na. Bondho korte: `unshare " + tok[:6] + "`.")
    if not base:
        out += "\n⚠️ Bairer manush khulte `public url https://tomar-tunnel` set korte hobe; ekhon link shudhu ei PC theke khulbe."
    return out
