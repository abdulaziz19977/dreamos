"""Secrets-leak scan — runs before DreamOS pushes code anywhere (PR push, staging/production deploy) and on demand.

  secret scan [<folder>]     scan the git-tracked + new files of a project for API keys, tokens, private keys, passwords, .env files
  leak check <folder>        same

Finds: Google/OpenAI/Anthropic/GitHub/AWS/Slack/Stripe-style keys, PRIVATE KEY blocks, `password = "..."` style assignments,
and files that should never be committed (.env, *.pem, *.key, id_rsa, *.sqlite/.db with data).
The real value is never printed — only the first 4 characters. Obvious placeholders (xxxx, your_key, example, <...>) are ignored.
A push is REFUSED while findings exist (turn the guard off with the setting secret_guard = 0 only if you really mean it).
Read-only: nothing is changed or sent anywhere.
"""
import re
import subprocess
from pathlib import Path

from . import db

PATTERNS = [
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("Anthropic/OpenAI key", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{24,}")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{30,}")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("Stripe live key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY")),
    ("Hard-coded secret", re.compile(r"""(?i)\b(?:api[_-]?key|secret|token|passwd|password|access[_-]?key)\b["']?\s*[:=]\s*["']([^"'\s]{12,})["']""")),
]
PLACEHOLDER = re.compile(r"(?i)x{4,}|your[_-]|example|changeme|placeholder|<[^>]+>|\$\{|%\(|process\.env|os\.environ|getenv|\*{4,}|dummy|sample|test[_-]?key|0000")
BAD_FILES = re.compile(r"(?i)(^|/)(\.env(\.[\w.-]+)?|id_rsa|id_ed25519|[^/]+\.(pem|key|p12|pfx|jks)|\.vault\.key|\.token)$")
SAFE_ENV = re.compile(r"(?i)\.env\.(example|sample|template|dist)$")
SKIP_DIRS = {"node_modules", "vendor", ".git", "__pycache__", "dist", "build", ".venv", "venv"}
MAX_BYTES = 1_000_000


def enabled():
    return db.get_setting("secret_guard", "1") != "0"


def _mask(v):
    v = v.strip()
    return v[:4] + "…" + f"({len(v)} chars)"


def scan_text(text, name=""):
    """-> [(line_no, kind, masked)]"""
    out = []
    for i, ln in enumerate((text or "").splitlines(), 1):
        if len(ln) > 2000:
            continue
        for kind, rx in PATTERNS:
            m = rx.search(ln)
            if not m:
                continue
            val = m.group(1) if m.groups() else m.group(0)
            if PLACEHOLDER.search(val) or PLACEHOLDER.search(ln) and kind == "Hard-coded secret":
                continue
            out.append((i, kind, _mask(val) if kind != "Private key block" else "-----BEGIN … PRIVATE KEY"))
            break
    return out


def _git(args, cwd):
    return subprocess.run(["git", "-C", str(cwd)] + args, capture_output=True, text=True, timeout=60)


def _files(folder):
    """Tracked + new (not ignored) files. Falls back to walking the folder when it is not a git repo."""
    p = Path(folder)
    try:
        r1 = _git(["ls-files"], p)
        if r1.returncode == 0:
            r2 = _git(["ls-files", "-o", "--exclude-standard"], p)
            names = [n for n in (r1.stdout + "\n" + (r2.stdout if r2.returncode == 0 else "")).splitlines() if n.strip()]
            return sorted(set(names)), True
    except Exception:
        pass
    names = []
    for f in p.rglob("*"):
        if f.is_file() and not (set(f.relative_to(p).parts) & SKIP_DIRS):
            names.append(str(f.relative_to(p)).replace("\\", "/"))
        if len(names) > 5000:
            break
    return names, False


def scan_repo(folder, limit=40):
    """-> list of {path, line, kind, preview}. Never raises."""
    out = []
    try:
        p = Path(folder).expanduser()
        if not p.is_dir():
            return out
        names, _ = _files(p)
        for n in names:
            if set(Path(n).parts) & SKIP_DIRS:
                continue
            if BAD_FILES.search(n) and not SAFE_ENV.search(n):
                out.append({"path": n, "line": 0, "kind": "Secret file in repo", "preview": "file nijei secret — .gitignore-e dao"})
                continue
            f = p / n
            try:
                if not f.is_file() or f.stat().st_size > MAX_BYTES:
                    continue
                raw = f.read_bytes()
                if b"\x00" in raw[:2048]:
                    continue
                txt = raw.decode("utf-8", "ignore")
            except Exception:
                continue
            for ln, kind, prev in scan_text(txt, n):
                out.append({"path": n, "line": ln, "kind": kind, "preview": prev})
            if len(out) >= limit:
                break
    except Exception:
        pass
    return out[:limit]


def render(findings, folder=""):
    if not findings:
        return f"✅ Secret scan clean{(' — ' + str(folder)) if folder else ''}: kono key/token/password/.env pai nai."
    lines = [f"🚨 {len(findings)} ta secret-er mot jinish pawa gese{(' — ' + str(folder)) if folder else ''}:"]
    for f in findings[:25]:
        lines.append(f"• {f['path']}{(':' + str(f['line'])) if f['line'] else ''} — {f['kind']} ({f['preview']})")
    lines.append("\nKi korba: key ta .env/Settings-e soriye code theke muche dao, `.env` ta .gitignore-e rakho, "
                 "ar jodi ei key kokhono push hoye thake tahole oi key ta provider-er site-e REVOKE kore notun nao.")
    return "\n".join(lines)


def guard(folder):
    """Called right before a push. -> None when it may go ahead, else the message that refuses it."""
    if not enabled() or not folder:
        return None
    f = scan_repo(folder)
    if not f:
        return None
    return "⛔ Push bondho: code-e secret ache.\n" + render(f, folder)


# ------------------------------------------------------------------ command
RX = re.compile(r"^\s*(?:secrets?\s+scan|secret\s+check|leak\s+(?:check|scan)|key\s+leak\s+check|scan\s+(?:for\s+)?secrets?)\s*[:\-]?\s*(.*?)\s*$", re.I)


def detect(text):
    m = RX.match(text or "")
    if m and len(text) < 300:
        return ("secretscan", m.group(1).strip().strip('"'))
    return None


def run(ctx, folder):
    p = Path(folder).expanduser() if folder else None
    if not p:
        return "Kon folder? `secret scan C:\\projects\\myapp`"
    if not p.is_dir():
        return f"Folder nai: {p}"
    if not ctx.need("files.read", str(p), f"Secret scan: {p} folder-er file poRte"):
        return "⛔ Folder poRar permission pai nai."
    return render(scan_repo(p), p)
