"""Generic connectors: let DreamOS talk to ANY software that has a REST API (Google Ads, Search Console, GA4, WordPress,
Shopify, GitHub, your own SaaS ...). Secrets live only in this PC's database and are NEVER shown to the AI planner.
Safety: reads need 'api.call'; any write (POST/PUT/PATCH/DELETE) needs the high-risk 'api.write' permission per target;
presets can forbid 'go live' payloads (e.g. Google Ads status ENABLED) so DreamOS only ever builds PAUSED drafts."""
import json, re, time
import httpx
from .. import db, vault

PRESETS = {
    "google_ads": {"label": "Google Ads (REST)", "base_url": "https://googleads.googleapis.com/v26", "auth": "oauth2",
                   "fields": ["client_id", "client_secret", "refresh_token", "developer_token", "login_customer_id"],
                   "forbid": r'"status"\s*:\s*"ENABLED"',
                   "note": "Reports: POST /customers/<id>/googleAds:searchStream. Create campaigns only as PAUSED (ENABLED is blocked)."},
    "search_console": {"label": "Google Search Console", "base_url": "https://searchconsole.googleapis.com", "auth": "oauth2",
                       "fields": ["client_id", "client_secret", "refresh_token"], "note": "POST /webmasters/v3/sites/<site>/searchAnalytics/query"},
    "ga4": {"label": "Google Analytics 4 (Data API)", "base_url": "https://analyticsdata.googleapis.com/v1beta", "auth": "oauth2",
            "fields": ["client_id", "client_secret", "refresh_token"], "note": "POST /properties/<id>:runReport"},
    "wordpress": {"label": "WordPress (REST + app password)", "base_url": "https://YOURSITE/wp-json", "auth": "basic",
                  "fields": ["username", "password"], "forbid": r'"status"\s*:\s*"publish"',
                  "note": "Posts/pages are created as draft only (status=publish is blocked)."},
    "shopify": {"label": "Shopify Admin API", "base_url": "https://YOURSHOP.myshopify.com/admin/api/2024-10", "auth": "header",
                "fields": ["token"], "header": "X-Shopify-Access-Token", "forbid": r'"published"\s*:\s*true'},
    "chatwoot": {"label": "Chatwoot (customer inbox)", "base_url": "https://YOUR-CHATWOOT", "auth": "header", "fields": ["token", "account_id"],
                 "header": "api_access_token",
                 "note": "Profile settings > Access token, and account id from the dashboard URL (/app/accounts/<id>/...). DreamOS only reads chats and writes PRIVATE notes; it never replies to customers."},
    "calcom": {"label": "Cal.com (bookings)", "base_url": "https://api.cal.com/v2", "auth": "bearer", "fields": ["token"],
               "extra_headers": {"cal-api-version": "2024-08-13"},
               "note": "Settings > Developer > API keys. Self-hosted: set the base URL of your own Cal.com API. DreamOS only reads bookings."},
    "github": {"label": "GitHub API", "base_url": "https://api.github.com", "auth": "bearer", "fields": ["token"]},
    "notion": {"label": "Notion (notes, docs, tasks)", "base_url": "https://api.notion.com/v1", "auth": "bearer", "fields": ["token"],
               "extra_headers": {"Notion-Version": "2022-06-28"}, "note": "notion.so/my-integrations theke internal integration token; page-e integration share koro"},
    "brevo": {"label": "Brevo (email/SMS marketing)", "base_url": "https://api.brevo.com/v3", "auth": "header", "header": "api-key", "fields": ["token"],
              "note": "Brevo > SMTP & API > API keys"},
    "cloudflare": {"label": "Cloudflare (DNS, cache)", "base_url": "https://api.cloudflare.com/client/v4", "auth": "bearer", "fields": ["token"],
                   "note": "dash.cloudflare.com > My Profile > API Tokens (shudhu dorkari permission dao)"},
    "slack": {"label": "Slack (incoming webhook; bot token = naam slack-bot)", "base_url": "https://slack.com/api", "auth": "bearer", "fields": ["token"],
              "note": "Pathate: api.slack.com/apps > Incoming Webhooks > webhook URL ta token-e dao. PoRte: naam `slack-bot`, token xoxb-…"},
    "discord": {"label": "Discord (channel webhook)", "base_url": "https://discord.com/api", "auth": "bearer", "fields": ["token"],
                "note": "Channel > Edit > Integrations > Webhooks > Copy URL — oi URL ta token-e dao"},
    "figma": {"label": "Figma (design poRa)", "base_url": "https://api.figma.com/v1", "auth": "header", "header": "X-Figma-Token", "fields": ["token"],
              "note": "Figma > Settings > Security > Personal access tokens (File content: read)"},
    "mysql": {"label": "MySQL / MariaDB database (shudhu poRa)", "base_url": "https://db.local", "auth": "bearer", "fields": ["host", "port", "user", "password", "database"],
              "note": "URL ghor-ta bodlio na. Ekta READ-ONLY database user banao (GRANT SELECT) — oi user-er tottho dao. Naam: jemon `db-ecomsuite`."},
    "postgres": {"label": "PostgreSQL database (shudhu poRa)", "base_url": "https://db.local", "auth": "bearer", "fields": ["host", "port", "user", "password", "database"],
                 "note": "URL ghor-ta bodlio na. READ-ONLY role dao. Naam: jemon `db-school`."},
    "sqlite": {"label": "SQLite file (shudhu poRa)", "base_url": "https://db.local", "auth": "bearer", "fields": ["database"],
               "note": "database = .sqlite/.db file-er puro path. Read-only mode-e khule."},
    "custom": {"label": "Custom REST API", "base_url": "", "auth": "bearer", "fields": ["token"]},
}
_tok = {}  # connector id -> (access_token, expires_at)


def public(row):
    """Row safe to show in the UI/AI: secrets masked."""
    sec = json.loads(vault.dec(row["secret_json"]) or "{}")
    return {"id": row["id"], "ws_id": row["ws_id"], "name": row["name"], "preset": row["preset"], "base_url": row["base_url"],
            "auth": row["auth_type"], "fields_set": sorted(k for k, v in sec.items() if v)}


def add(ws_id, name, preset, base_url, secrets, auth=None):
    p = PRESETS.get(preset) or PRESETS["custom"]
    name = re.sub(r"[^\w\-]", "", name.strip().lower())[:30]
    if not name:
        raise ValueError("naam dao")
    base = (base_url or p["base_url"]).rstrip("/")
    if not re.match(r"^https?://[^\s/]+", base) or "YOUR" in base:
        raise ValueError("base_url thik koro (https://...)")
    sec = {k: v for k, v in (secrets or {}).items() if v}
    db.x("DELETE FROM connectors WHERE ws_id=? AND name=?", (ws_id, name))
    return db.x("INSERT INTO connectors(ws_id,name,preset,base_url,auth_type,secret_json,created) VALUES(?,?,?,?,?,?,?)",
                (ws_id, name, preset if preset in PRESETS else "custom", base, auth or p["auth"], vault.enc(json.dumps(sec)), time.time()))


def find(ws_id, name):
    return db.q("SELECT * FROM connectors WHERE name=? AND ws_id IN (?,0) ORDER BY ws_id DESC", (name.lower(), ws_id), one=True)


def _access_token(row, sec):
    t = _tok.get(row["id"])
    if t and t[1] > time.time() + 30:
        return t[0]
    r = httpx.post("https://oauth2.googleapis.com/token", timeout=30, data={
        "client_id": sec.get("client_id"), "client_secret": sec.get("client_secret"),
        "refresh_token": sec.get("refresh_token"), "grant_type": "refresh_token"})
    if r.status_code >= 400:
        raise RuntimeError(f"OAuth token fail: {r.text[:200]}")
    d = r.json()
    _tok[row["id"]] = (d["access_token"], time.time() + int(d.get("expires_in", 3000)))
    return d["access_token"]


def _headers(row, sec):
    preset = PRESETS.get(row["preset"], PRESETS["custom"])
    h = {"Accept": "application/json"}
    a = row["auth_type"]
    if a == "oauth2":
        h["Authorization"] = "Bearer " + _access_token(row, sec)
        if sec.get("developer_token"):
            h["developer-token"] = sec["developer_token"]
        if sec.get("login_customer_id"):
            h["login-customer-id"] = sec["login_customer_id"]
    elif a == "basic":
        import base64
        h["Authorization"] = "Basic " + base64.b64encode(f"{sec.get('username','')}:{sec.get('password','')}".encode()).decode()
    elif a == "header":
        h[preset.get("header", "X-API-Key")] = sec.get("token", "")
    else:
        h["Authorization"] = "Bearer " + sec.get("token", "")
    h.update(preset.get("extra_headers", {}))
    return h


def call(ctx, name, method, path, params=None, body=None):
    row = find(ctx.ws_id, name)
    if not row:
        return f"Connector '{name}' nai. Control center > Connectors e add koro."
    method = method.upper()
    if method not in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"):
        return "method thik na"
    if not path.startswith("/") or "://" in path or ".." in path:   # can never be redirected to another host
        return "path '/' diye shuru hote hobe (full URL cholbe na)"
    payload = json.dumps(body, ensure_ascii=False) if body is not None else ""
    forbid = PRESETS.get(row["preset"], {}).get("forbid")
    if forbid and re.search(forbid, payload):
        return "BLOCKED: ei payload kichu 'live/publish' kore dibe. DreamOS shudhu draft/PAUSED banay — publish tumi nijei koro."
    write = method in ("POST", "PUT", "PATCH", "DELETE")
    readish_post = write and re.search(r"(:search|searchStream|:runReport|searchAnalytics/query|/query\b|:batchGet)", path)  # report endpoints use POST but only read
    if write and not readish_post:
        if not ctx.need("api.write", f"{row['name']} {method} {path}", f"{row['name']} e CHANGE korte: {method} {path} {payload[:150]}"):
            return "DENIED"
    elif not ctx.need("api.call", row["name"], f"{row['name']} theke data ana ({method} {path})"):
        return "DENIED"
    sec = json.loads(vault.dec(row["secret_json"]) or "{}")
    r = httpx.request(method, row["base_url"] + path, params=params or None, json=body if body is not None else None,
                      headers=_headers(row, sec), timeout=60, follow_redirects=False)
    txt = r.text
    for v in sec.values():            # secrets can never echo back into the AI's context
        if v and len(str(v)) > 6:
            txt = txt.replace(str(v), "***")
    return f"HTTP {r.status_code}\n{txt[:6000]}"
