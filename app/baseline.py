"""Site Guard baseline diff — fingerprint (sha256) every code file of a site while it is CLEAN, and later show exactly what changed:
new files, modified files, removed files — each graded by where it is (a new .php in uploads/ is critical; a changed WordPress core
file is high; a plugin folder with many changes is probably just an update). This catches malware the pattern scanner has never seen,
because it does not need to recognise the malware — only that the file was not there yesterday.

  baseline create <site|folder>   take the clean snapshot (run it right after a scan comes back clean)
  baseline check <site|folder|all> compare now vs snapshot (read-only; `all` = every site that has a baseline)
  baseline accept <site|folder>   you checked the changes and they are fine -> make the current state the new baseline
Read-only on the server: it only reads files. Snapshots live in DreamOS's data folder."""
import json
import re
import shlex
import subprocess
import time
from pathlib import Path

from . import db, siteguard

HASH_SRC = Path(__file__).with_name("siteguard_hash.py")
CORE_ROOT = siteguard.CORE_ROOT
MANY = 15                      # this many changes inside one plugin/theme folder = "looks like an update", not an attack


def _file(name):
    return siteguard._dir() / f"{name}-baseline.json"


def load(name):
    f = _file(name)
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
    except Exception:
        return None


def snapshot(t, roots):
    """Hash the code files of the roots through a siteguard transport. -> {'files': {...}, 'n': int}"""
    if isinstance(t, siteguard.Local):
        from . import siteguard_hash
        return siteguard_hash.hash_tree(roots or [t.root])
    if hasattr(t, "hash_tree"):                        # test doubles / other transports
        return t.hash_tree(roots)
    src = HASH_SRC.read_text(encoding="utf-8")
    args = [r or "~" for r in (roots or ["~"])]
    py = ("for p in python3 /usr/bin/python3 /opt/alt/python3*/bin/python3 /usr/local/bin/python3 python; do "
          "command -v $p >/dev/null 2>&1 && exec $p - " + " ".join(shlex.quote(a) for a in args) + "; done; echo NO_PYTHON >&2; exit 127")
    try:
        r = subprocess.run(t._cmd("bash -lc " + shlex.quote(py)), input=src, capture_output=True, text=True, timeout=1800, errors="replace")
    except subprocess.TimeoutExpired:
        raise RuntimeError("fingerprint 30 minute-eo shesh hoy ni")
    if r.returncode != 0:
        raise RuntimeError(siteguard._ssh_error(r.stderr or r.stdout))
    return json.loads(r.stdout[r.stdout.index("{"):])


def compare(old, new):
    """old/new: {path: [sha, size]} -> {'added': [...], 'modified': [...], 'removed': [...]} (sorted paths)."""
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    modified = sorted(p for p in set(old) & set(new) if old[p][0] != new[p][0])
    return {"added": added, "modified": modified, "removed": removed}


def _parts(path):
    return [x.lower() for x in Path(path).parts]


def _plugin_key(path):
    """'.../wp-content/plugins/foo/x.php' -> 'plugins/foo'; None when not inside a plugin/theme folder."""
    ps = Path(path).parts
    for i, p in enumerate(ps):
        if p.lower() in ("plugins", "themes") and i > 0 and ps[i - 1].lower() == "wp-content" and i + 1 < len(ps) - 0:
            return f"{p.lower()}/{ps[i + 1]}" if i + 1 < len(ps) else None
    return None


def grade(path, kind):
    """-> (severity, why) for one changed file."""
    ps = _parts(path)
    low = ps[-1] if ps else ""
    php = low.endswith((".php", ".phtml", ".php5", ".php7", ".phar", ".inc", ".pht"))
    if "uploads" in ps and (php or low == ".htaccess"):
        return "critical", "uploads folder-e " + ("notun " if kind == "added" else "bodlano ") + "PHP/.htaccess — uploads-e kokhono PHP thake na"
    if "mu-plugins" in ps and kind != "removed":
        return "high", "mu-plugins-e " + ("notun" if kind == "added" else "poriborton") + " (auto-load hoy, hacklink-er pochondo-er jayga)"
    if low in ("wp-config.php", ".htaccess", ".user.ini", "php.ini") and kind != "removed":
        return "high", f"{low} " + ("notun" if kind == "added" else "bodleche")
    if kind == "added" and php and low.startswith("."):
        return "high", "lukano (dot) naam-er notun PHP file"
    if kind == "added" and php and "wp-content" not in ps and "wp-admin" not in ps and "wp-includes" not in ps and low not in CORE_ROOT:
        return "high", "WordPress-er bairer folder-e notun PHP file"
    if ("wp-admin" in ps or "wp-includes" in ps or (len(ps) >= 2 and low in CORE_ROOT)) and kind != "removed":
        return "high", "WordPress core file " + ("notun" if kind == "added" else "bodleche") + " (update na hole shondehjonok)"
    if kind == "added" and php:
        return "medium", "notun PHP file"
    if kind == "modified" and php:
        return "low", "PHP file bodleche"
    return "low", "poriborton"


def analyse(diff):
    """Grade a diff; group plugin/theme folders with lots of changes into one 'probably an update' line. -> list of findings."""
    groups = {}
    for kind in ("added", "modified"):
        for p in diff[kind]:
            k = _plugin_key(p)
            if k:
                groups.setdefault(k, []).append((kind, p))
    bulk = {k for k, v in groups.items() if len(v) >= MANY}
    findings = []
    for k in sorted(bulk):
        a = sum(1 for kd, _ in groups[k] if kd == "added")
        findings.append({"severity": "low", "path": k, "kind": "update",
                         "why": f"{len(groups[k])} ta file bodleche ({a} notun) — shombhoboto update. Tumi update koro ni hole dekho."})
    for kind in ("added", "modified", "removed"):
        for p in diff[kind]:
            k = _plugin_key(p)
            if k in bulk:
                sev, why = grade(p, kind)
                if sev in ("critical", "high"):           # still call out the dangerous ones even inside an updated plugin
                    findings.append({"severity": sev, "path": p, "kind": kind, "why": why})
                continue
            if kind == "removed":
                continue
            sev, why = grade(p, kind)
            findings.append({"severity": sev, "path": p, "kind": kind, "why": why})
    core = [f for f in findings if f["severity"] == "high" and "core file" in f["why"]]
    if len(core) > MANY:                                   # a WordPress core update rewrites hundreds of files: one line
        findings = [f for f in findings if f not in core]
        findings.append({"severity": "low", "path": "wp-admin/wp-includes", "kind": "update",
                         "why": f"{len(core)} ta WordPress core file bodleche — shombhoboto WordPress update. `siteguard scan` diye checksum-o dekho."})
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings.sort(key=lambda f: (order[f["severity"]], f["path"]))
    return findings


def _resolve(target):
    """site name | folder -> (name, transport, roots) or (None, None, msg)."""
    s = siteguard.get_site(target)
    if s:
        t = siteguard.transport(s)
        roots = s.get("roots") or [t.home()]
        return s["name"], t, roots
    p = Path(target).expanduser()
    if p.is_dir():
        name = "local-" + re.sub(r"[^a-z0-9]+", "-", p.name.lower())[:20]
        return name, siteguard.Local(p), [str(p)]
    return None, None, f"'{target}' naame site/folder nai. `siteguard` dekho."


def create(ctx, target):
    name, t, roots = _resolve(target)
    if not name:
        return roots
    if not ctx.need("site.scan", name, f"'{name}' er shob code file-er fingerprint nite (shudhu pore, kichu bodlay na)"):
        return "DENIED"
    ctx.log(f"🧬 {name}: file fingerprint nichhi…")
    snap = snapshot(t, roots)
    _file(name).write_text(json.dumps({"ts": int(time.time()), "roots": roots, "files": snap["files"], "truncated": snap.get("truncated", False)}), encoding="utf-8")
    return (f"🧬 Baseline holo: {name} — {snap['n']} ta code file. Ekhon theke `baseline check {target}` dile ki bodlalo dekhabo.\n"
            "⚠️ Site clean thakle-i baseline nao (age `siteguard scan` dekho) — noile malware-o 'normal' dhora hobe.")


def render(name, diff, findings, base_ts):
    ago = max(1, int((time.time() - base_ts) / 3600))
    total = len(diff["added"]) + len(diff["modified"]) + len(diff["removed"])
    if not total:
        return f"✅ {name}: baseline-er por ({ago} ghonta) kono file bodlayni."
    icons = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}
    out = [f"🧬 {name}: baseline-er por ({ago} ghonta) +{len(diff['added'])} notun, ~{len(diff['modified'])} bodlano, -{len(diff['removed'])} muche gese"]
    for f in findings[:25]:
        out.append(f"{icons[f['severity']]} {f['path']} — {f['why']}")
    if len(findings) > 25:
        out.append(f"… aro {len(findings) - 25} ta")
    bad = sum(1 for f in findings if f["severity"] in ("critical", "high"))
    out.append("\n" + (f"⚠️ {bad} ta shondehjonok — `siteguard scan {name}` diye puro scan koro." if bad else
                      "Shob e shadharon dekhachhe. Tumi nije kore thakle `baseline accept " + name + "` dao."))
    return "\n".join(out)


def check_one(ctx, name, t, roots):
    base = load(name)
    if not base:
        return None, f"'{name}'-er baseline nei — `baseline create {name}` age.", []
    snap = snapshot(t, base.get("roots") or roots)
    diff = compare(base["files"], snap["files"])
    findings = analyse(diff)
    return diff, render(name, diff, findings, base["ts"]), findings


def check(ctx, target):
    if target.lower() in ("all", "shob", "sob"):
        names = [s["name"] for s in siteguard.sites() if load(s["name"])]
        if not names:
            return "Kono site-er baseline nei. `baseline create <site>` age."
        if not ctx.need("site.scan", "baseline", "shob site-er file-er fingerprint milate (shudhu pore)"):
            return "DENIED"
        outs, alerts = [], []
        for n in names:
            s = siteguard.get_site(n)
            try:
                diff, text, fs = check_one(ctx, n, siteguard.transport(s), s.get("roots") or [])
                outs.append(text)
                if any(f["severity"] in ("critical", "high") for f in fs):
                    alerts.append(n)
            except Exception as ex:
                outs.append(f"🧬 {n}: ❌ {str(ex)[:200]}")
        if alerts and getattr(ctx, "unattended", False):
            try:
                from .agent import notify
                notify("🧬 Baseline: shondehjonok poriborton", ", ".join(alerts))
            except Exception:
                pass
        return "\n\n".join(outs)
    name, t, roots = _resolve(target)
    if not name:
        return roots
    if not ctx.need("site.scan", name, f"'{name}'-er file-er fingerprint milate (shudhu pore, kichu bodlay na)"):
        return "DENIED"
    return check_one(ctx, name, t, roots)[1]


def accept(ctx, target):
    name, t, roots = _resolve(target)
    if not name:
        return roots
    if not load(name):
        return f"'{name}'-er baseline nei — `baseline create {target}` age."
    return create(ctx, target).replace("Baseline holo", "Baseline notun kore holo")


def detect(text):
    m = re.match(r"^\s*baseline\s+(create|check|accept)\s+(.+?)\s*$", text, re.I)
    if m:
        return ("baseline_" + m.group(1).lower(), m.group(2).strip().strip('"'))
    return None
