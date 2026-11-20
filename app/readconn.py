"""Read-only connectors — GitHub, Notion, Google Drive. Ask in chat, DreamOS READS and shows (this module never writes). GitHub writes live in ghwrite.py, behind a permission prompt.

  github repos                          your newest repositories
  github issues owner/repo              open issues        github prs owner/repo     open pull requests
  github ci owner/repo                  latest CI / Actions runs (pass / fail)
  github file owner/repo path/to/file   a text file's content (first ~4000 chars)
  notion search <words>                 pages/databases matching the words
  notion page <id or link>              a page's text (headings, paragraphs, to-dos, lists)
  gdrive search <words>                 files in your Google Drive (name + content search)
  gdrive read <id>                      a Doc / Sheet / Slides / text file as plain text

Setup: github + notion = Control center > Connectors (preset `github` / `notion`, name them github / notion; token only).
       Google Drive = Control center > Apps > Google, tick `drive_read`, Connect.
Safety: GET-only on fixed hosts (api.github.com / api.notion.com / googleapis.com), no redirects, secrets masked, long text capped,
file contents scanned for keys/tokens before they reach the chat, and every call asks the normal `api.call` permission.
"""
import base64
import json
import re

import httpx

from . import oauth, secretscan, vault
from .tools import connect

GH = "https://api.github.com"
NO = "https://api.notion.com/v1"
DRV = "https://www.googleapis.com/drive/v3"
FG = "https://api.figma.com/v1"
CAP = 4000
SIZE_CAP = 1_000_000
REPO_RX = re.compile(r"^[\w.\-]{1,100}/[\w.\-]{1,100}$")
ID_RX = re.compile(r"[0-9a-f]{32}", re.I)
TEXT_MIME = ("text/", "application/json", "application/xml")


def _http(url, headers, params=None, json_body=None):
    """The ONE network call. GET (or Notion's read-only POST /search). -> (status, parsed json or text). Replaced by a fake in tests."""
    if not url.startswith((GH + "/", NO + "/", DRV + "/", FG + "/")):
        raise ValueError("host allowed na")
    r = httpx.request("POST" if json_body is not None else "GET", url, headers=headers, params=params, json=json_body, timeout=40, follow_redirects=False)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text


def mask(text):
    """Keys / tokens inside fetched text never reach the chat."""
    t = str(text or "")
    for _kind, rx in secretscan.PATTERNS:
        t = rx.sub(lambda m: (m.group(0)[:4] + "…***") if not m.groups() else m.group(0).replace(m.group(1), "***"), t)
    return t


def _row(ctx, name, hint):
    row = connect.find(ctx.ws_id, name)
    if not row:
        return None, f"`{name}` connector nai. Control center > Connectors > preset `{name}`, naam `{name}` — {hint}"
    return row, ""


def _scrub(row, text):
    try:
        for v in json.loads(vault.dec(row["secret_json"]) or "{}").values():
            if v and len(str(v)) > 6:
                text = text.replace(str(v), "***")
    except Exception:
        pass
    return text


def _short(s, n=300):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def _err(st, body, what):
    msg = body.get("message") if isinstance(body, dict) else str(body)[:120]
    hint = " — token ba permission thik koro." if st in (401, 403, 404) else ""
    return f"{what}: HTTP {st} {_short(msg, 120)}{hint}"


# ------------------------------------------------------------------ GitHub
def github(ctx, sub, arg=""):
    row, miss = _row(ctx, "github", "token (repo read) dao")
    if miss:
        return miss
    if not ctx.need("api.call", "github", f"GitHub theke poRte (read-only): {sub} {arg}".strip()):
        return "DENIED"
    sec = json.loads(vault.dec(row["secret_json"]) or "{}")
    h = {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + sec.get("token", ""), "X-GitHub-Api-Version": "2022-11-28"}
    parts = arg.split(None, 1)
    repo = parts[0].strip("/") if parts else ""
    if sub != "repos" and not REPO_RX.match(repo):
        return f"Repo likho owner/repo ovabe: `github {sub} dreamlanceit-collab/dreamos`"
    if sub == "repos":
        st, d = _http(GH + "/user/repos", h, {"sort": "updated", "per_page": 15})
        if st != 200 or not isinstance(d, list):
            return _scrub(row, _err(st, d, "GitHub repos"))
        out = [f"• {r['full_name']}{' 🔒' if r.get('private') else ''} — updated {str(r.get('pushed_at') or r.get('updated_at'))[:10]}, {r.get('open_issues_count', 0)} open issue" for r in d]
        return "🐙 **GitHub repos** (newest age)\n" + ("\n".join(out) or "(kono repo nai)")
    if sub == "issues":
        st, d = _http(f"{GH}/repos/{repo}/issues", h, {"state": "open", "per_page": 20})
        if st != 200 or not isinstance(d, list):
            return _scrub(row, _err(st, d, f"{repo} issues"))
        d = [i for i in d if "pull_request" not in i][:12]
        return f"🐙 **{repo} — open issues ({len(d)})**\n" + ("\n".join(f"• #{i['number']} {_short(i['title'], 110)} — {i['user']['login']}, {str(i['created_at'])[:10]}" for i in d) or "Kono open issue nai ✅")
    if sub == "prs":
        st, d = _http(f"{GH}/repos/{repo}/pulls", h, {"state": "open", "per_page": 12})
        if st != 200 or not isinstance(d, list):
            return _scrub(row, _err(st, d, f"{repo} PRs"))
        return f"🐙 **{repo} — open pull requests ({len(d)})**\n" + ("\n".join(f"• #{p['number']} {_short(p['title'], 110)} — {p['user']['login']}{' (draft)' if p.get('draft') else ''}, {p['head']['ref']} → {p['base']['ref']}" for p in d) or "Kono open PR nai ✅")
    if sub == "ci":
        st, d = _http(f"{GH}/repos/{repo}/actions/runs", h, {"per_page": 8})
        if st != 200 or not isinstance(d, dict):
            return _scrub(row, _err(st, d, f"{repo} CI"))
        runs = d.get("workflow_runs", [])[:8]
        ic = {"success": "✅", "failure": "❌", "cancelled": "⚪", "timed_out": "⏱"}
        return f"🐙 **{repo} — latest CI runs**\n" + ("\n".join(f"• {ic.get(r.get('conclusion'), '🔄' if r.get('status') != 'completed' else '❔')} {_short(r.get('name'), 50)} · {r.get('head_branch')} · {r.get('conclusion') or r.get('status')} · {str(r.get('created_at'))[:16]}" for r in runs) or "Kono CI run nai.")
    if sub == "file":
        path = (parts[1].strip() if len(parts) > 1 else "").strip("/")
        if not path or ".." in path or path.startswith(("/", "\\")):
            return "File path likho: `github file owner/repo src/app.py`"
        st, d = _http(f"{GH}/repos/{repo}/contents/{path}", h)
        if st != 200 or not isinstance(d, dict) or d.get("type") != "file":
            return _scrub(row, _err(st, d, f"{repo}/{path}") if st != 200 else f"{path} file na (folder hote pare).")
        if d.get("size", 0) > 200_000:
            return f"{path} onek boro ({d.get('size')} byte) — chat-e dekhano jabe na."
        try:
            raw = base64.b64decode(d.get("content", "")).decode("utf-8")
        except Exception:
            return f"{path} text file na (binary)."
        txt = mask(raw)
        return f"🐙 **{repo}/{path}**\n```\n{txt[:CAP]}\n```" + (f"\n(…{len(txt) - CAP} char aro ache)" if len(txt) > CAP else "")
    return "github repos | issues | prs | ci | file"


# ------------------------------------------------------------------ Notion
def _nt_title(o):
    if o.get("object") == "database":
        return "".join(t.get("plain_text", "") for t in o.get("title", [])) or "(untitled db)"
    for p in (o.get("properties") or {}).values():
        if p.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in p.get("title", [])) or "(untitled)"
    return "(untitled)"


def _nt_text(b):
    t = b.get("type", "")
    d = b.get(t) or {}
    s = "".join(x.get("plain_text", "") for x in d.get("rich_text", []))
    if t.startswith("heading"):
        return "\n" + "#" * int(t[-1] if t[-1].isdigit() else 1) + " " + s
    if t == "to_do":
        return ("[x] " if d.get("checked") else "[ ] ") + s
    if t in ("bulleted_list_item", "numbered_list_item"):
        return "• " + s
    if t == "quote":
        return "> " + s
    if t == "code":
        return "```\n" + s + "\n```"
    return s


def notion(ctx, sub, arg=""):
    row, miss = _row(ctx, "notion", "integration token dao ar page-e integration share koro")
    if miss:
        return miss
    if not ctx.need("api.call", "notion", f"Notion theke poRte (read-only): {sub} {arg}"[:140]):
        return "DENIED"
    sec = json.loads(vault.dec(row["secret_json"]) or "{}")
    h = {"Accept": "application/json", "Authorization": "Bearer " + sec.get("token", ""), "Notion-Version": "2022-06-28"}
    if sub == "search":
        st, d = _http(NO + "/search", h, json_body={"query": arg[:200], "page_size": 10})
        if st != 200 or not isinstance(d, dict):
            return _scrub(row, _err(st, d, "Notion search"))
        res = d.get("results", [])
        return f"📓 **Notion — \"{_short(arg, 40)}\" ({len(res)})**\n" + ("\n".join(f"• {_nt_title(o)} — {o.get('object')} · `{o.get('id', '').replace('-', '')}` · {str(o.get('last_edited_time'))[:10]}" for o in res) or "Kichu pai nai (page-e integration share kora ache?)")
    if sub == "page":
        m = ID_RX.search(arg.replace("-", ""))
        if not m:
            return "Page id ba link dao: `notion page <id>`"
        pid = m.group(0)
        st, pg = _http(f"{NO}/pages/{pid}", h)
        if st != 200 or not isinstance(pg, dict):
            return _scrub(row, _err(st, pg, "Notion page"))
        st, bl = _http(f"{NO}/blocks/{pid}/children", h, {"page_size": 60})
        if st != 200 or not isinstance(bl, dict):
            return _scrub(row, _err(st, bl, "Notion blocks"))
        txt = mask("\n".join(x for x in (_nt_text(b) for b in bl.get("results", [])) if x.strip()))
        return f"📓 **{_nt_title(pg)}**\n\n{txt[:CAP]}" + (f"\n(…{len(txt) - CAP} char aro)" if len(txt) > CAP else "") + ("\n(page-e aro block ache)" if bl.get("has_more") else "")
    return "notion search <words> | notion page <id>"


# ------------------------------------------------------------------ Google Drive
def gdrive(ctx, sub, arg=""):
    if not oauth.connected("google", ctx.ws_id, "drive_read"):
        return "Google Drive read permission nai. Control center > Apps > Google: `drive_read` tik diye Connect koro."
    if not ctx.need("api.call", "google drive", f"Google Drive theke poRte (read-only): {sub} {arg}"[:140]):
        return "DENIED"

    def get(url, **kw):
        r = oauth.api("google", ctx.ws_id, "GET", url, **kw)
        try:
            return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else r.text)
        except Exception:
            return r.status_code, r.text
    if sub == "search":
        q = arg.replace("\\", "\\\\").replace("'", "\\'")[:120]
        st, d = get(DRV + "/files", params={"q": f"(name contains '{q}' or fullText contains '{q}') and trashed=false", "pageSize": 10,
                                            "fields": "files(id,name,mimeType,modifiedTime)", "orderBy": "modifiedTime desc"})
        if st != 200 or not isinstance(d, dict):
            return _err(st, d, "Drive search")
        fl = d.get("files", [])
        kind = lambda m: {"application/vnd.google-apps.document": "Doc", "application/vnd.google-apps.spreadsheet": "Sheet", "application/vnd.google-apps.presentation": "Slides",
                          "application/vnd.google-apps.folder": "Folder", "application/pdf": "PDF"}.get(m, m.split("/")[-1][:12])
        return f"📁 **Drive — \"{_short(arg, 40)}\" ({len(fl)})**\n" + ("\n".join(f"• {f['name']} — {kind(f['mimeType'])} · `{f['id']}` · {str(f.get('modifiedTime'))[:10]}" for f in fl) or "Kichu pai nai.") + ("\n\nPoRte: `gdrive read <id>`" if fl else "")
    if sub == "read":
        fid = re.sub(r"[^\w\-]", "", arg.strip().split("/d/")[-1].split("/")[0])[:80]
        if not fid:
            return "File id dao: `gdrive read <id>`"
        st, meta = get(f"{DRV}/files/{fid}", params={"fields": "id,name,mimeType,size"})
        if st != 200 or not isinstance(meta, dict):
            return _err(st, meta, "Drive file")
        mt = meta.get("mimeType", "")
        exp = {"application/vnd.google-apps.document": "text/plain", "application/vnd.google-apps.presentation": "text/plain", "application/vnd.google-apps.spreadsheet": "text/csv"}.get(mt)
        if exp:
            st, body = get(f"{DRV}/files/{fid}/export", params={"mimeType": exp})
        elif mt.startswith(TEXT_MIME):
            if int(meta.get("size") or 0) > SIZE_CAP:
                return f"{meta['name']} onek boro — chat-e poRte parbo na."
            st, body = get(f"{DRV}/files/{fid}", params={"alt": "media"})
        else:
            return f"{meta.get('name')} ({mt}) — ei type poRte pari na (Doc/Sheet/Slides/text/csv/json pari)."
        if st != 200:
            return _err(st, body, "Drive read")
        txt = mask(body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, indent=1))
        return f"📁 **{meta['name']}**\n```\n{txt[:CAP]}\n```" + (f"\n(…{len(txt) - CAP} char aro)" if len(txt) > CAP else "")
    return "gdrive search <words> | gdrive read <id>"


# ------------------------------------------------------------------ commands
# ------------------------------------------------------------------ Figma (read-only design spec)
FIG_URL = re.compile(r"figma\.com/(?:file|design|proto)/([A-Za-z0-9]{10,40})(?:/[^?\s]*)?(?:\?[^\s]*?node-id=([0-9]+[-:%A0-9]+))?", re.I)


def _hex(c):
    try:
        return "#%02x%02x%02x" % (round(c["r"] * 255), round(c["g"] * 255), round(c["b"] * 255))
    except Exception:
        return ""


def _fig_walk(n, depth, out, colors, fonts, max_lines=120):
    if len(out) >= max_lines:
        return
    bb = n.get("absoluteBoundingBox") or {}
    size = f" {round(bb.get('width', 0))}×{round(bb.get('height', 0))}" if bb else ""
    fills = [_hex(f.get("color") or {}) for f in (n.get("fills") or []) if f.get("type") == "SOLID" and f.get("visible", True)]
    fills = [f for f in fills if f]
    for f in fills:
        colors[f] = colors.get(f, 0) + 1
    extra = ""
    if n.get("type") == "TEXT":
        st = n.get("style") or {}
        font = f"{st.get('fontFamily', '?')} {round(st.get('fontSize', 0))}px/{st.get('fontWeight', '')}"
        fonts[font] = fonts.get(font, 0) + 1
        extra = f' "{_short(n.get("characters", ""), 70)}" [{font}]'
    if n.get("layoutMode"):
        extra += f" layout={n['layoutMode'].lower()} gap={n.get('itemSpacing', 0)} pad={n.get('paddingTop', 0)}/{n.get('paddingRight', 0)}/{n.get('paddingBottom', 0)}/{n.get('paddingLeft', 0)}"
    if n.get("cornerRadius"):
        extra += f" radius={n['cornerRadius']}"
    out.append("  " * depth + f"- {n.get('type', '?').lower()} `{_short(n.get('name', ''), 40)}`{size}{(' fill ' + fills[0]) if fills else ''}{extra}")
    for ch in (n.get("children") or [])[:40]:
        _fig_walk(ch, depth + 1, out, colors, fonts, max_lines)


def figma(ctx, sub, arg=""):
    row, miss = _row(ctx, "figma", "personal access token dao (File content: read)")
    if miss:
        return miss
    m = FIG_URL.search(arg or "")
    key = m.group(1) if m else (arg.split()[0] if re.match(r"^[A-Za-z0-9]{10,40}(\s|$)", arg or "") else "")
    node = (m.group(2) if m and m.group(2) else "").replace("%3A", ":").replace("-", ":")
    if not key:
        return "Figma link dao: `figma file https://www.figma.com/design/<key>/…` ba frame-er link (node-id shoho): `figma frame <link>`"
    if not ctx.need("api.call", "figma", f"Figma theke design poRte (read-only): {sub} {key[:10]}… {node}"[:140]):
        return "DENIED"
    sec = json.loads(vault.dec(row["secret_json"]) or "{}")
    h = {"X-Figma-Token": sec.get("token", "")}
    if sub == "file" or not node:
        st, d = _http(f"{FG}/files/{key}", h, {"depth": 2})
        if st != 200 or not isinstance(d, dict):
            return _scrub(row, _err(st, d, "Figma file"))
        L = [f"🎨 **{_short(d.get('name', ''), 80)}** — last change {str(d.get('lastModified', ''))[:10]}"]
        for pg in (d.get("document", {}).get("children") or [])[:12]:
            L.append(f"\n📄 {_short(pg.get('name', ''), 50)}")
            for fr in (pg.get("children") or [])[:25]:
                bb = fr.get("absoluteBoundingBox") or {}
                L.append(f"  • {_short(fr.get('name', ''), 50)} ({fr.get('type', '').lower()}, {round(bb.get('width', 0))}×{round(bb.get('height', 0))}) — node `{fr.get('id')}`")
        L.append("\nEkta frame-er puro spec: Figma-te frame select kore link copy koro → `figma frame <link>`")
        return "\n".join(L)[:CAP]
    st, d = _http(f"{FG}/files/{key}/nodes", h, {"ids": node, "depth": 5})
    if st != 200 or not isinstance(d, dict):
        return _scrub(row, _err(st, d, "Figma frame"))
    doc = ((d.get("nodes") or {}).get(node) or {}).get("document")
    if not doc:
        return "Oi node pai ni (link-e node-id thik ache?)."
    out, colors, fonts = [], {}, {}
    _fig_walk(doc, 0, out, colors, fonts)
    top = lambda dct, n: ", ".join(k for k, _ in sorted(dct.items(), key=lambda x: -x[1])[:n])
    img = ""
    st2, im = _http(f"{FG}/images/{key}", h, {"ids": node, "format": "png", "scale": 1})
    if st2 == 200 and isinstance(im, dict) and (im.get("images") or {}).get(node):
        img = f"\n🖼 Preview (kichu-khon por expire hoy): {im['images'][node]}"
    txt = mask("\n".join(out))
    return (f"🎨 **Frame: {_short(doc.get('name', ''), 60)}** — design spec (code banate eta use koro)\nColors: {top(colors, 8) or '-'}\nFonts: {top(fonts, 5) or '-'}\n\n{txt[:3200]}"
            + ("\n(… aro layer ache)" if len(out) >= 120 or len(txt) > 3200 else "") + img
            + f"\n\n[[chips:🛠 Ei design-e page banao|ei Figma spec onujayi HTML/CSS page banao]]")


GH_RX = re.compile(r"^\s*github\s+(repos?|issues?|prs?|pulls?|ci|actions|file|cat)\b\s*(.*)$", re.I | re.S)
NT_RX = re.compile(r"^\s*notion\s+(search|find|page|read|open)\b\s*[:\-]?\s*(.*)$", re.I | re.S)
GD_RX = re.compile(r"^\s*(?:gdrive|g-drive|google\s*drive)\s+(search|find|read|open|cat)\b\s*[:\-]?\s*(.*)$", re.I | re.S)
_GH = {"repo": "repos", "repos": "repos", "issue": "issues", "issues": "issues", "pr": "prs", "prs": "prs", "pull": "prs", "pulls": "prs", "ci": "ci", "actions": "ci", "file": "file", "cat": "file"}


def detect(text):
    t = (text or "").strip()
    if len(t) > 400:
        return None
    m = GH_RX.match(t)
    if m:
        return ("readconn", "github", _GH[m.group(1).lower()], m.group(2).strip())
    m = NT_RX.match(t)
    if m:
        return ("readconn", "notion", "search" if m.group(1).lower() in ("search", "find") else "page", m.group(2).strip())
    m = re.match(r"^\s*figma\s+(file|frame|read|open)\b\s*[:\-]?\s*(.+)$", t, re.I | re.S)
    if m:
        return ("readconn", "figma", "file" if m.group(1).lower() == "file" else "frame", m.group(2).strip())
    m = GD_RX.match(t)
    if m:
        return ("readconn", "gdrive", "search" if m.group(1).lower() in ("search", "find") else "read", m.group(2).strip())
    return None


def run(ctx, service, sub, arg):
    try:
        return {"github": github, "notion": notion, "gdrive": gdrive, "figma": figma}[service](ctx, sub, arg)
    except httpx.HTTPError as e:
        return f"{service} e connect hoy ni: {type(e).__name__}"
    except Exception as e:
        return f"{service} read fail: {type(e).__name__}: {str(e)[:150]}"
