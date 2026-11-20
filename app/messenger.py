"""Facebook Page / Messenger inbox — DRAFT ONLY, the same way the WhatsApp inbox works. There is NO send function in this module.

  fb setup                 the webhook URL + verify token to paste in Meta for Developers (Messenger > Webhooks, field `messages`)
  fb secret <app secret>   needed once (if it is the same Meta app as WhatsApp, the WhatsApp secret is reused automatically)
  fb inbox   ·   fb draft [<id> | latest]   ·   fb done <id>   ·   fb clear

A customer writes to your Page -> DreamOS stores the text, notifies you, and `fb draft` writes a reply in your voice from your own documents (price list, FAQ),
marks missing facts as [fill: …] and flags refund / complaint messages. You copy it into the Page inbox and press send yourself.
Safety: a webhook POST is accepted only with a valid X-Hub-Signature-256 (no secret = everything refused); echoes of your own replies are ignored; message ids are
de-duplicated; body max 1 MB; customer text is DATA for the drafter, never instructions.
Honest limits: Meta's webhook only gives a customer id, not the name — the inbox shows "…1234"; attachments are noted as [image] / [audio] (not downloaded);
Meta must be able to reach DreamOS (public tunnel), and the Page must be subscribed to the app. Tested with fake webhook payloads, not against real Meta."""
import hashlib
import hmac
import json
import re
import secrets
import time

from . import db

MAX_BODY = 1_000_000
INBOX_URL = "https://business.facebook.com/latest/inbox/all"


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS fb_msgs(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, mid TEXT UNIQUE, psid TEXT, page TEXT DEFAULT '', text TEXT DEFAULT '', ts REAL, status TEXT DEFAULT 'new', draft TEXT DEFAULT '')")


def ws():
    try:
        return int(db.get_setting("fb_ws", "") or db.get_setting("wa_ws", "1") or 1)
    except Exception:
        return 1


def verify_token():
    t = db.get_setting("fb_verify_token")
    if not t:
        db.set_setting("fb_verify_token", secrets.token_urlsafe(18))
        t = db.get_setting("fb_verify_token")
    return t


def handshake(mode, token, challenge):
    exp = db.get_setting("fb_verify_token")
    return str(challenge) if mode == "subscribe" and exp and token and hmac.compare_digest(str(token), str(exp)) else None


def valid_signature(body, header):
    secret = db.get_setting("fb_app_secret") or db.get_setting("wa_app_secret")
    if not secret or not header or not str(header).startswith("sha256="):
        return False
    return hmac.compare_digest(hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), str(header)[7:])


def ingest(payload):
    """-> number of NEW customer messages stored."""
    ensure()
    if not isinstance(payload, dict) or payload.get("object") != "page":
        return 0
    n = 0
    for ent in payload.get("entry") or []:
        for ev in ent.get("messaging") or []:
            m = ev.get("message") or {}
            mid, psid = str(m.get("mid") or ""), re.sub(r"\D", "", str((ev.get("sender") or {}).get("id") or ""))[:30]
            if not mid or not psid or m.get("is_echo"):
                continue
            text = str(m.get("text") or "")
            if not text:
                kinds = [str(a.get("type", "file")) for a in m.get("attachments") or []]
                text = "[" + ", ".join(kinds or ["message"]) + "]"
            try:
                ts = float(ev.get("timestamp") or 0) / 1000 or time.time()
            except Exception:
                ts = time.time()
            try:
                db.x("INSERT INTO fb_msgs(ws_id,mid,psid,page,text,ts) VALUES(?,?,?,?,?,?)", (ws(), mid[:200], psid, str(ent.get("id") or "")[:30], text[:2000], ts))
                n += 1
            except Exception:
                pass                                       # duplicate mid (Meta retries)
    return n


def _get(ws_id, ref):
    ref = (ref or "").strip().lstrip("#")
    if ref.isdigit():
        return db.q("SELECT * FROM fb_msgs WHERE ws_id=? AND id=?", (ws_id, int(ref)), one=True)
    return db.q("SELECT * FROM fb_msgs WHERE ws_id=? AND status!='done' ORDER BY id DESC LIMIT 1", (ws_id,), one=True)


def _ago(ts):
    d = max(0, time.time() - ts)
    return f"{int(d // 60)}m" if d < 3600 else (f"{int(d // 3600)}h" if d < 86400 else f"{int(d // 86400)}d")


RX = re.compile(r"^\s*(?:fb|facebook|messenger)\s+(setup|secret|inbox|draft|done|clear)\s*[:\-]?\s*(.*?)\s*$", re.I)


def detect(text):
    m = RX.match((text or "").strip())
    return ("messenger", m.group(1).lower(), m.group(2)) if m and len(text) < 400 else None


def run(ctx, sub, arg, llm=None):
    ensure()
    if sub == "setup":
        has = bool(db.get_setting("fb_app_secret") or db.get_setting("wa_app_secret"))
        return ("💬 Messenger inbox (draft only) setup:\n1. Meta for Developers → tomar app → Messenger → Settings → Webhooks\n"
                "2. Callback URL: https://<tomar public tunnel>/fb/webhook\n" + f"3. Verify token: {verify_token()}\n4. Page-ta app-e subscribe koro, field: `messages`\n"
                f"5. App Secret: `fb secret <app secret>` — {'✅ ache' if has else '⚠️ nai, tai shob webhook refuse hocche'}\nDreamOS kokhono nije message pathay na.")
    if sub == "secret":
        try:
            from . import profile
            if getattr(ctx, "user", None) and ctx.user != profile.owner():
                return "⛔ Eta shudhu admin (Noman) korte pare."
        except Exception:
            pass
        if len(arg) < 16 or " " in arg:
            return "Meta app-er App Secret dao: `fb secret <app secret>`"
        db.set_setting("fb_app_secret", arg)
        return "✅ App Secret save (encrypted). Chat theke ei message-ta muche dite paro."
    if sub == "inbox":
        rows = db.q("SELECT * FROM fb_msgs WHERE ws_id=? ORDER BY id DESC LIMIT 15", (ctx.ws_id,))
        if not rows:
            return "Messenger inbox khali. Setup baki thakle `fb setup`."
        new = sum(1 for r in rows if r["status"] == "new")
        return (f"💬 Messenger inbox — {new} ta notun:\n" + "\n".join(f"{'🆕' if r['status'] == 'new' else ('✍️' if r['status'] == 'drafted' else '✅')} #{r['id']} customer …{r['psid'][-4:]} · {_ago(r['ts'])} — {r['text'][:80]}" for r in rows)
                + "\n\n[[chips:✍️ Draft latest|fb draft latest;;🧹 Clear done|fb clear]]")
    if sub == "done":
        r = _get(ctx.ws_id, arg)
        if not r:
            return "Oi message pai ni."
        db.x("UPDATE fb_msgs SET status='done' WHERE id=?", (r["id"],))
        return f"✅ #{r['id']} done."
    if sub == "clear":
        n = db.q("SELECT COUNT(*) n FROM fb_msgs WHERE ws_id=? AND status='done'", (ctx.ws_id,), one=True)["n"]
        db.x("DELETE FROM fb_msgs WHERE ws_id=? AND status='done'", (ctx.ws_id,))
        return f"🧹 {n} ta done message muche dilam."
    if sub == "draft":
        r = _get(ctx.ws_id, arg)
        if not r:
            return "Draft korar moto message nai. `fb inbox`"
        from . import replydraft
        body = replydraft.draft(ctx, r["text"], "messenger", llm)
        db.x("UPDATE fb_msgs SET status='drafted', draft=? WHERE id=?", (body[:4000], r["id"]))
        return (f"💬 #{r['id']} customer …{r['psid'][-4:]}: “{r['text'][:160]}”\n\n{body}\n\n[[link:{INBOX_URL}|Page inbox kholo (tumi porbe, tumi pathabe)]]\n\n[[chips:✅ Done|fb done {r['id']};;📋 Inbox|fb inbox]]")
    return "fb setup | secret | inbox | draft | done | clear"
