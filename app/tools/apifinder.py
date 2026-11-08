"""Searchable copy of github.com/public-apis/public-apis (MIT, notice in app/data/public-apis.NOTICE): 1,400+ free/public APIs
by category with auth type, HTTPS and CORS. Used by `api: <need>` and by the dev loop when a task needs an outside API.
Read-only, offline. The list is community data: DreamOS treats it as untrusted text."""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "data" / "public-apis.md"
_cache = {"items": None}
ROW = re.compile(r"^\|\s*\[([^\]]+)\]\(([^)]+)\)\s*\|\s*(.*?)\s*\|\s*`?([^|`]*?)`?\s*\|\s*(Yes|No)\s*\|\s*([^|]*?)\s*\|")
STOP = {"for", "the", "and", "free", "api", "apis", "a", "to", "of", "with", "lagbe", "chai", "dao", "amar", "jonno"}


def load():
    if _cache["items"] is not None:
        return _cache["items"]
    items, cat = [], ""
    for line in SRC.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("### "):
            cat = line[4:].strip()
            continue
        m = ROW.match(line)
        if m and cat:
            items.append({"name": m.group(1).strip(), "url": m.group(2).strip(), "desc": m.group(3).strip(), "auth": (m.group(4) or "No").strip() or "No",
                          "https": m.group(5) == "Yes", "cors": m.group(6).strip(), "category": cat})
    _cache["items"] = items
    return items


def search(q, n=10, no_auth=False):
    words = [w for w in re.findall(r"[a-z0-9+#.]{2,}", q.lower()) if w not in STOP]
    if not words:
        return []
    out = []
    for it in load():
        if no_auth and it["auth"] != "No":
            continue
        name, desc, cat = it["name"].lower(), it["desc"].lower(), it["category"].lower()
        s = sum(4 for w in words if w in name) + sum(5 for w in words if w in cat) + sum(2 for w in words if w in desc)
        if s:
            out.append((s + (0.5 if it["https"] else -2), it))
    out.sort(key=lambda x: -x[0])
    return [i for _, i in out[:n]]


def format_hits(hits):
    return "\n".join(f"• {h['name']} [{h['category']}] — {h['desc'][:180]} · auth: {h['auth']} · {'HTTPS' if h['https'] else 'no HTTPS'}\n  {h['url']}" for h in hits)


def categories():
    return sorted({i["category"] for i in load()})
