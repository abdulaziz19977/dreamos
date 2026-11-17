"""Auto-rollback — before the agent changes a project, DreamOS quietly snapshots it; if a change goes wrong, one command restores it.
Snapshots are zip files in data/snapshots/, skipping heavy folders (node_modules/.git/vendor). Read + restore only; never deletes the
project, it replaces changed files from the snapshot."""
import time
import zipfile
from pathlib import Path

SKIP = {"node_modules", ".git", "vendor", "__pycache__", "dist", "build", ".next", ".venv", "venv", ".cache", "target"}
MAX_BYTES = 80 * 1024 * 1024
KEEP = 5


def _dir():
    from . import db
    d = db.DATA / "snapshots"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _slug(folder):
    import re
    return re.sub(r"[^a-z0-9]+", "-", str(Path(folder).name).lower()).strip("-")[:40] or "proj"


def snapshot(folder, reason=""):
    """Zip a project folder. -> (path, note) or (None, why)."""
    root = Path(folder).expanduser()
    if not root.is_dir():
        return None, f"'{folder}' folder nei"
    slug = _slug(root)
    out = _dir() / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    total, n = 0, 0
    try:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for p in root.rglob("*"):
                if any(part in SKIP for part in p.parts) or not p.is_file():
                    continue
                try:
                    sz = p.stat().st_size
                except OSError:
                    continue
                if sz > 15 * 1024 * 1024:
                    continue
                total += sz
                if total > MAX_BYTES:
                    out.unlink(missing_ok=True)
                    return None, "project boro (80MB+) — snapshot nilam na"
                z.write(p, p.relative_to(root))
                n += 1
    except Exception as ex:
        return None, f"snapshot nite parlam na: {str(ex)[:120]}"
    # keep only the last KEEP per project
    snaps = sorted(_dir().glob(f"{slug}-*.zip"))
    for old in snaps[:-KEEP]:
        old.unlink(missing_ok=True)
    return out, f"{n} file snapshot nilam"


def list_snaps(folder=None):
    d = _dir()
    pat = f"{_slug(folder)}-*.zip" if folder else "*.zip"
    return sorted(d.glob(pat), key=lambda p: p.stat().st_mtime, reverse=True)


def restore(ctx, folder, which=None):
    """Restore the latest (or a named) snapshot into the folder. Overwrites changed files; does not delete files added since."""
    root = Path(folder).expanduser()
    if not root.is_dir():
        return f"'{folder}' folder nei."
    snaps = list_snaps(folder)
    if not snaps:
        return f"'{root.name}'-er kono snapshot nei (ei folder-e agent ekhono kaj kore ni, ba snapshot off)."
    snap = next((s for s in snaps if which and which in s.name), snaps[0])
    if not ctx.need("files.write", str(root), f"'{root.name}' folder-ke snapshot ({snap.name}) theke ferot dibe (ja bodleche ta aager obosthay)"):
        return "DENIED"
    try:
        with zipfile.ZipFile(snap) as z:
            z.extractall(root)
    except Exception as ex:
        return f"restore korte parlam na: {str(ex)[:120]}"
    return f"↩️ '{root.name}' snapshot theke ferot dilam ({snap.name.rsplit('-', 2)[-2]}). Snapshot-er por joga notun file muche ni, shudhu bodlano gula ferot."


def snapshot_before(job):
    """Called by agentcore at the start of a code/fix run on a project — one quiet snapshot so changes are undoable."""
    try:
        from . import db
        if (db.get_setting("auto_snapshot") or "on") != "on" or not getattr(job, "project", None):
            return
        snapshot(str(job.project), "before agent run")
    except Exception:
        pass


def detect(text):
    import re
    m = re.match(r"^\s*(?:rollback|undo code|code undo|ferot dao|snapshot restore)\s*(\S+)?\s*$", text, re.I)
    if m:
        return ("rollback", (m.group(1) or "").strip())
    if re.match(r"^\s*snapshots?\s*$", text, re.I):
        return ("snapshots",)
    return None
