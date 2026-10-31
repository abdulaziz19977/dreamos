"""Searchable copy of github.com/ripienaar/free-for-dev (CC BY 4.0, attribution kept in app/data). Read-only, offline."""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "data" / "free-for-dev.md"
_cache = {"items": None}
LINK = re.compile(r"^(\s*)[*\-]\s+\[([^\]]+)\]\(([^)]+)\)\s*(?:[-–:]\s*(.*))?$")


def load():
    if _cache["items"] is not None:
        return _cache["items"]
    items, sec, parent = [], "", None
    for line in SRC.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            sec, parent = line[3:].strip(), None
            continue
        m = LINK.match(line)
        if not m or not sec:
            continue
        indent, name, url, desc = len(m.group(1)), m.group(2).strip(), m.group(3).strip(), (m.group(4) or "").strip()
        if indent <= 2:
            parent = name
            items.append({"name": name, "url": url, "desc": desc, "section": sec, "parent": ""})
        else:
            items.append({"name": f"{parent} › {name}" if parent else name, "url": url, "desc": desc, "section": sec, "parent": parent or ""})
    _cache["items"] = items
    return items


def search(q, n=8):
    words = [w for w in re.findall(r"[a-z0-9+#.]{2,}", q.lower()) if w not in {"for", "the", "and", "free", "tool", "service", "a", "to", "of", "with"}]
    if not words:
        return []
    scored = []
    for it in load():
        name, desc, sec = it["name"].lower(), it["desc"].lower(), it["section"].lower()
        s = sum(4 for w in words if w in name) + sum(6 for w in words if w in sec) + sum(2 for w in words if w in desc)
        if s:
            scored.append((s + (0.5 if it["desc"] else 0), it))
    scored.sort(key=lambda x: -x[0])
    return [i for _, i in scored[:n]]


def sections():
    return sorted({i["section"] for i in load()})


def format_hits(hits):
    return "\n".join(f"• {h['name']} — {h['desc'][:220]}\n  {h['url']}" for h in hits)
