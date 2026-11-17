"""Ask-my-codebase — search a project folder for where something is defined or used, and (with an AI) answer questions about it.
A fast keyword/symbol search over code files (ripgrep if present, else Python), ranked: definitions first, then usages. Read-only."""
import re
import shutil
import subprocess
from pathlib import Path

CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".php", ".vue", ".go", ".rb", ".java", ".c", ".cpp", ".h", ".cs", ".rs", ".css", ".scss", ".html", ".sql"}
SKIP = {"node_modules", ".git", "vendor", "__pycache__", "dist", "build", ".next", ".venv", "venv", ".cache", "target"}
DEF_RE = r"(def|function|class|func|const|let|var|public|private|protected|interface|type|trait)\b"


def _variants(q):
    q = q.strip()
    out = {q}
    out.add(re.sub(r"[\s_-]+", "", q))                       # camel-ish
    out.add(re.sub(r"([a-z])([A-Z])", r"\1_\2", q).lower())  # snake
    out.add(q.replace(" ", "_"))
    return [w for w in out if len(w) >= 2][:5]


def search(folder, query, limit=40):
    root = Path(folder).expanduser()
    if not root.is_dir():
        return None, f"'{folder}' folder nei."
    terms = _variants(query)
    hits = []
    if shutil.which("rg"):
        for t in terms:
            try:
                x = subprocess.run(["rg", "-n", "-i", "--max-count", "6", "-g", "!{" + ",".join(SKIP) + "}", t, str(root)],
                                   capture_output=True, text=True, timeout=30, errors="replace")
                for ln in x.stdout.splitlines()[:60]:
                    m = re.match(r"^(.*?):(\d+):(.*)$", ln)
                    if m:
                        hits.append((m.group(1), int(m.group(2)), m.group(3).strip()))
            except Exception:
                pass
    else:
        rx = re.compile("|".join(re.escape(t) for t in terms), re.I)
        n = 0
        for p in root.rglob("*"):
            if n > 4000:
                break
            if not p.is_file() or p.suffix.lower() not in CODE_EXT or any(part in SKIP for part in p.parts):
                continue
            n += 1
            try:
                for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if rx.search(line):
                        hits.append((str(p), i, line.strip()))
                        if len(hits) > 300:
                            break
            except Exception:
                pass
    # rank: definitions first, dedupe
    seen, ranked = set(), []
    defrx = re.compile(DEF_RE)
    for f, ln, txt in sorted(hits, key=lambda h: (0 if defrx.search(h[2]) else 1, h[0], h[1])):
        key = (f, ln)
        if key in seen:
            continue
        seen.add(key)
        ranked.append((f, ln, txt))
        if len(ranked) >= limit:
            break
    return ranked, None


def render(folder, query):
    hits, err = search(folder, query)
    if err:
        return err
    if not hits:
        return f"'{query}' ei codebase-e pelam na."
    root = Path(folder).expanduser()
    lines = [f"🔎 '{query}' — {len(hits)} jaygay:"]
    for f, ln, txt in hits[:30]:
        try:
            rel = str(Path(f).relative_to(root))
        except Exception:
            rel = Path(f).name
        lines.append(f"  {rel}:{ln}  {txt[:110]}")
    return "\n".join(lines)


def ask(ctx, folder, question, llm):
    """Search + let the AI answer the question using the matches."""
    hits, err = search(folder, question)
    if err:
        return err
    root = Path(folder).expanduser()
    ctxtxt = ""
    for f, ln, txt in hits[:25]:
        try:
            rel = str(Path(f).relative_to(root))
        except Exception:
            rel = Path(f).name
        ctxtxt += f"{rel}:{ln}: {txt}\n"
    if not ctxtxt:
        return f"'{question}' niye codebase-e kichu pelam na."
    sys_ = "You answer questions about a codebase using the search matches given. Be concrete: name files, functions, lines. Banglish. If the matches are not enough, say what else to look at."
    try:
        return (llm(getattr(ctx, "ws_id", 0), sys_, f"PROJECT: {root.name}\nQUESTION: {question}\n\nSEARCH MATCHES:\n{ctxtxt[:8000]}", "code") or render(folder, question)).strip()
    except Exception:
        return render(folder, question)


def detect(text):
    m = re.match(r"^\s*(?:codebase|code search|khoj|codebase search)\s+(\S+)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("code_search", m.group(1).strip(), m.group(2).strip())
    m = re.match(r"^\s*(?:codebase|code search|khoj)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("code_search", "", m.group(1).strip())
    return None
