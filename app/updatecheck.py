"""Safe update check — DreamOS tells you when a newer version exists. It NEVER installs anything by itself.

  update check             compare this version with the latest one at your update address
  update download          download the new installer into data/updates, verify its SHA-256, and tell you where it is — you run it
  update url <https://…>   set the update address once (a small JSON file you host, or a GitHub "releases/latest" API address)

The update address must be https and must return JSON:
  {"version": "1.0.90", "url": "https://…/DreamOS-Setup-1.0.90.exe", "sha256": "<64 hex>", "notes": "what is new"}
(a GitHub releases/latest response also works: tag_name + an asset whose digest is "sha256:…").
Safety: only https; a download without a SHA-256 is refused; the file is checked against it and deleted when it does not match;
the installer is never started by DreamOS; the download asks the file-write permission. A daily background check only sends a
notification (setting update_check = 0 turns it off). No update address set = nothing is ever contacted.
"""
import hashlib
import re
import time
from pathlib import Path

from . import db


def current():
    base = Path(__file__).resolve().parent
    for p in (base / "VERSION", base.parent / "packaging" / "VERSION"):
        try:
            v = p.read_text().strip()
            if v:
                return v
        except Exception:
            pass
    return "0"


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v).lstrip("vV"))[:4]) or (0,)


def newer(a, b):
    """True when version a is newer than b."""
    ta, tb = vtuple(a), vtuple(b)
    n = max(len(ta), len(tb))
    return ta + (0,) * (n - len(ta)) > tb + (0,) * (n - len(tb))


def _get_json(url):
    import httpx
    if not str(url).lower().startswith("https://"):
        raise ValueError("update address https hote hobe")
    r = httpx.get(url, timeout=15, follow_redirects=True, headers={"User-Agent": "DreamOS-update-check", "Accept": "application/json"})
    r.raise_for_status()
    return r.json()


def normalize(j):
    """-> {version, url, sha256, notes} from our JSON or a GitHub release."""
    if isinstance(j, dict) and j.get("version"):
        return {"version": str(j["version"]), "url": j.get("url", ""), "sha256": (j.get("sha256") or "").lower(), "notes": str(j.get("notes", ""))[:600]}
    if isinstance(j, dict) and j.get("tag_name"):
        asset = next((a for a in j.get("assets", []) if re.search(r"(?i)setup.*\.exe$|\.exe$", a.get("name", ""))), None) or (j.get("assets") or [{}])[0]
        dg = str(asset.get("digest", ""))
        return {"version": str(j["tag_name"]).lstrip("vV"), "url": asset.get("browser_download_url", ""),
                "sha256": dg.split(":", 1)[1].lower() if dg.startswith("sha256:") else "", "notes": str(j.get("body", ""))[:600]}
    raise ValueError("update JSON-e version nai")


def check(fetch=None):
    """-> {"ok", "current", "latest", "newer", "url", "sha256", "notes", "error"} — never raises."""
    cur = current()
    url = db.get_setting("update_url", "")
    if not url:
        return {"ok": False, "current": cur, "error": "update address set kora nai: `update url https://…`"}
    try:
        info = normalize((fetch or _get_json)(url))
    except Exception as e:
        return {"ok": False, "current": cur, "error": f"update check hoyni: {type(e).__name__}: {str(e)[:120]}"}
    info.update({"ok": True, "current": cur, "latest": info["version"], "newer": newer(info["version"], cur), "error": ""})
    return info


def render(r):
    if not r["ok"]:
        return f"ℹ️ DreamOS {r['current']}. {r['error']}"
    if not r["newer"]:
        return f"✅ DreamOS {r['current']} — ekdom notun version-e achho (latest {r['latest']})."
    return (f"🆕 Notun version: {r['latest']} (tomar {r['current']}).\n" + (r["notes"] + "\n" if r["notes"] else "")
            + ("SHA-256 ache — `update download` dile download + verify korbo, install tumi nijei korba." if r["sha256"] else
               "⚠️ Ei update-er SHA-256 dewa nai, tai `update download` kaj korbe na (safety)."))


def download(ctx, fetch_bytes=None):
    r = check()
    if not r["ok"]:
        return r["error"]
    if not r["newer"]:
        return render(r)
    if not r["sha256"] or not re.fullmatch(r"[0-9a-f]{64}", r["sha256"]):
        return "⛔ SHA-256 nai, download korlam na (safety). Update JSON-e sha256 dao."
    if not str(r["url"]).lower().startswith("https://"):
        return "⛔ Download address https na."
    dest_dir = db.DATA / "updates"
    if not ctx.need("files.write", str(dest_dir), f"DreamOS {r['latest']} installer download ({r['url'][:80]}) — install korbo na, shudhu file-ta nambe"):
        return "⛔ File-write permission pai nai."
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9._\-]", "_", r["url"].split("?")[0].rsplit("/", 1)[-1]) or f"DreamOS-{r['latest']}.exe"
    out = dest_dir / name
    h = hashlib.sha256()
    try:
        if fetch_bytes:
            data = fetch_bytes(r["url"])
            h.update(data)
            out.write_bytes(data)
        else:
            import httpx
            with httpx.stream("GET", r["url"], timeout=60, follow_redirects=True) as resp, open(out, "wb") as f:
                resp.raise_for_status()
                total = 0
                for chunk in resp.iter_bytes(1 << 20):
                    total += len(chunk)
                    if total > 600_000_000:
                        raise ValueError("file onek boro")
                    h.update(chunk)
                    f.write(chunk)
    except Exception as e:
        out.unlink(missing_ok=True)
        return f"Download fail: {type(e).__name__}: {str(e)[:120]}"
    if h.hexdigest() != r["sha256"]:
        out.unlink(missing_ok=True)
        return "⛔ Checksum mile ni — file ta muche dilam (noshto ba bhul file). Install korbe na."
    return (f"✅ {r['latest']} download + SHA-256 verify hoyeche.\nFile: {out}\n"
            "Install korte ei file-ta double-click koro (DreamOS ager data rekhei update hobe). Ami nijer theke chalai na.\n\n[[details]]\n[[path:" + str(out) + "]]")


def tick(notify):
    """Daily background check (called from the scheduler). Only notifies, never downloads."""
    if db.get_setting("update_check", "1") == "0" or not db.get_setting("update_url", ""):
        return
    day = time.strftime("%Y%m%d")
    if db.get_setting("update_last_check") == day:
        return
    db.set_setting("update_last_check", day)
    r = check()
    if r["ok"] and r["newer"] and db.get_setting("update_notified") != r["latest"]:
        db.set_setting("update_notified", r["latest"])
        notify("DreamOS update", f"Notun version {r['latest']} ready. Chat-e `update check` bolo.")


RX = re.compile(r"^\s*(?:dreamos\s+)?update\s+(check|download|url|status)\s*[:\-]?\s*(.*?)\s*$|^\s*check\s+(?:for\s+)?updates?\s*$", re.I)


def detect(text):
    t = (text or "").strip()
    if len(t) > 300:
        return None
    m = RX.match(t)
    if not m:
        return None
    verb = (m.group(1) or "check").lower()
    return ("update_" + ("check" if verb == "status" else verb), (m.group(2) or "").strip())


def run(ctx, it):
    if it[0] == "update_url":
        try:
            from . import profile
            if getattr(ctx, "user", None) and ctx.user != profile.owner():
                return "⛔ Update address shudhu admin (Noman) bodlate pare."
        except Exception:
            pass
        u = it[1].strip().strip("<>")
        if not u:
            return f"Ekhon-kar update address: {db.get_setting('update_url', '') or 'nai'}"
        if not u.lower().startswith("https://"):
            return "⛔ Update address https:// diye shuru hote hobe."
        db.set_setting("update_url", u)
        return "✅ Update address save. `update check` diye dekho."
    if it[0] == "update_download":
        return download(ctx)
    return render(check())
