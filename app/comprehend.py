"""Understand anything — point DreamOS at a file, folder/codebase, data, image or URL and it explains it simply (Banglish).
Used by the `bujhao` / `explain` command, an attached-file "eta ki / eta bujhao", and the agents' `understand` tool so they grasp
a project before working on it. Read-only; it never changes anything."""
import json
import re
from pathlib import Path

TEXT_EXT = {".txt", ".md", ".py", ".js", ".ts", ".tsx", ".jsx", ".php", ".html", ".css", ".json", ".yml", ".yaml", ".toml",
            ".ini", ".cfg", ".sh", ".sql", ".java", ".go", ".rb", ".rs", ".c", ".cpp", ".h", ".vue", ".svelte", ".xml", ".env.example"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
SKIP_DIRS = {"node_modules", ".git", "vendor", "__pycache__", "dist", "build", ".next", ".venv", "venv", ".cache", "target"}
KEY_FILES = ("README.md", "readme.md", "package.json", "composer.json", "requirements.txt", "pyproject.toml", "go.mod",
             "Gemfile", "Dockerfile", "docker-compose.yml", "index.php", "index.html", "main.py", "app.py", "manage.py",
             "artisan", "wp-config.php", "style.css", "GUIDELINES.md", "CLAUDE.md")


def _read_text(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except Exception as ex:
        return f"(porte parlam na: {ex})"


def file_content(p):
    """Best-effort extract readable content + a type note from one file. -> (kind, text)."""
    ext = p.suffix.lower()
    if ext == ".docx":
        try:
            import docx
            return "Word document", "\n".join(par.text for par in docx.Document(str(p)).paragraphs)[:16000]
        except Exception as ex:
            return "Word document", f"(docx porte parlam na: {ex})"
    if ext in (".xlsx", ".xlsm"):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
            parts = []
            for ws in wb.worksheets[:5]:
                rows = []
                for i, row in enumerate(ws.iter_rows(values_only=True)):
                    if i > 12:
                        break
                    rows.append(" | ".join("" if c is None else str(c) for c in row[:12]))
                parts.append(f"Sheet '{ws.title}' ({ws.max_row}x{ws.max_column}):\n" + "\n".join(rows))
            return "Excel spreadsheet", "\n\n".join(parts)[:14000]
        except Exception as ex:
            return "Excel spreadsheet", f"(xlsx porte parlam na: {ex})"
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
            r = PdfReader(str(p))
            txt = "\n".join((pg.extract_text() or "") for pg in r.pages[:30])
            return f"PDF ({len(r.pages)} pages)", (txt[:16000] or "(text nei — scan kora PDF hote pare)")
        except Exception as ex:
            return "PDF", f"(pdf porte parlam na: {ex})"
    if ext == ".csv":
        txt = _read_text(p)
        lines = txt.splitlines()
        return f"CSV ({len(lines)} rows)", "\n".join(lines[:15])
    if ext in IMG_EXT:
        return "image", ""   # handled via vision by the caller
    if ext in TEXT_EXT or p.stat().st_size < 400_000:
        return f"{ext.lstrip('.') or 'text'} file", _read_text(p)[:16000]
    return "binary file", f"(ei type ({ext}) text hishebe pora jay na, size {p.stat().st_size} bytes)"


def repo_map(folder, max_files=4000):
    """A compact map of a project folder: counts by extension, key files, and a shallow tree. -> dict."""
    root = Path(folder)
    exts, key, tree, n = {}, [], [], 0
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        n += 1
        if n > max_files:
            break
        if p.is_file():
            exts[p.suffix.lower() or "(none)"] = exts.get(p.suffix.lower() or "(none)", 0) + 1
            if p.name in KEY_FILES:
                key.append(str(p.relative_to(root)))
        rel = p.relative_to(root)
        if len(rel.parts) <= 2:
            tree.append(("  " * (len(rel.parts) - 1)) + rel.parts[-1] + ("/" if p.is_dir() else ""))
    top_langs = sorted(exts.items(), key=lambda x: -x[1])[:10]
    return {"files": n, "langs": top_langs, "key_files": key[:20], "tree": tree[:120]}


def _snippets(folder, key_files):
    out = []
    root = Path(folder)
    for rel in key_files[:6]:
        f = root / rel
        if f.is_file():
            out.append(f"--- {rel} ---\n{_read_text(f)[:2500]}")
    return "\n\n".join(out)


def _llm(ctx, llm):
    if llm:
        return llm
    from . import agent
    return agent.llm


def _public(url):
    return bool(re.match(r"^https?://", url or "")) and "localhost" not in url and not re.search(r"127\.0\.0\.1|192\.168\.|10\.|::1", url)


def explain(ctx, target, llm=None, imgs=None):
    ws_id = getattr(ctx, "ws_id", 0)
    llm = _llm(ctx, llm)
    sys_ = ("You explain things clearly and simply for Noman (DreamLance IT). Be concrete and honest. Answer in Banglish. Structure: what it IS "
            "(1 line), what's inside / how it's organized, the key points or parts, and anything notable or wrong you notice. Short, scannable.")

    if imgs:
        try:
            return (llm(ws_id, sys_ + " You are shown an image; explain what it is and what it shows.", (target or "Ei image ta bujhiye dao — eta ki, ki ache."), "vision", images=imgs) or "").strip() or "Image ta bujhte parlam na."
        except Exception as ex:
            return f"Image bujhte parlam na: {str(ex)[:120]}"

    t = (target or "").strip().strip('"')
    if _public(t):
        try:
            import httpx
            r = httpx.get(t, timeout=25, follow_redirects=True, headers={"User-Agent": "DreamOS/1.0"})
            body = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", r.text)
            body = re.sub(r"<[^>]+>", " ", body)
            body = re.sub(r"\s+", " ", body)[:14000]
        except Exception as ex:
            return f"'{t}' kholte parlam na: {str(ex)[:120]}"
        return (llm(ws_id, sys_, f"Ei webpage ta bujhiye dao ({t}):\n\n{body}", "research") or "").strip() or "Page ta bujhte parlam na."

    p = Path(t).expanduser()
    if not p.exists():
        return f"'{t}' naame kono file / folder / URL pelam na. Path thik kore dao, ba file-ta attach koro."

    if p.is_dir():
        m = repo_map(str(p))
        langs = ", ".join(f"{e} ({c})" for e, c in m["langs"])
        info = (f"PROJECT FOLDER: {p.name}\nTotal files: {m['files']}\nLanguages/types: {langs}\nKey files: {', '.join(m['key_files']) or 'none'}\n\n"
                f"Structure:\n" + "\n".join(m["tree"]) + "\n\nKey file contents:\n" + _snippets(str(p), m["key_files"]))
        usr = ("Ei project / codebase ta bujhiye dao: eta ki rokom project, kon stack/framework, kivabe organized, mul part gula ki ki kaj kore, "
               "kivabe chalay (run/build), ar kichu problem ba odd jinish chokhe porle bolo.\n\n" + info)
        return (llm(ws_id, sys_, usr[:16000], "code") or "").strip() or "Project ta bujhte parlam na."

    if p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}:
        from . import videounderstand
        return videounderstand.explain(ctx, str(p), "", llm)
    kind, content = file_content(p)
    if kind == "image":
        return "Image file — attach kore dao (ba path-er bodole chat-e chobi ta dao), ami dekhe bujhiye debo."
    usr = f"Ei {kind} ta bujhiye dao ({p.name}):\n\n{content}"
    return (llm(ws_id, sys_, usr[:16000], "code" if p.suffix.lower() in TEXT_EXT else "research") or "").strip() or "File ta bujhte parlam na."


def detect(text):
    m = re.match(r"^\s*(?:bujhao|bujhiye dao|explain|understand|eta ki|eita ki|ki ache)\s*[:\-]?\s*(.+)$", text, re.I | re.S)
    if m and m.group(1).strip():
        return ("explain", m.group(1).strip())
    if re.match(r"^\s*(bujhao|eta bujhao|eita bujhao|ki ache eti?te|eta ki|explain this|understand this)\s*$", text, re.I):
        return ("explain", "")
    return None
