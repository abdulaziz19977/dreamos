"""WordPress agent — manage Noman's own WordPress sites through the REST API with an Application Password.
Noman generates the Application Password in WP admin (Users -> Profile -> Application Passwords) and gives it once; DreamOS stores it
encrypted and uses it as an auth header. DreamOS never types it into a web form and never creates the password itself.
Reading is free; creating/updating/publishing/deleting posts or changing plugins needs Noman's approval (publish/delete are high-risk).
 wp add <name> <url> <user> <app password>   |  wp list  |  wp del <name>
 wp <name> info | posts | plugins            |  natural: "shopnow site-e ekta blog draft koro"
"""
import base64
import json
import re

from . import db


def _sites():
    try:
        return json.loads(db.get_setting("wp_sites") or "[]")
    except Exception:
        return []


def _save(ss):
    db.set_setting("wp_sites", json.dumps(ss, ensure_ascii=False))


def get_site(name):
    return next((s for s in _sites() if s["name"] == (name or "").lower()), None)


def add(name, url, user, app_password):
    name = re.sub(r"[^a-z0-9_-]", "", (name or "").lower())[:40]
    if not name or not re.match(r"^https?://", url or ""):
        return "Ebhabe dao: `wp add <naam> https://site.com <wp-username> <application-password>`"
    url = url.rstrip("/")
    ss = [s for s in _sites() if s["name"] != name]
    ss.append({"name": name, "url": url, "user": user})
    _save(ss)
    db.set_setting(f"wp_pw_{name}", (app_password or "").replace(" ", ""))   # app passwords are shown with spaces; store without
    return f"✅ WordPress site '{name}' add korlam ({url}). Ekhon: `wp {name} info`, ba \"{name} site-e ekta blog draft koro\"."


def remove(name):
    name = (name or "").lower()
    _save([s for s in _sites() if s["name"] != name])
    db.x("DELETE FROM settings WHERE key=?", (f"wp_pw_{name}",))
    return f"'{name}' bad dilam."


def listing():
    ss = _sites()
    if not ss:
        return ("🌐 Kono WordPress site add kora nei. `wp add <naam> https://site.com <username> <application-password>`.\n"
                "Application Password banao: WP admin → Users → Profile → Application Passwords (password tumi banabe, ami na).")
    return "🌐 WordPress sites:\n" + "\n".join(f"• {s['name']} — {s['url']} (user: {s['user']})" for s in ss) + "\n\n`wp <naam> info | posts | plugins`"


def _auth(name):
    s = get_site(name)
    if not s:
        return None, None
    pw = db.get_setting(f"wp_pw_{name}")
    if not pw:
        return s, None
    tok = base64.b64encode(f"{s['user']}:{pw}".encode()).decode()
    return s, {"Authorization": "Basic " + tok, "User-Agent": "DreamOS-WP/1.0"}


def _api(name, method, path, **kw):
    import httpx
    s, headers = _auth(name)
    if not s:
        return None, f"'{name}' naame WP site nei. `wp list` dekho."
    if not headers:
        return None, f"'{name}'-er application password nei. Abar add koro: `wp add {name} {s['url']} {s['user']} <app-password>`."
    url = s["url"] + "/wp-json" + path
    try:
        r = httpx.request(method, url, headers=headers, timeout=30, **kw)
    except Exception as ex:
        return None, f"'{name}' ({url}) e connect kora gelo na: {str(ex)[:120]}"
    if r.status_code == 401:
        return None, f"'{name}': username / application password thik na (401). Abar add koro."
    if r.status_code >= 400:
        return None, f"'{name}': WP error {r.status_code} — {r.text[:200]}"
    try:
        return r.json(), None
    except Exception:
        return r.text, None


# ---------------- read ----------------
def info(ctx, name):
    if not ctx.need("wp.read", name, f"'{name}' WordPress site-er tottho pora (read-only)"):
        return "DENIED"
    root, err = _api(name, "GET", "/")
    if err:
        return err
    out = [f"🌐 {root.get('name', name)} — {root.get('description', '')}", f"URL: {root.get('url', '')}"]
    pl, _ = _api(name, "GET", "/wp/v2/plugins")
    if isinstance(pl, list):
        active = [p for p in pl if p.get("status") == "active"]
        out.append(f"Plugins: {len(pl)} ({len(active)} active)")
    posts, _ = _api(name, "GET", "/wp/v2/posts?per_page=1&status=publish")
    return "\n".join(out)


def posts(ctx, name, status="publish,draft"):
    if not ctx.need("wp.read", name, f"'{name}' site-er post list pora"):
        return "DENIED"
    data, err = _api(name, "GET", f"/wp/v2/posts?per_page=15&status={status}&context=edit")
    if err:
        return err
    if not isinstance(data, list) or not data:
        return "Kono post pelam na."
    return "📝 Posts:\n" + "\n".join(f"#{p['id']} [{p.get('status')}] {p.get('title', {}).get('rendered', '')[:70]}" for p in data)


def plugins(ctx, name):
    if not ctx.need("wp.read", name, f"'{name}' site-er plugin list pora"):
        return "DENIED"
    data, err = _api(name, "GET", "/wp/v2/plugins")
    if err:
        return err + " (Plugin REST-er jonno admin app-password + WP 5.5+ lage)"
    if not isinstance(data, list):
        return "Plugin list pelam na."
    return "🔌 Plugins:\n" + "\n".join(f"{'🟢' if p.get('status') == 'active' else '⚪'} {p.get('name', '')} v{p.get('version', '')}" for p in data)


# ---------------- write (approval-gated) ----------------
def draft_post(ctx, name, title, content):
    if not ctx.need("wp.write", name, f"'{name}' site-e ekta DRAFT post banabe: \"{title[:60]}\" (publish na, draft)"):
        return "DENIED"
    data, err = _api(name, "POST", "/wp/v2/posts", json={"title": title, "content": content, "status": "draft"})
    if err:
        return err
    return f"✅ Draft post banalam (#{data.get('id')}): {title[:60]}. Dekhe nao, publish korte: `wp {name} publish {data.get('id')}`."


def update_post(ctx, name, post_id, fields):
    if not ctx.need("wp.write", name, f"'{name}' site-er post #{post_id} bodlabe"):
        return "DENIED"
    data, err = _api(name, "POST", f"/wp/v2/posts/{int(post_id)}", json=fields)
    if err:
        return err
    return f"✅ Post #{post_id} update korlam."


def publish_post(ctx, name, post_id):
    if not ctx.need("wp.publish", f"{name}#{post_id}", f"'{name}' site-e post #{post_id} LIVE PUBLISH korbe"):
        return "DENIED"
    data, err = _api(name, "POST", f"/wp/v2/posts/{int(post_id)}", json={"status": "publish"})
    if err:
        return err
    return f"✅ Post #{post_id} LIVE publish holo: {data.get('link', '')}"


def detect(text):
    m = re.match(r"^\s*wp\s+add\s+(\S+)\s+(https?://\S+)\s+(\S+)\s+(.+)$", text, re.I)
    if m:
        return ("wp_add", m.group(1), m.group(2), m.group(3), m.group(4).strip())
    if re.match(r"^\s*wp\s+(list|sites)\s*$", text, re.I):
        return ("wp_list",)
    m = re.match(r"^\s*wp\s+del\s+(\S+)\s*$", text, re.I)
    if m:
        return ("wp_del", m.group(1))
    m = re.match(r"^\s*wp\s+(\S+)\s+(info|posts|plugins)\s*$", text, re.I)
    if m:
        return ("wp_cmd", m.group(1).lower(), m.group(2).lower())
    m = re.match(r"^\s*wp\s+(\S+)\s+publish\s+(\d+)\s*$", text, re.I)
    if m:
        return ("wp_publish", m.group(1).lower(), int(m.group(2)))
    return None
