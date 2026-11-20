"""System import — bring a system from somewhere else (GitHub / GitLab URL, a zip, or a folder) so DreamOS can study, audit and develop it.

  import system <git-url | owner/repo | C:\\path\\app.zip | C:\\path\\folder> [as <name>]
  systems                       the systems DreamOS has brought in / knows (alias of `atlas`)

What happens: it is copied (git clone --depth 1 / unzip) into DreamOS's own `systems` folder (setting `systems_dir` changes it) — your original is never touched.
Then it builds a card for it (stack, size, how to run/test), and offers `bughunt <name>` and `atlas learn <name>`.
Safety: permission `system.import` first (shows the exact source). git only over https from github.com / gitlab.com / bitbucket.org / codeberg.org;
git hooks are disabled, no submodules, no LFS smudge, no credential prompt; a private GitHub repo uses your `github` connector token via an env header
(never on the command line, never saved in the clone's config, never printed). Zip: no path escape (zip-slip), no symlinks, size/file-count caps.
Nothing from the imported system is ever executed by import. Honest limits: it does not install dependencies or run it (do that with `dev <folder>: ...`), and a
git host not in the list needs you to clone it yourself and pass the folder."""
import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

from . import db

HOSTS = ("github.com", "gitlab.com", "bitbucket.org", "codeberg.org")
MAX_ZIP_BYTES, MAX_UNZIPPED, MAX_FILES = 300 * 1024 * 1024, 1024 * 1024 * 1024, 60_000
CLONE_TIMEOUT = 600


def root_dir():
    d = Path(db.get_setting("systems_dir", "") or (db.DATA / "systems")).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe_name(s):
    n = re.sub(r"[^A-Za-z0-9._-]+", "-", str(s or "")).strip("-.")[:60]
    return n or "system"


def parse_source(src):
    """-> (kind, value, default_name) or (None, error, '')."""
    s = (src or "").strip().strip("\"'")
    if not s:
        return None, "Source dao", ""
    m = re.match(r"^(?:git@([\w.-]+):|ssh://git@([\w.-]+)/)", s)
    if m:
        return None, "SSH git URL support kori na — https URL dao (private hole `github` connector token lage).", ""
    if re.match(r"^https?://", s):
        u = re.match(r"^https://([\w.-]+)(?::\d+)?/(.+?)(?:\.git)?/?$", s)
        if not u:
            return None, "Shudhu https:// git URL (http na, bhul format)", ""
        host, path = u.group(1).lower(), u.group(2)
        if "@" in host or host not in HOSTS:
            return None, f"Host `{host}` allowed na ({', '.join(HOSTS)}). Nijei clone kore folder dao.", ""
        if not re.match(r"^[\w.-]+(/[\w.-]+){1,3}$", path):
            return None, "Repo path thik na", ""
        return "git", f"https://{host}/{path}.git", safe_name(path.split("/")[-1])
    if re.match(r"^[\w.-]+/[\w.-]+$", s) and not os.path.exists(s) and not s.lower().endswith(".zip"):
        return "git", f"https://github.com/{s}.git", safe_name(s.split("/")[1])
    p = Path(s).expanduser()
    if p.is_file() and p.suffix.lower() == ".zip":
        return "zip", str(p), safe_name(p.stem)
    if p.is_dir():
        return "folder", str(p), safe_name(p.name)
    return None, f"`{s}` — na URL, na zip, na folder (khuje pai ni).", ""


def _git_env(token):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1", "GIT_ASKPASS": "echo", "GCM_INTERACTIVE": "never"}
    if token:
        import base64
        b = base64.b64encode(("x-access-token:" + token).encode()).decode()
        env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader", "GIT_CONFIG_VALUE_0": "AUTHORIZATION: basic " + b})
    return env


def clone(url, dest, token=None):
    """-> (ok, message). Separate function so tests replace it; never raises."""
    if not shutil.which("git"):
        return False, "git install kora nai."
    null = "NUL" if os.name == "nt" else "/dev/null"
    cmd = ["git", "-c", f"core.hooksPath={null}", "-c", "protocol.file.allow=never", "-c", "core.symlinks=false", "clone", "--depth", "1", "--no-tags", "--single-branch", "--", url, str(dest)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=CLONE_TIMEOUT, env=_git_env(token))
    except subprocess.TimeoutExpired:
        shutil.rmtree(dest, ignore_errors=True)
        return False, f"Clone {CLONE_TIMEOUT}s-e shesh hoy ni."
    if r.returncode:
        shutil.rmtree(dest, ignore_errors=True)
        err = (r.stderr or "")[-300:]
        if token:
            err = err.replace(token, "***")
        hint = " (private repo? `github` connector-e token dao)" if re.search(r"(?i)not found|authentication|denied|403|404", err) else ""
        return False, "Clone hoy ni: " + re.sub(r"\s+", " ", err).strip()[:200] + hint
    return True, ""


def _size(p):
    n = 0
    for dp, _d, fn in os.walk(p):
        for f in fn:
            try:
                n += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return n


def extract_zip(zpath, dest):
    """-> (ok, message). zip-slip, symlink, size and count protected."""
    try:
        if os.path.getsize(zpath) > MAX_ZIP_BYTES:
            return False, "Zip onek boRo (>300 MB)."
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        base = dest.resolve()
        total = 0
        with zipfile.ZipFile(zpath) as z:
            infos = z.infolist()
            if len(infos) > MAX_FILES:
                return False, f"Zip-e {len(infos)} file — onek beshi."
            for i in infos:
                name = i.filename.replace("\\", "/")
                if (i.external_attr >> 16) & 0o170000 == 0o120000:
                    return False, f"Zip-e symlink ({name}) — nirapod na, bondho."
                tgt = (base / name).resolve()
                if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in name.split("/") or not str(tgt).startswith(str(base)):
                    return False, f"Zip-e bipodjonok path ({name}) — import bondho."
                total += i.file_size
                if total > MAX_UNZIPPED:
                    return False, "Unzip korle 1 GB-r beshi — bondho."
            for i in infos:
                name = i.filename.replace("\\", "/")
                tgt = base / name
                if i.is_dir() or name.endswith("/"):
                    tgt.mkdir(parents=True, exist_ok=True)
                    continue
                tgt.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as src, open(tgt, "wb") as out:
                    shutil.copyfileobj(src, out)
        kids = [k for k in dest.iterdir()]
        if len(kids) == 1 and kids[0].is_dir():  # zip wraps everything in one folder
            inner = kids[0]
            for k in inner.iterdir():
                shutil.move(str(k), str(dest / k.name))
            inner.rmdir()
        return True, ""
    except zipfile.BadZipFile:
        shutil.rmtree(dest, ignore_errors=True)
        return False, "Eta valid zip na."
    except Exception as e:
        shutil.rmtree(dest, ignore_errors=True)
        return False, f"Unzip hoy ni: {str(e)[:120]}"


def _unique(base, name):
    d = base / name
    i = 2
    while d.exists():
        d = base / f"{name}-{i}"
        i += 1
    return d


def _token(ctx):
    try:
        from . import connect, vault
        row = connect.find(ctx.ws_id, "github")
        if row:
            return json.loads(vault.dec(row["secret_json"]) or "{}").get("token")
    except Exception:
        pass
    return None


RX_AS = re.compile(r"^(.*?)\s+as\s+([\w.-]+)\s*$", re.I | re.S)


def detect(text):
    t = (text or "").strip()
    if len(t) > 600:
        return None
    m = re.match(r"^\s*(?:import|bring|clone)\s+(?:system|project|repo|software)\s+(.+?)\s*$", t, re.I | re.S)
    if not m:
        return None
    rest = m.group(1).strip()
    nm = ""
    a = RX_AS.match(rest)
    if a:
        rest, nm = a.group(1).strip(), a.group(2)
    return ("sysimport", rest.strip("\"'"), nm)


def run(ctx, src, name="", llm=None):
    kind, val, dname = parse_source(src)
    if not kind:
        return f"❌ {val}\nExample: `import system https://github.com/owner/repo` · `import system C:\\Users\\me\\site.zip as mysite`"
    if kind == "folder":
        p = Path(val)
        if not ctx.need("files.read", str(p), f"System import: {p} folder-ta register korbo (copy hobe na, jaigay thakbe)"):
            return "⛔ Permission pai nai."
        from . import atlas
        card = atlas.register(ctx.ws_id, p, name or dname)
        return atlas.card_text(card) + f"\n\n(Folder jaigay-i ache, copy kori ni.)\n\n[[chips:🔎 Bug hunt|bughunt {p};;🧠 Shikho|atlas learn {card['name']};;📋 Sob system|atlas]]"
    if not ctx.need("system.import", kind, f"System import ({kind}): {val} → DreamOS systems folder-e. Kichu chalabo na, shudhu copy."):
        return "⛔ Permission pai nai."
    base = root_dir()
    dest = _unique(base, safe_name(name or dname))
    if kind == "git":
        ok, msg = clone(val, dest, _token(ctx) if "github.com" in val else None)
        origin = val
    else:
        ok, msg = extract_zip(val, dest)
        origin = "zip:" + Path(val).name
    if not ok:
        return "❌ " + msg
    sz = _size(dest)
    if sz > MAX_UNZIPPED:
        shutil.rmtree(dest, ignore_errors=True)
        return "❌ 1 GB-r beshi — bondho."
    from . import atlas, lessons
    try:
        lessons.scan_basic(ctx.ws_id, dest)
    except Exception:
        pass
    card = atlas.register(ctx.ws_id, dest, dest.name, origin=origin, imported=True)
    return (f"✅ Import hoyeche: **{dest.name}** ({round(sz / 1048576, 1)} MB) → {dest}\n\n" + atlas.card_text(card)
            + f"\n\nEkhono kichu chalano hoy ni (dependency install/run `dev {dest}: ...` diye)."
            + f"\n\n[[chips:🔎 Bug hunt|bughunt {dest};;🧠 Shikho|atlas learn {dest.name};;🛠 Dev|dev {dest}: ;;📋 Sob system|atlas]]")
