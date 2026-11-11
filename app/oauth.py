"""One-click "Connect" for Google (Gmail, Drive, Calendar, Sheets, Docs, Search Console, Analytics, YouTube, Ads, Business Profile)
and Canva — instead of pasting refresh tokens by hand.
Flow: Noman makes his OWN OAuth app once (Google Cloud "Desktop app" client / Canva developer integration) and pastes its
client id + secret in Control center > Apps. Then "Connect" opens the provider's consent page; it redirects back to
http://127.0.0.1:<port>/oauth/callback on this PC; DreamOS stores the refresh token encrypted. PKCE + random state.
A project (client) can have its own Google/Canva account: tokens saved per project override the global one."""
import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode
import httpx
from . import db

GOOGLE_SCOPES = {
    "gmail": ("Gmail (porbo + reply draft banabo, pathabo na)", ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.compose"]),
    "drive": ("Google Drive (DreamOS-er file upload)", ["https://www.googleapis.com/auth/drive.file"]),
    "drive_read": ("Google Drive puro porbo (search)", ["https://www.googleapis.com/auth/drive.readonly"]),
    "calendar": ("Google Calendar", ["https://www.googleapis.com/auth/calendar.events"]),
    "sheets": ("Google Sheets", ["https://www.googleapis.com/auth/spreadsheets"]),
    "docs": ("Google Docs", ["https://www.googleapis.com/auth/documents"]),
    "search_console": ("Search Console (SEO data)", ["https://www.googleapis.com/auth/webmasters.readonly"]),
    "analytics": ("Google Analytics 4", ["https://www.googleapis.com/auth/analytics.readonly"]),
    "youtube": ("YouTube (channel/video stats)", ["https://www.googleapis.com/auth/youtube.readonly"]),
    "ads": ("Google Ads (developer token-o lagbe)", ["https://www.googleapis.com/auth/adwords"]),
    "business": ("Google Business Profile (Maps listing)", ["https://www.googleapis.com/auth/business.manage"]),
}
CANVA_SCOPES = ["design:content:read", "design:content:write", "design:meta:read", "asset:read", "asset:write", "profile:read"]

PROVIDERS = {
    "google": {"label": "Google", "auth": "https://accounts.google.com/o/oauth2/v2/auth", "token": "https://oauth2.googleapis.com/token"},
    "canva": {"label": "Canva", "auth": "https://www.canva.com/api/oauth/authorize", "token": "https://api.canva.com/rest/v1/oauth/token"},
}
_pending = {}        # state -> {provider, ws, verifier, redirect, scopes, ts}
_access = {}         # (provider, ws) -> (token, expires)


def _key(provider, ws_id=0):
    return (f"ws{ws_id}:" if ws_id else "") + f"key_oauth_{provider}"


def client(provider):
    try:
        return json.loads(db.get_setting(f"key_oauthclient_{provider}") or "{}")
    except Exception:
        return {}


def set_client(provider, client_id, client_secret):
    if provider not in PROVIDERS:
        raise ValueError("ajana provider")
    client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
    if len(client_id) < 8 or len(client_secret) < 8:
        raise ValueError("client id ar secret duita-i dao")
    db.set_setting(f"key_oauthclient_{provider}", json.dumps({"client_id": client_id, "client_secret": client_secret}))


def conn(provider, ws_id=0):
    """-> (stored dict, which ws it came from) — project account first, else the global one."""
    for w in ([ws_id, 0] if ws_id else [0]):
        raw = db.get_setting(_key(provider, w))
        if raw:
            try:
                return json.loads(raw), w
            except Exception:
                pass
    return None, None


def connected(provider, ws_id=0, scope=None):
    c, _ = conn(provider, ws_id)
    if not c:
        return False
    return scope is None or scope in c.get("scopes", [])


def start(provider, ws_id, redirect, scopes=(), per_project=False):
    """-> URL to open in the browser."""
    cl = client(provider)
    if not cl:
        raise ValueError(f"Age {PROVIDERS[provider]['label']} OAuth client id + secret dao (Control center > Apps)")
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(24)
    if provider == "google":
        keys = [s for s in scopes if s in GOOGLE_SCOPES] or ["gmail", "drive", "calendar", "search_console"]
        scope_urls = ["openid", "email"] + [u for k in keys for u in GOOGLE_SCOPES[k][1]]
        q = {"client_id": cl["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": " ".join(scope_urls),
             "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state,
             "code_challenge": challenge, "code_challenge_method": "S256"}
    else:
        keys = list(CANVA_SCOPES)
        q = {"client_id": cl["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": " ".join(CANVA_SCOPES),
             "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v["ts"] > 900]:
        _pending.pop(k, None)
    _pending[state] = {"provider": provider, "ws": ws_id if per_project else 0, "verifier": verifier, "redirect": redirect, "scopes": keys, "ts": now}
    return PROVIDERS[provider]["auth"] + "?" + urlencode(q)


def _token_post(provider, data):
    cl = client(provider)
    if provider == "canva":
        basic = base64.b64encode(f"{cl['client_id']}:{cl['client_secret']}".encode()).decode()
        r = httpx.post(PROVIDERS[provider]["token"], data=data, headers={"Authorization": "Basic " + basic}, timeout=30)
    else:
        r = httpx.post(PROVIDERS[provider]["token"], data={**data, "client_id": cl["client_id"], "client_secret": cl["client_secret"]}, timeout=30)
    if r.status_code >= 400:
        txt = r.text[:300]
        for v in cl.values():
            txt = txt.replace(v, "***")
        raise RuntimeError(f"{PROVIDERS[provider]['label']} token: HTTP {r.status_code} {txt}")
    return r.json()


def finish(state, code):
    """OAuth callback. -> (ok, message)."""
    p = _pending.pop(state or "", None)
    if not p or time.time() - p["ts"] > 900:
        return False, "Link-er meyad shesh ba bhul (state). DreamOS theke abar Connect chapo."
    if not code:
        return False, "Permission dewa hoy ni."
    d = _token_post(p["provider"], {"grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect"], "code_verifier": p["verifier"]})
    if not d.get("refresh_token"):
        return False, "Refresh token pawa jay ni. Google account-e DreamOS-er access remove kore abar Connect koro."
    who = ""
    if p["provider"] == "google" and d.get("id_token"):
        try:
            payload = d["id_token"].split(".")[1]
            who = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get("email", "")
        except Exception:
            pass
    rec = {"refresh_token": d["refresh_token"], "scopes": p["scopes"], "email": who, "connected": int(time.time())}
    db.set_setting(_key(p["provider"], p["ws"]), json.dumps(rec))
    _access[(p["provider"], p["ws"])] = (d["access_token"], time.time() + int(d.get("expires_in", 3000)))
    if p["provider"] == "google":
        _sync_google_connectors(p["ws"], rec)
    return True, f"✅ {PROVIDERS[p['provider']]['label']} connect hoyeche" + (f" ({who})" if who else "") + ". Ei tab bondho kore DreamOS-e fire jao."


def _sync_google_connectors(ws_id, rec):
    """Search Console / GA4 connectors (used by `seo plan` etc.) get the same login automatically."""
    from .tools import connect
    cl = client("google")
    sec = {"client_id": cl["client_id"], "client_secret": cl["client_secret"], "refresh_token": rec["refresh_token"]}
    for scope, name, preset in (("search_console", "search_console", "search_console"), ("analytics", "ga4", "ga4")):
        if scope in rec["scopes"]:
            try:
                connect.add(ws_id, name, preset, "", sec)
            except Exception:
                pass


def disconnect(provider, ws_id=0):
    db.x("DELETE FROM settings WHERE key=?", (_key(provider, ws_id),))
    _access.pop((provider, ws_id), None)


def token(provider, ws_id=0):
    """A fresh access token (refreshes when needed). Raises when not connected."""
    c, w = conn(provider, ws_id)
    if not c:
        raise RuntimeError(f"{PROVIDERS[provider]['label']} connect nai — Control center > Apps > Connect")
    t = _access.get((provider, w))
    if t and t[1] > time.time() + 60:
        return t[0]
    d = _token_post(provider, {"grant_type": "refresh_token", "refresh_token": c["refresh_token"]})
    if d.get("refresh_token") and d["refresh_token"] != c["refresh_token"]:      # Canva refresh tokens are single-use
        c["refresh_token"] = d["refresh_token"]
        db.set_setting(_key(provider, w), json.dumps(c))
    _access[(provider, w)] = (d["access_token"], time.time() + int(d.get("expires_in", 3000)))
    return d["access_token"]


def api(provider, ws_id, method, url, **kw):
    """Authorized request. Retries once with a fresh token on 401."""
    for attempt in (0, 1):
        h = {**kw.pop("headers", {}), "Authorization": "Bearer " + token(provider, ws_id)}
        r = httpx.request(method, url, headers=h, timeout=kw.pop("timeout", 60), **kw)
        if r.status_code == 401 and attempt == 0:
            _, w = conn(provider, ws_id)
            _access.pop((provider, w), None)
            kw["headers"] = {k: v for k, v in h.items() if k != "Authorization"}
            continue
        return r
    return r


def status(ws_id=0):
    out = {}
    for p in PROVIDERS:
        c, w = conn(p, ws_id)
        out[p] = {"client_set": bool(client(p)), "connected": bool(c), "email": (c or {}).get("email", ""),
                  "scopes": (c or {}).get("scopes", []), "per_project": bool(c) and bool(w)}
    out["google"]["scope_list"] = {k: v[0] for k, v in GOOGLE_SCOPES.items()}
    return out
