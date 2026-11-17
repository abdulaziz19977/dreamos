"""Plugin / theme release automation for Noman's WordPress plugins — bump the version everywhere it lives, add a changelog entry, and
build a clean distributable zip. One command turns a finished change into a ready-to-ship release. File operations only; publishing /
uploading to sites stays the owner's step."""
import re
import time
import zipfile
from pathlib import Path

SKIP = {"node_modules", ".git", ".github", "vendor/bin", "__pycache__", ".idea", ".vscode", "tests", "node_modules"}
SKIP_EXT = {".zip", ".log", ".map"}
VER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)")


def _plugin_file(folder):
    """Find the WP plugin main file (has 'Plugin Name:' header) or a theme's style.css ('Theme Name:')."""
    root = Path(folder)
    for p in sorted(root.glob("*.php")):
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:3000]
            if re.search(r"Plugin Name:", head):
                return p, "plugin"
        except Exception:
            pass
    sc = root / "style.css"
    if sc.is_file() and re.search(r"Theme Name:", sc.read_text(encoding="utf-8", errors="replace")[:2000]):
        return sc, "theme"
    return None, None


def current_version(folder):
    f, kind = _plugin_file(folder)
    if not f:
        return None, None, None
    m = re.search(r"Version:\s*([0-9]+\.[0-9]+\.[0-9]+)", f.read_text(encoding="utf-8", errors="replace"))
    return (m.group(1) if m else None), f, kind


def _bump_str(ver, part):
    m = VER_RE.match(ver or "0.0.0")
    a, b, c = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if part == "major":
        a, b, c = a + 1, 0, 0
    elif part == "minor":
        b, c = b + 1, 0
    else:
        c += 1
    return f"{a}.{b}.{c}"


def bump(folder, part="patch"):
    """Bump the version in the main file header, readme.txt 'Stable tag', and PHP version constants. -> (new_version, changed_files, msg)."""
    cur, mainf, kind = current_version(folder)
    if not mainf:
        return None, [], "Ei folder-e WP plugin/theme (Plugin Name / Theme Name header) pelam na."
    if not cur:
        return None, [], "Version header pelam na (jemon `Version: 1.0.0`)."
    new = _bump_str(cur, part)
    changed = []
    root = Path(folder)
    # 1) main file header
    t = mainf.read_text(encoding="utf-8", errors="replace")
    t2 = re.sub(r"(Version:\s*)" + re.escape(cur), r"\g<1>" + new, t, count=1)
    if t2 != t:
        mainf.write_text(t2, encoding="utf-8")
        changed.append(mainf.name)
    # 2) readme.txt Stable tag
    rd = root / "readme.txt"
    if rd.is_file():
        rt = rd.read_text(encoding="utf-8", errors="replace")
        rt2 = re.sub(r"(Stable tag:\s*)" + re.escape(cur), r"\g<1>" + new, rt, count=1)
        if rt2 != rt:
            rd.write_text(rt2, encoding="utf-8")
            changed.append("readme.txt")
    # 3) PHP version constants that held the old version
    for p in list(root.glob("*.php")) + list(root.glob("includes/*.php")):
        try:
            c = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        c2 = re.sub(r"((?:define\s*\(\s*['\"][A-Z0-9_]*VERSION['\"]\s*,\s*|const\s+[A-Z0-9_]*VERSION\s*=\s*|\$version\s*=\s*)['\"])" + re.escape(cur) + r"(['\"])",
                    r"\g<1>" + new + r"\g<2>", c)
        if c2 != c:
            p.write_text(c2, encoding="utf-8")
            if p.name not in changed:
                changed.append(p.name)
    return new, changed, f"Version {cur} → {new} ({', '.join(changed) or 'main file'})"


def add_changelog(folder, version, note):
    """Prepend a changelog entry to readme.txt's == Changelog == or CHANGELOG.md."""
    root = Path(folder)
    note = (note or "").strip() or "Maintenance release."
    entry_md = f"## {version} — {time.strftime('%Y-%m-%d')}\n- {note}\n\n"
    rd = root / "readme.txt"
    if rd.is_file() and "== Changelog ==" in rd.read_text(encoding="utf-8", errors="replace"):
        t = rd.read_text(encoding="utf-8", errors="replace")
        t = t.replace("== Changelog ==", f"== Changelog ==\n\n= {version} =\n* {note}", 1)
        rd.write_text(t, encoding="utf-8")
        return "readme.txt"
    cl = root / "CHANGELOG.md"
    old = cl.read_text(encoding="utf-8", errors="replace") if cl.is_file() else "# Changelog\n\n"
    head, _, rest = old.partition("\n")
    cl.write_text(head + "\n\n" + entry_md + rest, encoding="utf-8")
    return "CHANGELOG.md"


def build_zip(folder, out_dir=None):
    """Zip the plugin/theme for distribution (skips dev junk). -> (zip_path, note)."""
    root = Path(folder)
    _, _, kind = current_version(folder)
    ver, _, _ = current_version(folder)
    from . import db
    out_dir = Path(out_dir) if out_dir else (db.DATA / "releases")
    out_dir.mkdir(parents=True, exist_ok=True)
    name = root.name
    zp = out_dir / f"{name}-{ver or 'dev'}.zip"
    n = 0
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for p in root.rglob("*"):
            if not p.is_file() or p.suffix.lower() in SKIP_EXT:
                continue
            rel = p.relative_to(root)
            if any(part in SKIP for part in rel.parts) or p.name.startswith("."):
                continue
            z.write(p, Path(name) / rel)     # wrap in a top folder, like a real plugin zip
            n += 1
    return zp, f"{n} file, {zp.stat().st_size // 1024} KB"


def release(ctx, folder, part="patch", note=""):
    p = Path(folder).expanduser()
    if not p.is_dir():
        return f"'{folder}' folder nei."
    if not ctx.need("files.write", str(p), f"'{p.name}' plugin-er version bump + changelog likhbe ({part})"):
        return "DENIED"
    new, changed, msg = bump(str(p), part)
    if not new:
        return msg
    if not (note or "").strip():                      # no note given -> take it from git commits since the last tag
        try:
            from . import changelog
            note = changelog.notes(str(p))
        except Exception:
            note = ""
    clf = add_changelog(str(p), new, note)
    zp, znote = build_zip(str(p))
    return (f"🚀 Release ready: {p.name} v{new}\n{msg}\nChangelog: {clf}\n📦 Zip: {zp} ({znote})"
            f"\n\n[[details]]\n[[path:{zp}]]\nDeploy: zip ta WP admin → Plugins → Add New → Upload diye, ba tomar site-e update push koro (publish tumi)."
            f" Git thakle: `code {p} : git commit kore dao` tarpor tumi push korba.")


def detect(text):
    m = re.match(r"^\s*(?:release|plugin release)\s+(\S+)(?:\s+(major|minor|patch))?\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("release", m.group(1).strip(), (m.group(2) or "patch").lower(), m.group(3).strip())
    m = re.match(r"^\s*(?:release|plugin release)\s+(\S+)(?:\s+(major|minor|patch))?\s*$", text, re.I)
    if m:
        return ("release", m.group(1).strip(), (m.group(2) or "patch").lower(), "")
    m = re.match(r"^\s*bump\s+(\S+)(?:\s+(major|minor|patch))?\s*$", text, re.I)
    if m:
        return ("bump", m.group(1).strip(), (m.group(2) or "patch").lower())
    return None
