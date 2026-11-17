"""Changelog from git — turn commit messages into a clean, grouped changelog (and the release note for `release <plugin>`).

  changelog <repo-folder> [since <tag|date|N>]    grouped list: ✨ New · 🐛 Fixes · ⚡ Improvements · 🧹 Other
Reads `git log` only (read-only). Works with conventional prefixes (feat:, fix:, perf:, chore:, docs:) and with plain English/Banglish
messages (add/new → New, fix/bug/error → Fixes, improve/speed/faster/update → Improvements). Merge commits and version-bump noise are dropped."""
import re
import subprocess
from pathlib import Path

GROUPS = [("new", "✨ New"), ("fix", "🐛 Fixes"), ("improve", "⚡ Improvements"), ("other", "🧹 Other")]
_PREFIX = {"feat": "new", "feature": "new", "add": "new", "fix": "fix", "bugfix": "fix", "hotfix": "fix", "perf": "improve",
           "refactor": "improve", "improve": "improve", "chore": "other", "docs": "other", "test": "other", "style": "other", "build": "other", "ci": "other"}
NOISE = re.compile(r"^(merge |wip\b|bump version|version bump|update readme|release v?\d|v?\d+\.\d+\.\d+$|initial commit)", re.I)


def _git(folder, *args, timeout=30):
    r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=timeout, errors="replace")
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "git error").strip()[:200])
    return r.stdout


def classify(msg):
    """-> (group, cleaned message)"""
    m = re.match(r"^\s*(\w+)(?:\([^)]*\))?!?:\s*(.+)$", msg)
    if m and m.group(1).lower() in _PREFIX:
        return _PREFIX[m.group(1).lower()], m.group(2).strip()
    low = msg.lower()
    if re.match(r"^(add|added|new|create|created|introduce|support)\b", low):
        return "new", msg.strip()
    if re.search(r"\b(fix|fixed|fixes|bug|error|crash|broken|resolve[ds]?)\b", low):
        return "fix", msg.strip()
    if re.match(r"^(improve|improved|faster|speed|optimi[sz]e|update|updated|better|polish|refactor)", low):
        return "improve", msg.strip()
    return "other", msg.strip()


def _cap(s):
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    return s[:1].upper() + s[1:] if s else s


def commits(folder, since=""):
    """-> list of subject lines (newest first). since: tag / date (YYYY-MM-DD) / N commits; empty = since the last tag, else last 30."""
    folder = Path(folder).expanduser()
    if not (folder / ".git").exists():
        raise RuntimeError(f"'{folder}' git repo na (.git nei).")
    args = ["log", "--no-merges", "--pretty=format:%s"]
    since = (since or "").strip()
    if re.fullmatch(r"\d{1,3}", since):
        args += ["-n", since]
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", since):
        args += [f"--since={since}"]
    elif since:
        args += [f"{since}..HEAD"]
    else:
        try:
            tag = _git(folder, "describe", "--tags", "--abbrev=0").strip()
            args += [f"{tag}..HEAD"]
        except RuntimeError:
            args += ["-n", "30"]
    return [x for x in _git(folder, *args).splitlines() if x.strip()]


def group(subjects):
    out = {k: [] for k, _ in GROUPS}
    seen = set()
    for s in subjects:
        if NOISE.search(s.strip()):
            continue
        g, text = classify(s)
        text = _cap(text)
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        out[g].append(text)
    return out


def render(grouped, title="Changelog"):
    n = sum(len(v) for v in grouped.values())
    if not n:
        return f"{title}: kono notun commit nei (ba shob merge/version-bump)."
    lines = [f"## {title} ({n} ta poriborton)"]
    for k, label in GROUPS:
        if grouped[k]:
            lines.append(f"\n**{label}**")
            lines += [f"- {x}" for x in grouped[k]]
    return "\n".join(lines)


def notes(folder, since=""):
    """One-line release note for pluginrelease (top items, '; ' separated). '' when git unavailable / nothing."""
    try:
        g = group(commits(folder, since))
    except Exception:
        return ""
    items = g["new"][:3] + g["fix"][:3] + g["improve"][:2]
    return "; ".join(items)[:400]


def run(folder, since=""):
    try:
        subj = commits(folder, since)
    except RuntimeError as ex:
        return f"❌ {ex}"
    except Exception as ex:
        return f"❌ git chalano gelo na: {str(ex)[:150]}"
    return render(group(subj), f"{Path(folder).expanduser().name} changelog" + (f" (since {since})" if since else ""))


def detect(text):
    m = re.match(r"^\s*changelog\s+(\S+)(?:\s+since\s+(\S+))?\s*$", text, re.I)
    if m:
        return ("changelog", m.group(1).strip('"'), m.group(2) or "")
    return None
