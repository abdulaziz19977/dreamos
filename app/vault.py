"""Secrets at rest: API keys, tokens and connector passwords are encrypted (Fernet / AES-128-CBC + HMAC) in the database.
The encryption key lives OUTSIDE the database: in the OS keyring (Windows Credential Manager / macOS Keychain / Linux Secret Service)
when available, otherwise in data/.vault.key (file permission 600). A stolen dreamos.db or backup alone does not reveal the keys.
(Someone with full access to your logged-in PC can still get them — keep the PC itself locked.)"""
import os, re
from pathlib import Path

PREFIX = "enc:v1:"
SECRET_KEY = re.compile(r"^(ws\d+:)?(key_[\w]+|[\w]*_token|[\w]*_secret|woo_key|smtp_password|wp_pw_[\w.\-]+)$")
_f = None


def _load_key():
    from . import db
    env = os.environ.get("DREAMOS_VAULT_KEY")
    if env:
        return env.encode()
    path = Path(db.DATA) / ".vault.key"
    try:
        import keyring
        k = keyring.get_password("dreamos", "vault")
        if not k:
            k = path.read_text().strip() if path.exists() else None
            if not k:
                from cryptography.fernet import Fernet
                k = Fernet.generate_key().decode()
            keyring.set_password("dreamos", "vault", k)
            if path.exists():
                path.unlink()            # moved into the OS keyring
        return k.encode()
    except Exception:
        pass
    if path.exists():
        return path.read_text().strip().encode()
    from cryptography.fernet import Fernet
    k = Fernet.generate_key()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(k)
    try:
        os.chmod(path, 0o600)
    except Exception:
        pass
    return k


def _fernet():
    global _f
    if _f is None:
        from cryptography.fernet import Fernet
        _f = Fernet(_load_key())
    return _f


def is_secret(key):
    return bool(SECRET_KEY.match(key or ""))


def enc(value):
    if value is None or value == "" or str(value).startswith(PREFIX):
        return value
    try:
        return PREFIX + _fernet().encrypt(str(value).encode()).decode()
    except Exception:
        return value                     # cryptography missing -> stays as before (doctor shows a warning)


def dec(value):
    if not value or not str(value).startswith(PREFIX):
        return value
    try:
        return _fernet().decrypt(str(value)[len(PREFIX):].encode()).decode()
    except Exception:
        return ""                        # wrong/missing key: behave as 'not set' instead of leaking ciphertext


def status():
    try:
        import cryptography  # noqa: F401
    except Exception:
        return "⚠️ cryptography nai — key gulo encrypt hochhe na (pip install cryptography)"
    try:
        import keyring
        where = "OS keyring" if keyring.get_password("dreamos", "vault") else "data/.vault.key"
    except Exception:
        where = "data/.vault.key"
    return f"✅ encrypted (key: {where})"


def migrate():
    """Encrypt any plaintext secrets left from older versions."""
    from . import db
    for r in db.q("SELECT key, value FROM settings"):
        if is_secret(r["key"]) and r["value"] and not str(r["value"]).startswith(PREFIX):
            db.x("UPDATE settings SET value=? WHERE key=?", (enc(r["value"]), r["key"]))
    try:
        for r in db.q("SELECT id, secret_json FROM connectors"):
            if r["secret_json"] and not str(r["secret_json"]).startswith(PREFIX) and r["secret_json"] != "{}":
                db.x("UPDATE connectors SET secret_json=? WHERE id=?", (enc(r["secret_json"]), r["id"]))
    except Exception:
        pass
