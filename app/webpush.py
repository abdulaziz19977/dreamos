"""Real push notifications — DreamOS reminders / alerts reach your phone or PC browser even when the DreamOS tab is closed.

  push status   ·   push test   ·   push off (forget all devices)
Turn it on per device: open DreamOS in that browser → the 🔔 Notification switch → allow. (iPhone: first "Add to Home Screen", then open it from the icon.)

How: standard Web Push (VAPID keys made on this PC, message encrypted end-to-end for that browser — RFC 8291 — so Google/Mozilla/Apple's push service only relays
ciphertext). Every DreamOS notification (task reminders, webhook events, WhatsApp/Messenger messages, site alerts…) is also pushed; body max ~900 chars.
Only the official push hosts are contacted (fcm.googleapis.com, *.push.services.mozilla.com, *.notify.windows.com, *.push.apple.com); a device whose
subscription expired is removed automatically.
Honest limits: browsers allow push only on HTTPS (or on this PC's own localhost) — so for the phone DreamOS must be opened through your https public_url / tunnel,
not http://192.168…; the PC running DreamOS must be on and online to send; delivery timing is up to the browser's push service."""
import base64
import json
import os
import re
import struct
import time

from . import db

HOSTS = re.compile(r"^https://(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|[\w-]+\.notify\.windows\.com|[\w.-]*push\.apple\.com|android\.googleapis\.com)/")


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS push_subs(id INTEGER PRIMARY KEY AUTOINCREMENT, endpoint TEXT UNIQUE, p256dh TEXT, auth TEXT, user TEXT DEFAULT '', ua TEXT DEFAULT '', ts REAL)")


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _keys():
    """VAPID key pair (made once, private key stored encrypted). -> (private_key_object, public_key_b64url)"""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from . import vault
    enc = db.get_setting("vapid_priv_enc", "")
    if enc:
        priv = serialization.load_pem_private_key(vault.dec(enc).encode(), None)
    else:
        priv = ec.generate_private_key(ec.SECP256R1())
        pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        db.set_setting("vapid_priv_enc", vault.enc(pem))
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return priv, b64u(pub)


def public_key():
    return _keys()[1]


def vapid_header(endpoint, now=None):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    priv, pub = _keys()
    aud = re.match(r"^https://[^/]+", endpoint).group(0)
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps({"aud": aud, "exp": int((now or time.time()) + 12 * 3600), "sub": "mailto:dreamlanceit@gmail.com"}, separators=(",", ":")).encode())
    r, s = decode_dss_signature(priv.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={head}.{body}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={pub}"


def _hkdf(salt, ikm, info, n):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA256(), length=n, salt=salt, info=info).derive(ikm)


def encrypt(plaintext, p256dh_b64, auth_b64, salt=None, eph=None):
    """RFC 8291 (aes128gcm) message for one subscription. -> bytes body"""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    ua_pub_raw, auth = unb64u(p256dh_b64), unb64u(auth_b64)
    ua_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub_raw)
    eph = eph or ec.generate_private_key(ec.SECP256R1())
    as_pub = eph.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = eph.exchange(ec.ECDH(), ua_pub)
    ikm = _hkdf(auth, shared, b"WebPush: info\x00" + ua_pub_raw + as_pub, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ct = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)
    return salt + struct.pack(">IB", 4096, len(as_pub)) + as_pub + ct


def _post(url, headers, body):
    """The ONE network call (fake in tests). -> status code"""
    import httpx
    return httpx.post(url, headers=headers, content=body, timeout=15, follow_redirects=False).status_code


def subscribe(sub, user="", ua=""):
    ensure()
    try:
        ep, k = str(sub["endpoint"]), sub["keys"]
        p, a = str(k["p256dh"]), str(k["auth"])
        if not HOSTS.match(ep) or len(unb64u(p)) != 65 or len(unb64u(a)) != 16:
            return False
    except Exception:
        return False
    db.x("DELETE FROM push_subs WHERE endpoint=?", (ep,))
    db.x("INSERT INTO push_subs(endpoint,p256dh,auth,user,ua,ts) VALUES(?,?,?,?,?,?)", (ep, p, a, user[:60], ua[:120], time.time()))
    n = db.q("SELECT COUNT(*) n FROM push_subs", one=True)["n"]
    if n > 20:
        db.x("DELETE FROM push_subs WHERE id IN (SELECT id FROM push_subs ORDER BY ts LIMIT ?)", (n - 20,))
    return True


def send(title, body, now=None):
    """Push to every subscribed device. -> (sent, removed). Never raises."""
    try:
        ensure()
        rows = db.q("SELECT * FROM push_subs")
    except Exception:
        return 0, 0
    sent = gone = 0
    payload = json.dumps({"title": str(title)[:80], "body": str(body)[:900]}, ensure_ascii=False).encode()
    for r in rows:
        try:
            if not HOSTS.match(r["endpoint"]):
                raise ValueError
            st = _post(r["endpoint"], {"TTL": "86400", "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "Urgency": "normal",
                                       "Authorization": vapid_header(r["endpoint"], now)}, encrypt(payload, r["p256dh"], r["auth"]))
        except Exception:
            continue
        if st in (404, 410):
            db.x("DELETE FROM push_subs WHERE id=?", (r["id"],))
            gone += 1
        elif 200 <= st < 300:
            sent += 1
    return sent, gone


RX = re.compile(r"^\s*push\s+(status|test|off)\s*$", re.I)


def detect(text):
    m = RX.match((text or "").strip())
    return ("webpush", m.group(1).lower()) if m else None


def run(ctx, sub):
    ensure()
    n = db.q("SELECT COUNT(*) n FROM push_subs", one=True)["n"]
    if sub == "status":
        rows = db.q("SELECT ua, ts FROM push_subs ORDER BY ts DESC LIMIT 8")
        return (f"🔔 Push ON — {n} ta device:\n" + "\n".join(f"• {time.strftime('%d %b', time.localtime(r['ts']))} · {r['ua'][:70] or '?'}" for r in rows)) if n else \
            "🔕 Kono device subscribe kora nai. Oi phone/PC-r browser-e DreamOS khule 🔔 Notification switch on koro (phone-e https link lagbe)."
    if sub == "off":
        db.x("DELETE FROM push_subs")
        return f"🔕 {n} ta device bhule gelam. Abar chalu korte 🔔 switch on koro."
    if not n:
        return run(ctx, "status")
    s, g = send("DreamOS", "Push test ✅ — eta dekhte pele kaj korche.")
    return f"📤 {s}/{n} device-e pathano holo" + (f", {g} ta purano device bad dilam" if g else "") + ". (Na ashle: phone-e https diye khola? notification allow?)"
