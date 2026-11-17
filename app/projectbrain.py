"""Project brain — each project keeps a living note of its plan, decisions, progress and open items, across sessions. The agent
reads it before working on that project and appends what it did after, so a big SaaS keeps its thread instead of starting cold."""
import re
import time
from pathlib import Path


def _dir():
    from . import db
    d = db.DATA / "brain"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _slug(folder):
    return re.sub(r"[^a-z0-9]+", "-", str(Path(folder).name).lower()).strip("-")[:50] or "proj"


def _file(folder):
    return _dir() / f"{_slug(folder)}.md"


def text(folder):
    f = _file(folder)
    return f.read_text(encoding="utf-8") if f.is_file() else ""


def add(folder, note, kind="note"):
    note = (note or "").strip()
    if not note:
        return text(folder)
    f = _file(folder)
    head = f"# Project brain: {Path(folder).name}\n" if not f.is_file() else ""
    with f.open("a", encoding="utf-8") as fh:
        fh.write(head + f"- {time.strftime('%Y-%m-%d %H:%M')} [{kind}] {note[:300]}\n")
    # keep it from growing unbounded: last 120 lines
    lines = f.read_text(encoding="utf-8").splitlines()
    if len(lines) > 130:
        keep = [lines[0]] + lines[-120:]
        f.write_text("\n".join(keep) + "\n", encoding="utf-8")
    return text(folder)


def block(folder, limit=1800):
    """Short context injected into an agent run on this project."""
    t = text(folder)
    if not t:
        return ""
    lines = t.splitlines()
    tail = "\n".join(lines[-25:])
    return f"\n=== PROJECT BRAIN (what's been decided / done before — continue, don't redo) ===\n{tail[:limit]}\n"


def remember_outcome(folder, goal, outcome_line):
    """Called after an agent run on a project — append a one-line progress note."""
    try:
        if folder and outcome_line:
            add(folder, f"{goal[:80]} → {outcome_line[:160]}", "did")
    except Exception:
        pass


def show(folder):
    t = text(folder)
    if not t:
        return f"'{Path(folder).name}'-er project brain khali. Agent ei project-e kaj korle nijei notun likhbe, ba `brain {Path(folder).name}: <note>` diye tumi jog korte paro."
    return "🧠 " + t[:3500] + ("\n…(aro ache)" if len(t) > 3500 else "")


def detect(text_):
    m = re.match(r"^\s*(?:brain|project brain)\s+(\S+)\s*[:\-]\s*(.+)$", text_, re.I | re.S)
    if m:
        return ("brain_add", m.group(1).strip(), m.group(2).strip())
    m = re.match(r"^\s*(?:brain|project brain)\s+(\S+)\s*$", text_, re.I)
    if m:
        return ("brain_show", m.group(1).strip())
    return None
