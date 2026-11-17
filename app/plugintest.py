"""Plugin auto-test for Noman's WordPress plugins/themes — two levels, so a release is checked BEFORE a customer gets it.

1) `plugintest <folder>` — static checks, run anywhere, nothing is changed: plugin header, version consistency (header / readme Stable tag /
   PHP constant), `php -l` syntax check of every PHP file (when php is installed), UTF-8 BOM / output before `<?php` (the classic
   "headers already sent"), missing ABSPATH guard, debug leftovers, risky patterns (SQL built from $_GET/$_POST without prepare(),
   unserialize of user input, eval, unescaped echo of user input, AJAX/admin-post handler without a nonce check), shipped junk
   (.git, node_modules, logs), text-domain mix-ups.
2) `plugintest <folder> on <site>` — live test on one of YOUR TEST sites (SSH + WP-CLI): installs the zip, activates it, opens the home
   page / wp-login / wp-admin / REST, looks for Fatal / Parse errors in the pages and in debug.log, and deactivates it again.
   Only sites you marked with `plugintest site add <name>` are allowed — never a live customer site by accident. Needs your approval.
Pass/fail: any critical/high finding (static) or any failed live check = FAIL."""
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from . import db, pluginrelease, siteguard

SKIP_DIRS = {"vendor", "node_modules", ".git", "tests", "test", "assets-src", "build"}
JUNK = (".git", "node_modules", ".DS_Store", "Thumbs.db", ".idea", ".vscode", "error_log", "debug.log", "npm-debug.log")
PHP_EXT = (".php", ".phtml", ".inc")


# ---------------------------------------------------------------- static checks
def _php_files(root):
    out = []
    for p in sorted(Path(root).rglob("*")):
        if p.is_file() and p.suffix.lower() in PHP_EXT and not any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            out.append(p)
    return out


def _read(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def static_check(folder):
    """-> list of {'severity','file','msg'} (severity: critical/high/medium/low) + info dict."""
    root = Path(folder).expanduser()
    fs = []

    def add(sev, file, msg):
        fs.append({"severity": sev, "file": str(file), "msg": msg})

    main, kind = pluginrelease._plugin_file(str(root))
    info = {"kind": kind, "main": main.name if main else None, "php_files": 0, "php_lint": None}
    if not main:
        add("critical", root.name, "Plugin Name / Theme Name header-wala main file pelam na — WordPress eta chinbe na")
        return fs, info
    ver, _, _ = pluginrelease.current_version(str(root))
    if not ver:
        add("high", main.name, "`Version: x.y.z` header nei")
    else:
        rd = root / "readme.txt"
        if rd.is_file():
            m = re.search(r"Stable tag:\s*([0-9][^\s]*)", _read(rd))
            if m and m.group(1) != ver:
                add("medium", "readme.txt", f"Stable tag {m.group(1)} ≠ plugin Version {ver}")
        for p in _php_files(root):
            for m in re.finditer(r"(?:define\s*\(\s*['\"][A-Z0-9_]*VERSION['\"]\s*,\s*|const\s+[A-Z0-9_]*VERSION\s*=\s*)['\"]([0-9][^'\"]*)['\"]", _read(p)):
                if m.group(1) != ver:
                    add("medium", p.name, f"version constant {m.group(1)} ≠ header Version {ver}")
    td = re.search(r"Text Domain:\s*([\w\-]+)", _read(main))

    php_files = _php_files(root)
    info["php_files"] = len(php_files)
    php = shutil.which("php")
    if php:
        bad = 0
        for p in php_files[:400]:
            try:
                r = subprocess.run([php, "-l", str(p)], capture_output=True, text=True, timeout=30)
                if r.returncode != 0:
                    bad += 1
                    add("critical", p.relative_to(root), "PHP syntax error: " + (r.stdout + r.stderr).strip().splitlines()[0][:160])
            except Exception:
                pass
        info["php_lint"] = "ok" if not bad else f"{bad} ta error"
    else:
        info["php_lint"] = "php nei"
    domains = {}
    for p in php_files:
        txt = _read(p)
        rel = p.relative_to(root)
        raw = p.read_bytes()[:4] if p.exists() else b""
        if raw.startswith(b"\xef\xbb\xbf"):
            add("high", rel, "UTF-8 BOM ache — 'headers already sent' hobe")
        elif txt[:1] in (" ", "\n", "\t", "\r") and txt.lstrip().startswith("<?php"):
            add("high", rel, "<?php-er age faka jayga/newline — output age-e jabe, 'headers already sent'")
        if re.search(r"\?>\s*\n\s*\n+\s*$", txt) or re.search(r"\?>[ \t]*\r?\n[ \t\r\n]+$", txt):
            add("medium", rel, "file-er shesh-e `?>`-er por extra newline — closing tag-i baad dao")
        has_code = re.search(r"\b(?:add_action|add_filter|class\s+\w+|function\s+\w+)\b", txt)
        if has_code and rel.name != "index.php" and p != main and not re.search(r"ABSPATH|WPINC|WP_UNINSTALL_PLUGIN|exit|die\s*\(", txt[:1500]):
            add("low", rel, "ABSPATH guard nei — shorashori URL-e khullei code chalte pare")
        for pat, sev, msg in [
            (r"\bvar_dump\s*\(|\bprint_r\s*\((?![^)]*,\s*true)", "low", "debug leftover (var_dump / print_r)"),
            (r"\beval\s*\(", "high", "eval() — kono dorkar nei, bipojjonok"),
            (r"unserialize\s*\(\s*\$_(?:GET|POST|REQUEST|COOKIE)", "high", "user-input theke unserialize — object injection"),
            (r"\$wpdb->(?:query|get_results|get_row|get_var|get_col)\s*\(\s*[\"'][^\"']*\$_(?:GET|POST|REQUEST)", "high", "SQL-e shorashori $_GET/$_POST — SQL injection (prepare() lagbe)"),
            (r"\$wpdb->(?:query|get_results|get_row|get_var|get_col)\s*\(\s*\"[^\"]*\{?\$(?!wpdb|table|this)\w+[^\"]*\"", "medium", "SQL-e variable boshano — prepare() use koro"),
            (r"echo\s+(?:@)?\$_(?:GET|POST|REQUEST)", "medium", "user-input shorashori echo — esc_html()/esc_attr() lagbe (XSS)"),
            (r"(?:shell_exec|passthru|system|popen|proc_open)\s*\(", "medium", "shell command chalay — dorkar kina dekho"),
        ]:
            if re.search(pat, txt):
                add(sev, rel, msg)
        if re.search(r"add_action\s*\(\s*['\"](?:wp_ajax_|admin_post_)(?!nopriv)", txt) and not re.search(r"check_ajax_referer|wp_verify_nonce|check_admin_referer", txt):
            add("medium", rel, "AJAX/admin-post handler-e nonce check nei (CSRF) — check_ajax_referer / wp_verify_nonce")
        if re.search(r"add_action\s*\(\s*['\"]wp_ajax_nopriv_", txt) and re.search(r"\$_(?:POST|GET|REQUEST)", txt) and not re.search(r"wp_verify_nonce|check_ajax_referer", txt):
            add("medium", rel, "public (nopriv) AJAX endpoint-e nonce nei")
        for m in re.finditer(r"\b(?:__|_e|esc_html__|esc_attr__|esc_html_e|esc_attr_e|_x|_n)\s*\(\s*(?:'[^']*'|\"[^\"]*\")\s*,\s*(?:'([\w\-]+)'|\"([\w\-]+)\")", txt):
            d = m.group(1) or m.group(2)
            domains[d] = domains.get(d, 0) + 1
    if td and domains:
        other = {d: n for d, n in domains.items() if d != td.group(1)}
        if other:
            add("low", main.name, f"Text Domain `{td.group(1)}` kintu onno domain-o use hoyeche: " + ", ".join(f"{d} ({n})" for d, n in list(other.items())[:3]))
    junk = []
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if any(part in JUNK for part in rel.parts) or p.suffix.lower() in (".log", ".zip", ".map") or (p.is_file() and p.stat().st_size > 5_000_000):
            junk.append(str(rel))
    if junk:
        add("low", root.name, f"zip-e dhukbe na emon file/folder ache ({len(junk)}): " + ", ".join(junk[:4]))
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    fs.sort(key=lambda f: (order[f["severity"]], f["file"]))
    return fs, info


def render_static(folder, fs, info):
    icons = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}
    bad = [f for f in fs if f["severity"] in ("critical", "high")]
    head = f"🧪 {Path(folder).name} ({info.get('kind') or '?'}) — {info.get('php_files', 0)} PHP file, php -l: {info.get('php_lint')}"
    out = [head, ("❌ FAIL" if bad else "✅ PASS") + f" — {len(bad)} ta bhoyonkor/uchcho, {len(fs) - len(bad)} ta halka"]
    for f in fs[:30]:
        out.append(f"{icons[f['severity']]} {f['file']} — {f['msg']}")
    if len(fs) > 30:
        out.append(f"… aro {len(fs) - 30} ta")
    if info.get("php_lint") == "php nei":
        out.append("ℹ️ Ei PC-te `php` nei, tai syntax check hoy ni (PHP install korle `php -l` o cholbe).")
    return "\n".join(out)


# ---------------------------------------------------------------- live test (test site over SSH + WP-CLI)
def test_sites():
    return [x for x in (db.get_setting("plugintest_sites") or "").split(",") if x]


def site_add(name):
    name = (name or "").strip().lower()
    if not siteguard.get_site(name):
        return f"'{name}' Site Guard-e nei. Age `siteguard add {name} user@host[:port] <url>`."
    ss = test_sites()
    if name not in ss:
        ss.append(name)
        db.set_setting("plugintest_sites", ",".join(ss))
    return f"✅ '{name}' ekhon TEST site — ekhane plugin install/activate kore test kora jabe. (Live customer site-ke eta dio na.)"


def site_remove(name):
    db.set_setting("plugintest_sites", ",".join(x for x in test_sites() if x != (name or "").strip().lower()))
    return f"'{name}' test site list theke baad."


def site_cmd(action, name=""):
    if action == "add":
        return site_add(name)
    if action == "remove":
        return site_remove(name)
    ss = test_sites()
    return ("🧪 Test site: " + ", ".join(ss)) if ss else "Kono test site nei. `plugintest site add <siteguard-naam>`."


FATAL = r"Fatal error[^<]{0,160}|Parse error[^<]{0,160}|Uncaught [^<]{0,160}|There has been a critical error[^<]{0,80}"


def live_script(root, slug, remote_zip, urls, keep=False):
    q = shlex.quote
    lines = [f"cd {q(root)} || {{ echo '==ERR no-root'; exit 0; }}",
             "command -v wp >/dev/null 2>&1 || { echo '==ERR no-wpcli'; exit 0; }",
             "echo '==PRE'; wp plugin get " + q(slug) + " --fields=name,status,version --format=csv 2>/dev/null | tail -n +2",
             "LOG0=$(wc -c < wp-content/debug.log 2>/dev/null || echo 0); LOG0=${LOG0:-0}",
             "echo '==INSTALL'; wp plugin install " + q(remote_zip) + " --force --activate 2>&1 | tail -n 15; echo \"rc=${PIPESTATUS[0]}\""]
    for label, url, follow in urls:
        lines.append(f"echo '==HTTP {label}'; curl -sk {'-L ' if follow else ''}-o /tmp/dreamos-pt-body -w '%{{http_code}} %{{time_total}}\\n' --max-time 40 {q(url)}")
        lines.append(f"head -c 300000 /tmp/dreamos-pt-body 2>/dev/null | grep -aEo {q(FATAL)} | head -3")
    lines += ["echo '==ACTIVE'; wp plugin list --status=active --field=name 2>/dev/null",
              "echo '==LOG1'; tail -c +$((LOG0 + 1)) wp-content/debug.log 2>/dev/null | tail -n 40 | head -c 4000"]
    if not keep:
        lines.append("echo '==DEACT'; wp plugin deactivate " + q(slug) + " 2>&1 | tail -n 3")
    lines.append("rm -f " + q(remote_zip) + " /tmp/dreamos-pt-body; echo '==END'")
    return "\n".join(lines)


def _sections(out):
    secs, cur = {}, None
    for ln in out.splitlines():
        m = re.match(r"^==(\S+)(?: (.*))?$", ln)
        if m:
            cur = m.group(1) + (":" + m.group(2) if m.group(2) else "")
            secs[cur] = []
        elif cur:
            secs[cur].append(ln)
    return secs


def parse_live(out, slug):
    """-> list of (ok: bool, label, detail)"""
    s = _sections(out)
    res = []
    err = next((k for k in s if k.startswith("ERR")), None)
    if err:
        return [(False, "setup", "WP root pai ni" if "no-root" in err else "server-e WP-CLI (`wp`) nai")]
    ins = "\n".join(s.get("INSTALL", []))
    rc = re.search(r"rc=(\d+)", ins)
    res.append((bool(rc and rc.group(1) == "0"), "install + activate", ins.strip().splitlines()[-2][:120] if len(ins.strip().splitlines()) > 1 else ins[:120]))
    for k, body in s.items():
        if not k.startswith("HTTP:"):
            continue
        label = k.split(":", 1)[1]
        m = next((re.match(r"^(\d{3}) ([\d.]+)", x) for x in body if re.match(r"^\d{3} ", x)), None)
        code = int(m.group(1)) if m else 0
        secs_ = float(m.group(2)) if m else 0.0
        fatal = [x.strip() for x in body if re.search(r"Fatal error|Parse error|Uncaught|critical error", x)]
        good = (code in (200, 301, 302)) if label != "home" else (code == 200)
        ok = good and not fatal
        res.append((ok, f"page {label}", f"HTTP {code}, {secs_:.1f}s" + (f" — {fatal[0][:120]}" if fatal else "")))
    active = [x.strip() for x in s.get("ACTIVE", [])]
    res.append((slug in active, "plugin active", "active list-e ache" if slug in active else "activate hoy ni"))
    log1 = "\n".join(s.get("LOG1", []))
    fatals = [x for x in log1.splitlines() if re.search(r"PHP (Fatal|Parse)|Uncaught", x)]
    warns = [x for x in log1.splitlines() if re.search(r"PHP (Warning|Notice|Deprecated)", x)]
    res.append((not fatals, "debug.log", (f"{len(fatals)} Fatal: {fatals[0][:100]}" if fatals else (f"fatal nei, {len(warns)} warning/notice" if warns else "kono error nei"))))
    return res


def live_test(ctx, folder, site_name, keep=False, t=None):
    root = Path(folder).expanduser()
    if not root.is_dir():
        return f"'{folder}' folder nei."
    site = siteguard.get_site(site_name)
    if not site:
        return f"'{site_name}' naame site nai. `siteguard` dekho."
    if site["name"] not in test_sites():
        return (f"⛔ '{site_name}' TEST site hishebe marked na. Live customer site-e ghotona kore install na hoy tai age bole dao:\n"
                f"`plugintest site add {site_name}` (shudhu tomar nijer test site-ke).")
    fs, info = static_check(str(root))
    if any(f["severity"] in ("critical", "high") for f in fs):
        return render_static(str(root), fs, info) + "\n\n⛔ Static check-e fail — server-e install korlam na. Age ei gulo thik koro."
    if not ctx.need("deploy.staging", site["name"], f"'{root.name}' plugin test site '{site['name']}'-e install + activate kore test korbe, tarpor deactivate"):
        return "DENIED"
    t = t or siteguard.transport(site)
    slug = root.name
    zp, znote = pluginrelease.build_zip(str(root), Path(db.DATA) / "plugintest")
    remote_zip = f"/tmp/dreamos-pt-{int(time.time())}-{slug}.zip"
    ctx.log(f"📦 zip upload ({znote}) → {site['name']}")
    if hasattr(t, "put"):
        t.put(str(zp), remote_zip)
    else:
        r = subprocess.run(t._cmd("cat > " + shlex.quote(remote_zip)), input=zp.read_bytes(), capture_output=True, timeout=600)
        if r.returncode != 0:
            return "zip upload hoy ni: " + siteguard._ssh_error(r.stderr.decode("utf-8", "replace"))
    roots = siteguard.wp_roots(site.get("roots") or [t.home()], t)
    if not roots:
        return "Server-e WordPress (wp-config.php) pai ni."
    base = (site.get("urls") or [""])[0].rstrip("/")
    if not base:
        return "Site-er URL nei — `siteguard add` e url dao."
    urls = [("home", base + "/", True), ("login", base + "/wp-login.php", True), ("admin", base + "/wp-admin/", False), ("rest", base + "/wp-json/", True)]
    ctx.log(f"🧪 {site['name']}-e install + test cholche…")
    code, out = t.sh(live_script(roots[0], slug, remote_zip, urls, keep), 900)
    res = parse_live(out, slug)
    ok = all(x[0] for x in res)
    lines = [f"🧪 Live test: {slug} → {site['name']}", ("✅ PASS" if ok else "❌ FAIL")]
    lines += [f"{'✅' if o else '❌'} {lab}: {det}" for o, lab, det in res]
    if not keep:
        lines.append("↩️ Test-er por plugin deactivate kora hoyeche (--keep dile active thakto).")
    if fs:
        lines.append(f"\nStatic: {len(fs)} ta halka/medium note ache — `plugintest {folder}` diye dekho.")
    return "\n".join(lines)


def static_cmd(ctx, folder):
    p = Path(folder).expanduser()
    if not p.is_dir():
        return f"'{folder}' folder nei."
    if not ctx.need("files.read", str(p), f"'{p.name}' plugin folder pore static test korte (kichu bodlay na)"):
        return "DENIED"
    fs, info = static_check(str(p))
    return render_static(str(p), fs, info)


def detect(text):
    m = re.match(r"^\s*plugintest\s+site\s+(add|remove|list)\s*(\S*)\s*$", text, re.I)
    if m:
        return ("plugintest_site", m.group(1).lower(), m.group(2).lower())
    m = re.match(r"^\s*plugin\s*test\s+(\S+)\s+on\s+(\S+)(\s+--keep)?\s*$", text, re.I)
    if m:
        return ("plugintest_live", m.group(1).strip('"'), m.group(2).lower(), bool(m.group(3)))
    m = re.match(r"^\s*plugin\s*test\s+(.+?)\s*$", text, re.I)
    if m and not re.match(r"^site\b", m.group(1), re.I):
        return ("plugintest", m.group(1).strip('"'))
    return None
