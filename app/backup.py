"""One-command backup & restore of everything DreamOS knows.

  backup now            (also: full backup / backup zip)   one zip: database + your saved files (invoices, reports) + manifest with SHA-256 of every file
  backup list           the zips you have
  backup verify [name]  checks every checksum in a zip (latest if no name)
  restore backup <name|latest>   brings the database + files back (a safety zip of the CURRENT state is made first; asks permission)
  restore preview [name]         shows what a restore WOULD change (rows per table, files new/changed/missing) — changes nothing
  backup dir <path>|off|show     second copy of every zip: another disk, USB or a synced folder (Google Drive / OneDrive / Dropbox folder = cloud backup)
  (automatic)                    a full zip every night ~03:30 (setting backup_zip=off to stop), newest 10 kept; a failed copy to the second folder is reported

The zip never contains the access token or the vault key (data/.vault.key / OS keyring): API keys inside the database stay encrypted and
are only readable on this PC. Restoring on a NEW PC works for everything except those keys — you enter them again in Settings.
Zips live in data/backups (and in the setting backup_dir if set, e.g. a second disk or a synced folder). The newest 10 zips are kept.
"""
import datetime as dt
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

from . import db

BD = dt.timezone(dt.timedelta(hours=6))
KEEP = 10
SKIP_TOP = {"backups", "exports", "tmp", "cache", "models", "__pycache__"}
SKIP_NAMES = {".token", ".vault.key", "update_private.key", "dreamos.db", "dreamos.db-wal", "dreamos.db-shm", "dreamos.db-journal"}
MAX_FILE = 50_000_000
MAX_TOTAL = 600_000_000
NAME_RX = re.compile(r"^dreamos-backup-\d{8}-\d{6}(?:-[a-z\-]+)?\.zip$")


def _version():
    try:
        return (Path(__file__).resolve().parent.parent / "packaging" / "VERSION").read_text().strip()
    except Exception:
        return ""


def _sha(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def dirs():
    out = [db.DATA / "backups"]
    extra = db.get_setting("backup_dir")
    if extra:
        out.append(Path(extra))
    return out


def _data_files():
    """Files under data/ worth saving (skips secrets, caches, other backups)."""
    total = 0
    for f in sorted(db.DATA.rglob("*")):
        if not f.is_file() or f.name in SKIP_NAMES or f.name.endswith((".tmp", ".lock")):
            continue
        rel = f.relative_to(db.DATA)
        if rel.parts[0] in SKIP_TOP or set(rel.parts) & {"__pycache__", "node_modules", ".git"}:
            continue
        sz = f.stat().st_size
        if sz > MAX_FILE:
            continue
        total += sz
        if total > MAX_TOTAL:
            break
        yield f, rel


def make(label=""):
    """-> {"path": str, "files": n, "bytes": n, "sha": zip sha256, "copies": [paths]}"""
    name = f"dreamos-backup-{dt.datetime.now(BD):%Y%m%d-%H%M%S}" + (f"-{re.sub('[^a-z-]', '', label.lower())}" if label else "") + ".zip"
    main_dir = db.DATA / "backups"
    main_dir.mkdir(parents=True, exist_ok=True)
    out = main_dir / name
    tmp = Path(tempfile.mkdtemp(prefix="dreamos_bk_"))
    try:
        snap = tmp / "dreamos.db"
        src = sqlite3.connect(db.DB_PATH)
        dst = sqlite3.connect(snap)
        src.backup(dst)                                   # online-safe copy while DreamOS is running
        dst.close(); src.close()
        manifest = {"app": "DreamOS", "version": _version(), "ts": time.time(), "owner": "Noman (DreamLance IT)", "files": {}}
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            manifest["files"]["dreamos.db"] = {"sha256": _sha(snap), "size": snap.stat().st_size}
            z.write(snap, "dreamos.db")
            for f, rel in _data_files():
                arc = "data/" + str(rel).replace("\\", "/")
                try:
                    manifest["files"][arc] = {"sha256": _sha(f), "size": f.stat().st_size}
                    z.write(f, arc)
                except Exception:
                    manifest["files"].pop(arc, None)
            z.writestr("manifest.json", json.dumps(manifest, indent=1))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    copies = [str(out)]
    for d in dirs()[1:]:
        try:
            d.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out, d / name)
            copies.append(str(d / name))
        except Exception:
            pass
    for d in dirs():
        try:
            for old in sorted(d.glob("dreamos-backup-*.zip"))[:-KEEP]:
                old.unlink()
        except Exception:
            pass
    return {"path": str(out), "files": len(manifest["files"]), "bytes": out.stat().st_size, "sha": _sha(out), "copies": copies}


def listing():
    out = []
    for d in dirs():
        for f in sorted(d.glob("dreamos-backup-*.zip"), reverse=True):
            out.append(f)
    return out


def find(name):
    name = (name or "").strip().strip('"')
    zs = listing()
    if not name or name.lower() == "latest":
        return zs[0] if zs else None
    for z in zs:
        if z.name == name or z.name.startswith(name) or str(z) == name:
            return z
    p = Path(name).expanduser()
    return p if p.is_file() and p.suffix == ".zip" else None


def verify(path):
    """-> (ok, problems[], n_files, manifest). Checks every file against the SHA-256 recorded when the zip was made."""
    bad = []
    try:
        with zipfile.ZipFile(path) as z:
            if "manifest.json" not in z.namelist():
                return False, ["manifest.json nai (eta DreamOS backup zip na)"], 0, {}
            man = json.loads(z.read("manifest.json"))
            for arc, info in man.get("files", {}).items():
                try:
                    h = hashlib.sha256()
                    with z.open(arc) as fh:
                        for b in iter(lambda: fh.read(1 << 20), b""):
                            h.update(b)
                    if h.hexdigest() != info["sha256"]:
                        bad.append(f"{arc}: checksum mile ni")
                except KeyError:
                    bad.append(f"{arc}: zip-e nai")
            return not bad, bad, len(man.get("files", {})), man
    except zipfile.BadZipFile:
        return False, ["zip file ta noshto (corrupt)"], 0, {}
    except Exception as e:
        return False, [f"{type(e).__name__}: {e}"], 0, {}


def preview(name):
    """What `restore` would change, without touching anything. -> text"""
    z = find(name)
    if not z:
        return "Oi naame backup pai ni. `backup list` dekho."
    ok, bad, n, man = verify(z)
    if not ok:
        return "⛔ Backup ta bhalo na:\n- " + "\n- ".join(bad[:6])
    when = dt.datetime.fromtimestamp(man.get("ts", 0), BD).strftime("%d %b %Y %H:%M")
    lines = [f"🔍 Restore preview — {z.name} ({when}, {n} file). Kichu bodlayni, shudhu dekhacchi:"]
    tmp = Path(tempfile.mkdtemp(prefix="dreamos_pv_"))
    try:
        with zipfile.ZipFile(z) as zf:
            zf.extract("dreamos.db", tmp)
        old = sqlite3.connect(tmp / "dreamos.db")
        cur = sqlite3.connect(db.DB_PATH)
        tabs = [r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        diff = []
        for t in tabs:
            try:
                a = old.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            except Exception:
                continue
            try:
                b = cur.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            except Exception:
                b = None
            if a != b:
                diff.append((t, b, a))
        old.close(); cur.close()
        if diff:
            lines.append("\nDatabase (ekhon → restore-er por):")
            for t, b, a in diff[:25]:
                lines.append(f"• {t}: {'nai' if b is None else b} → {a}" + (f"  ({'−' if b is not None and a < b else '+'}{abs(a - (b or 0))})" if b is not None else ""))
            if len(diff) > 25:
                lines.append(f"… aro {len(diff) - 25} ta table")
        else:
            lines.append("\nDatabase: row-er shonkha ekhon-er moto-i.")
    except Exception as e:
        lines.append(f"Database tulona kora gelo na ({type(e).__name__}).")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    new_f, changed, same = [], [], 0
    for arc, info in man.get("files", {}).items():
        if not arc.startswith("data/"):
            continue
        p = db.DATA / arc[5:]
        if not p.is_file():
            new_f.append(arc[5:])
        elif p.stat().st_size != info["size"] or _sha(p) != info["sha256"]:
            changed.append(arc[5:])
        else:
            same += 1
    inzip = {a[5:] for a in man.get("files", {}) if a.startswith("data/")}
    extra = [str(r) for _f, r in _data_files() if str(r).replace("\\", "/") not in inzip]
    lines.append(f"\nFile: {len(new_f)} ta ferot ashbe (ekhon nai), {len(changed)} ta oi shomoyer version-e bodlabe, {same} ta same.")
    for lab, arr in (("ferot ashbe", new_f), ("bodlabe", changed)):
        for x in arr[:6]:
            lines.append(f"  · {lab}: {x}")
    if extra:
        lines.append(f"Ekhon ache kintu zip-e nai: {len(extra)} ta file — restore ei file gulo muchbe na (shudhu overwrite kore jei gulo zip-e ache).")
    lines.append("\nThik thakle: `restore backup " + z.name + "` (age automatic safety backup hoy).")
    return "\n".join(lines)


def second_dir(arg):
    """`backup dir <path>` / `off` / `show`"""
    a = (arg or "").strip().strip('"')
    if not a or a.lower() == "show":
        cur = db.get_setting("backup_dir")
        return f"📁 Second backup folder: {cur}" if cur else "Second backup folder set kora nai. `backup dir D:\\Backup` ba Google Drive/OneDrive folder dao."
    if a.lower() in ("off", "none", "bondho", "remove"):
        db.set_setting("backup_dir", "")
        return "Second backup folder bondho kora holo. (Agey jeta chilo oi folder-er zip gulo muchi ni.)"
    p = Path(a).expanduser()
    try:
        p.mkdir(parents=True, exist_ok=True)
        t = p / ".dreamos-write-test"
        t.write_text("ok")
        t.unlink()
    except Exception as e:
        return f"⛔ Oi folder-e lekha jay na ({type(e).__name__}: {e}). Boro hater path / drive thik ache?"
    db.set_setting("backup_dir", str(p))
    sync = any(k in str(p).lower() for k in ("google drive", "onedrive", "dropbox", "gdrive", "mega", "sync"))
    return (f"✅ Ekhon theke protita full backup zip ei folder-eo copy hobe: {p}\n"
            + ("☁️ Eta cloud-sync folder moto — tahole backup cloud-eo chole jabe (sync app ta chalu thakle).\n" if sync else "")
            + "Ekta test korte `backup now` bolo.")


def tick(notify):
    """Scheduler: one full zip per night after 03:30 (also keeps the second folder up to date). Never raises."""
    try:
        now = dt.datetime.now(BD)
        if db.get_setting("backup_zip", "on") == "off" or (now.hour, now.minute) < (3, 30) or now.hour >= 6:
            return
        day = f"{now:%Y%m%d}"
        if db.get_setting("last_backup_zip") == day:
            return
        db.set_setting("last_backup_zip", day)
        r = make("auto")
        want = len(dirs())
        if len(r["copies"]) < want:
            notify("DreamOS backup: second folder-e copy hoy ni", f"{db.get_setting('backup_dir')} — folder/drive ache to? Zip main folder-e ache.")
    except Exception as e:
        try:
            notify("DreamOS auto-backup FAIL", f"{type(e).__name__}: {e}")
        except Exception:
            pass


def _mb(n):
    return f"{n / 1_048_576:.1f} MB"


def restore(ctx, name):
    z = find(name)
    if not z:
        return "Oi naame backup pai ni. `backup list` dekho."
    ok, bad, n, man = verify(z)
    if not ok:
        return "⛔ Backup ta bhalo na, restore korlam na:\n- " + "\n- ".join(bad[:6])
    when = dt.datetime.fromtimestamp(man.get("ts", 0), BD).strftime("%d %b %Y %H:%M")
    if not ctx.need("files.write", str(db.DATA), f"DreamOS data restore: {z.name} ({when}, {n} file) — ekhon-kar data oi samoy-e fire jabe"):
        return "⛔ Restore permission pai nai — kichu bodlayni."
    safety = make("pre-restore")                         # you can always undo a restore
    tmp = Path(tempfile.mkdtemp(prefix="dreamos_rs_"))
    restored = 0
    try:
        with zipfile.ZipFile(z) as zf:
            zf.extract("dreamos.db", tmp)
            src = sqlite3.connect(tmp / "dreamos.db")
            dst = sqlite3.connect(db.DB_PATH)
            src.backup(dst)
            dst.close(); src.close()
            for arc in man["files"]:
                if not arc.startswith("data/"):
                    continue
                rel = Path(arc[5:])
                if rel.is_absolute() or ".." in rel.parts or rel.name in SKIP_NAMES:
                    continue
                target = db.DATA / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(arc) as fh, open(target, "wb") as out:
                    shutil.copyfileobj(fh, out)
                restored += 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        from . import threads
        threads._ready.clear()
    except Exception:
        pass
    return (f"✅ Restore hoye gese: {z.name} ({when}) — database + {restored} ta file.\n"
            f"Restore-er age-er obostha-r safety backup: {Path(safety['path']).name} (`restore backup {Path(safety['path']).name}` dile ferot jabe).\n"
            "DreamOS ekbar bondho kore abar chalu koro, tahole shob jinish notun data dekhabe.")


# ------------------------------------------------------------------ commands
RX_MAKE = re.compile(r"^\s*(?:(?:full|zip)\s+backup|backup\s+(?:now|zip|all|koro)|backup\s+nao|sob\s+backup|everything\s+backup)\s*[.!]*\s*$", re.I)
RX_LIST = re.compile(r"^\s*(?:backup\s+list|backups|backup\s+gulo|backup\s+dekhao)\s*[.!?]*\s*$", re.I)
RX_VERIFY = re.compile(r"^\s*backup\s+(?:verify|check)\s*[:\-]?\s*(.*?)\s*$", re.I)
RX_PREVIEW = re.compile(r"^\s*(?:restore\s+preview|preview\s+restore|backup\s+preview)\s*[:\-]?\s*(.*?)\s*$", re.I)
RX_DIR = re.compile(r"^\s*backup\s+(?:dir|folder|copy|cloud)\s*[:\-]?\s*(.*?)\s*$", re.I)
RX_RESTORE = re.compile(r"^\s*restore\s+(?:backup|from\s+backup)\s*[:\-]?\s*(.*?)\s*$", re.I)


def detect(text):
    t = (text or "").strip()
    if len(t) > 200:
        return None
    if RX_MAKE.match(t):
        return ("backup_make",)
    if RX_LIST.match(t):
        return ("backup_list",)
    m = RX_VERIFY.match(t)
    if m:
        return ("backup_verify", m.group(1))
    m = RX_PREVIEW.match(t)
    if m:
        return ("backup_preview", m.group(1) or "latest")
    m = RX_DIR.match(t)
    if m:
        return ("backup_dir", m.group(1))
    m = RX_RESTORE.match(t)
    if m:
        return ("backup_restore", m.group(1) or "latest")
    return None


def run(ctx, it):
    k = it[0]
    if k == "backup_make":
        r = make()
        ok, bad, n, _ = verify(r["path"])
        return (f"✅ Full backup toiri: {Path(r['path']).name} ({_mb(r['bytes'])}, {r['files']} file)\n"
                f"SHA-256: {r['sha'][:16]}… · verify: {'✔ shob checksum thik' if ok else '⚠ ' + '; '.join(bad[:3])}\n"
                f"Jayga: {', '.join(r['copies'])}\n"
                "Note: login token ar vault key ei zip-e nai (API key gulo database-e encrypted). Onno PC-te restore korle key gulo abar dite hobe.")
    if k == "backup_list":
        zs = listing()
        if not zs:
            return "Ekhono kono full backup nai. `backup now` bolo."
        return "💾 Backup gulo (notun age):\n" + "\n".join(f"• {z.name} — {_mb(z.stat().st_size)}" for z in zs[:15]) + "\n\n`backup verify` · `restore backup latest`"
    if k == "backup_verify":
        z = find(it[1])
        if not z:
            return "Backup pai ni. `backup list` dekho."
        ok, bad, n, man = verify(z)
        return (f"✔ {z.name}: {n} ta file-er checksum shob thik." if ok else f"⛔ {z.name} e shomossha:\n- " + "\n- ".join(bad[:8]))
    if k == "backup_preview":
        return preview(it[1])
    if k == "backup_dir":
        return second_dir(it[1])
    return restore(ctx, it[1])
