"""Files + shell tools. Every call asks permission through ctx.need()."""
import subprocess, shutil
from pathlib import Path


def files_list(ctx, path):
    p = Path(path).expanduser()
    if not p.exists():  # check first: never ask for (or grant) a wider parent folder because a path is missing
        return f"Not found: {p}"
    if not ctx.need("files.read", str(p), f"Folder dekhte: {p}"):
        return "DENIED"
    items = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:200]
    return "\n".join(("[DIR] " if i.is_dir() else "      ") + i.name for i in items)


def files_read(ctx, path, max_chars=20000):
    p = Path(path).expanduser()
    if not p.is_file():
        return f"Not a file: {p}"
    if not ctx.need("files.read", str(p), f"File poRte: {p} (ei folder er shob file er jonno permission hobe)"):
        return "DENIED"
    return p.read_text(errors="replace")[:max_chars]


def files_write(ctx, path, content):
    p = Path(path).expanduser()
    if not ctx.need("files.write", str(p), f"File lekhte: {p}"):
        return "DENIED"
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        shutil.copy2(p, str(p) + ".dreamos.bak")  # never overwrite without a backup
    p.write_text(content)
    return f"Written {len(content)} chars to {p} (backup: .dreamos.bak if it existed)"


def shell_run(ctx, command, cwd=None):
    if not ctx.need("shell.run", command, f"Command chalate: {command}"):
        return "DENIED"
    try:
        r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=60, cwd=cwd)
        return (r.stdout + ("\n[stderr]\n" + r.stderr if r.stderr else ""))[-6000:] or f"(exit {r.returncode})"
    except subprocess.TimeoutExpired:
        return "Timeout (60s)"
