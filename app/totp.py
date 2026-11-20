"""Two-step login (2FA) for DreamOS — when you open it from a phone or another computer, the token alone is no longer enough.

  2fa setup            shows a setup key — add it in Google Authenticator / Authy / Microsoft Authenticator ("Enter a setup key", time-based)
  2fa on <6-digit>     turns it on (proves your app works first)
  2fa status   ·   2fa off <6-digit>

When ON: every request that does not come from this same PC needs the token AND a 6-digit code once per browser (remembered 30 days).
On the DreamOS PC itself (127.0.0.1) nothing changes — that is also the way back in if you lose your phone: open DreamOS on the PC and set `totp_on` = 0 in Settings.
Details: standard TOTP (RFC 6238, SHA-1, 30 s, ±1 step), a code cannot be used twice, wrong codes count toward the same 10-tries lock as wrong tokens,
the secret is stored encrypted, browser sessions are stored hashed. Incoming webhooks (/hook/…), the Telegram / WhatsApp webhooks and the MCP endpoint use their
own secrets and are not covered by this.
Honest limits: no QR picture (type the key by hand), no backup codes, and it protects the web login only — anyone who can sit at the PC itself is not stopped by it."""
import base64
import hashlib
import hmac
import re
import secrets
import struct
import time

from . import db

SESSION_DAYS = 30


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS otp_sessions(id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, ts REAL, exp REAL)")


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def code_at(secret, counter):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    d = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = d[-1] & 15
    return f"{(struct.unpack('>I', d[o:o + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def _secret():
    from . import vault
    try:
        return vault.dec(db.get_setting("totp_secret_enc", "")) or ""
    except Exception:
        return ""


def enabled():
    return db.get_setting("totp_on", "0") == "1" and bool(db.get_setting("totp_secret_enc", ""))


def verify(code, now=None, consume=True):
    """True when the 6-digit code is valid now (±30 s) and was not used before."""
    sec = _secret()
    code = re.sub(r"\D", "", str(code or ""))
    if not sec or len(code) != 6:
        return False
    c = int((now or time.time()) // 30)
    last = int(db.get_setting("totp_last", "0") or 0)
    for k in (c - 1, c, c + 1):
        if k > last and hmac.compare_digest(code_at(sec, k), code):
            if consume:
                db.set_setting("totp_last", str(k))
            return True
    return False


def new_session(now=None):
    ensure()
    now = now or time.time()
    tok = secrets.token_urlsafe(32)
    db.x("DELETE FROM otp_sessions WHERE exp<?", (now,))
    db.x("INSERT INTO otp_sessions(hash,ts,exp) VALUES(?,?,?)", (hashlib.sha256(tok.encode()).hexdigest(), now, now + SESSION_DAYS * 86400))
    return tok


def session_ok(tok, now=None):
    if not tok:
        return False
    ensure()
    r = db.q("SELECT exp FROM otp_sessions WHERE hash=?", (hashlib.sha256(tok.encode()).hexdigest(),), one=True)
    return bool(r) and r["exp"] > (now or time.time())


def is_local(ip):
    return ip in ("127.0.0.1", "::1")


def required(ip, session_token):
    """True -> this request must be refused with otp_required."""
    return enabled() and not is_local(ip) and not session_ok(session_token)


RX = re.compile(r"^\s*(?:2fa|two[- ]?factor|totp)\b\s*(setup|on|off|status)?\s*(\d{6})?\s*$", re.I)


def detect(text):
    m = RX.match((text or "").strip())
    return ("totp", (m.group(1) or "status").lower(), m.group(2) or "") if m else None


def run(ctx, sub, code):
    from . import profile, vault
    if getattr(ctx, "unattended", False):
        return "⛔ Background kaje 2FA bodlai na."
    if sub == "status":
        n = db.q("SELECT COUNT(*) n FROM otp_sessions WHERE exp>?", (time.time(),), one=True)["n"] if enabled() else 0
        return ("🔐 2FA **ON** — baire theke dhukte token + 6-digit code lage. Mone rakha browser: " + str(n) + ". Bondho: `2fa off <code>`") if enabled() else "🔓 2FA off. Chalu korte: `2fa setup`"
    if sub == "setup":
        if enabled():
            return "2FA age thekei ON. Notun kore korte age `2fa off <code>`."
        sec = new_secret()
        db.set_setting("totp_secret_enc", vault.enc(sec))
        db.set_setting("totp_on", "0")
        db.set_setting("totp_last", "0")
        who = re.sub(r"[^\w]", "", profile.owner() or "Noman") or "Noman"
        return (f"🔐 2FA setup:\n1. Phone-e Google Authenticator / Authy kholo → **+** → \"Enter a setup key\"\n2. Account: `DreamOS ({who})` · Key: `{' '.join(sec[i:i + 4] for i in range(0, len(sec), 4))}` · Type: Time based\n"
                f"3. App je 6-digit code dekhay seta diye likho: `2fa on 123456`\n\n(Link: `otpauth://totp/DreamOS:{who}?secret={sec}&issuer=DreamOS`)\n"
                "⚠ Ei key-ta kauke dio na. Chalu korar por ei message-ta delete kore dio (ei chat-e key ache).")
    if sub == "on":
        if enabled():
            return "2FA age thekei ON."
        if not _secret():
            return "Age `2fa setup`."
        if not verify(code):
            return "❌ Code mile ni (phone-er shomoy thik ache? notun code diye abar)."
        db.set_setting("totp_on", "1")
        return "✅ 2FA ON. Ekhon theke phone/onno computer theke dhukte token-er por 6-digit code lagbe (browser proti 30 din-e ekbar). Ei PC-te kichu bodlay ni.\nPhone hariye gele: ei PC-te DreamOS khule Settings-e `totp_on` = 0."
    if sub == "off":
        if not enabled():
            return "2FA off-i ache."
        if not verify(code):
            return "❌ Code mile ni — bondho korte thik code lagbe (ba ei PC-te Settings-e `totp_on` = 0)."
        db.set_setting("totp_on", "0")
        db.x("DELETE FROM settings WHERE key='totp_secret_enc'")
        ensure()
        db.x("DELETE FROM otp_sessions")
        return "🔓 2FA off korlam, key muche dilam."
    return "2fa setup | on <code> | off <code> | status"
