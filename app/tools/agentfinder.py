"""Searchable copy of github.com/ashishpatel26/500-AI-Agents-Projects (MIT, notice in app/data/agents-catalog.NOTICE):
the 21 runnable example agents of the repo + 110+ links to agent projects by framework / industry.
Used by `agent: <need>`. Read-only and offline. The list is community data: DreamOS treats it as untrusted text.
It is a LIST OF IDEAS: those projects use other frameworks (LangGraph, CrewAI, AutoGen, Agno), many need a paid OpenAI key,
and DreamOS never downloads or runs them by itself. DreamOS's own ready skills (`skills`) are the ones that work on free models."""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "data" / "agents-catalog.md"
_cache = {"items": None}
STOP = {"for", "the", "and", "free", "agent", "agents", "a", "to", "of", "with", "lagbe", "chai", "dao", "amar", "jonno", "ai", "khujo", "ki"}
SYN = {"support": "customer service chatbot", "sales": "lead sales", "ecommerce": "e-commerce retail shopping", "marketing": "marketing social content",
       "seo": "marketing content web research", "hr": "recruitment resume", "code": "software development code review", "email": "email communication"}


def load():
    if _cache["items"] is not None:
        return _cache["items"]
    items, runnable = [], False
    for line in SRC.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("## Runnable"):
            runnable = True
        elif line.startswith("## Projects"):
            runnable = False
        if not line.startswith("- "):
            continue
        p = [x.strip() for x in line[2:].split(" | ")]
        if len(p) < 4:
            continue
        d = {"name": p[0], "desc": p[1], "url": p[-1], "runnable": runnable, "framework": "", "industry": "", "tags": ""}
        for x in p[2:-1]:
            k, _, v = x.partition(": ")
            if k in d:
                d[k] = v
        items.append(d)
    _cache["items"] = items
    return items


def search(q, n=10):
    words = []
    for w in re.findall(r"[a-z0-9+#.\-]{2,}", q.lower()):
        if w not in STOP:
            words += [w] + SYN.get(w, "").split()
    if not words:
        return []
    out = []
    for it in load():
        name, desc = it["name"].lower().replace("-", " "), it["desc"].lower()
        meta = (it["industry"] + " " + it["tags"] + " " + it["framework"]).lower()
        s = sum(4 for w in words if w in name) + sum(3 for w in words if w in meta) + sum(2 for w in words if w in desc)
        if s:
            out.append((s + (1 if it["runnable"] else 0), it))
    out.sort(key=lambda x: -x[0])
    return [i for _, i in out[:n]]


def format_hits(hits):
    return "\n".join(f"• {h['name']}{' (runnable example)' if h['runnable'] else ''} — {h['desc'][:170]}"
                     f"{' · ' + h['framework'] if h['framework'] else ''}{' · ' + h['industry'] if h['industry'] else ''}\n  {h['url']}" for h in hits)


def count():
    its = load()
    return len(its), sum(1 for i in its if i["runnable"])
