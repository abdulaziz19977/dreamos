#!/usr/bin/env python3
"""DreamOS Site Guard scanner — standard library only, so the SAME file runs on this PC or on a cPanel / VPS server over SSH
(`ssh host python3 - ROOT... < siteguard_scan.py`). It only READS files; it never changes anything.
Prints one JSON object: {"roots": [...], "findings": [...], "stats": {...}}.

Built from real attacks on DreamLance IT sites (2026): hacklink injection in theme files + mu-plugins (panel.hacklinkmarket.com),
random-named webshells with 777, a fake wp-config.php in .well-known pointing to an external database, botnet downloader in a
backup plugin + theme (wget/curl of bot_linux_x86_64 from a C2 IP, hidden in fake .systemd-session folders)."""
import hashlib
import json
import os
import re
import stat
import sys
import time

MAX_READ = 2_000_000
# attackers hid files in ~/tmp, ~/mail, ~/ssl/certs and lscache before, so those ARE scanned; only these are skipped
SKIP_DIRS = {".git", "node_modules", ".trash", "dreamos-quarantine", ".cagefs", ".npm", ".composer", ".wp-cli", "logs", "access-logs"}
WEB = ("public_html", "wp-content", "wp-includes", "wp-admin", "www", "htdocs")
PHP_EXT = (".php", ".phtml", ".php5", ".php7", ".phar", ".inc", ".pht", ".shtml")

# (id, severity, regex, why) — content rules for PHP-like files
RULES = [
    ("eval-decode", "critical", r"\b(?:eval|assert)\s*\(\s*(?:@\s*)?(?:base64_decode|gzinflate|gzuncompress|gzdecode|str_rot13|strrev|hex2bin|convert_uudecode|rawurldecode)\s*\(",
     "code-ke decode kore chalay (eval + base64/gzinflate) — classic backdoor"),
    ("eval-input", "critical", r"\b(?:eval|assert|system|shell_exec|passthru|exec|popen|proc_open)\s*\(\s*(?:@\s*)?(?:stripslashes\s*\(\s*)?\$_(?:POST|GET|REQUEST|COOKIE|SERVER)",
     "browser theke pathano command shorashori chalay — webshell"),
    ("preg-e", "critical", r"preg_replace\s*\(\s*['\"](.).{0,200}?\1[a-zA-Z]*e[a-zA-Z]*['\"]", "preg_replace /e diye code chalay"),
    ("create-func", "high", r"create_function\s*\(\s*['\"]{2}\s*,\s*(?:base64_decode|gzinflate|\$)", "create_function diye lukano code"),
    ("var-func", "high", r"\$\w+\s*=\s*['\"](?:base|ba'\s*\.\s*'se|as'\s*\.\s*'sert|e'\s*\.\s*'val)[^;]{0,40};\s*\$\w+\s*\(", "function-er naam tukro kore jure chalay (lukano eval)"),
    ("remote-exec", "critical", r"(?:file_get_contents|curl_exec|wp_remote_get|fopen)\s*\([^;]{0,200}https?://[^;]{0,400}(?:eval|include|require|file_put_contents)",
     "bairer URL theke code ene chalay / file-e lekhe"),
    ("hacklink", "critical", r"hacklink|hacklinkmarket|panel\.hacklinkmarket\.com|backlink-?seller|linkpanel",
     "hacklink / spam backlink panel (May 2026 attack-er moto)"),
    ("c2-ioc", "critical", r"62\.60\.131\.169|bot_linux_x86_64|\.systemd-session|xmrig|kinsing|kdevtmpfsi",
     "botnet / miner-er chinho (Aug 2026 attack-er moto)"),
    ("shell-marker", "critical", r"FilesMan|WSO\s*[0-9.]+|b374k|Alfa\s*Shell|AlfaTeam|IndoXploit|Uname:\s*<|r57shell|c99shell|0byt3m1n1|mini\s*shell|Sym403|LeafMailer|anonsec",
     "jana webshell / mailer"),
    ("downloader", "critical", r"(?:wget|curl)\s+(?:-[a-zA-Z]+\s+)*https?://\d{1,3}(?:\.\d{1,3}){3}", "IP theke file namay (bot downloader)"),
    ("spam-seo", "high", r"(?:slot\s*gacor|situs\s*slot|judi\s*online|casino\s*online|bandar\s*togel|viagra|cialis|replica\s*watches|deneme\s*bonusu|bahis|pin-?up\s*casino)",
     "SEO spam (casino / slot / pharma) lekha"),
    ("cloak-ua", "high", r"(?:HTTP_USER_AGENT|HTTP_REFERER)['\"]?\]?\s*\)?[^;]{0,120}(?:google|bing|yandex|bot)[^;]{0,200}(?:header\s*\(\s*['\"]Location|echo|print|include)",
     "Google bot-ke alada jinish dekhay (cloaking)"),
    ("hidden-links", "high", r"(?:display\s*:\s*none|position\s*:\s*absolute;\s*left\s*:\s*-\d{3,}px|font-size\s*:\s*0)[^<]{0,80}<a\s+href=['\"]https?://",
     "lukano link (SEO spam)"),
    ("goto-obf", "medium", r"(?:goto\s+\w+;\s*){12,}", "goto diye jot pakano code (obfuscation)"),
]
RX = [(i, s, re.compile(r, re.I | re.S), w) for i, s, r, w in RULES]
BLOB = re.compile(r"['\"][A-Za-z0-9+/=]{2500,}['\"]")
HEXESC = re.compile(r"(?:\\x[0-9a-fA-F]{2}){60,}")
HT_RX = [
    ("ht-redirect-bot", "high", re.compile(r"RewriteCond\s+%\{HTTP_(?:USER_AGENT|REFERER)\}[^\n]*(?:google|bing|yahoo|yandex|facebook)[\s\S]{0,300}RewriteRule[^\n]*https?://", re.I),
     ".htaccess search engine theke asha lok-ke onno site-e pathay"),
    ("ht-prepend", "critical", re.compile(r"(?:php_value|php_admin_value)\s+auto_(?:prepend|append)_file", re.I), ".htaccess proti page-e lukano PHP jure dey"),
    ("ht-handler", "high", re.compile(r"AddHandler[^\n]*(?:php|x-httpd)[^\n]*\.(?:jpg|png|gif|txt|ico)", re.I), "chobi file-ke PHP hishebe chalay"),
]
CORE_NAMES = {"wp-config.php", "wp-load.php", "wp-settings.php", "wp-blog-header.php", "index.php", "xmlrpc.php", "wp-login.php"}


def h(path):
    d = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            d.update(chunk)
    return d.hexdigest()


def snippet(txt, m, n=160):
    a = max(0, m.start() - 40)
    return re.sub(r"\s+", " ", txt[a:a + n])


def _runnable_inside(d, limit=400):
    n = 0
    for dp, _, fns in os.walk(d):
        for fn in fns:
            n += 1
            if n > limit:
                return False
            if fn.lower().endswith(PHP_EXT):
                return True
            try:
                with open(os.path.join(dp, fn), "rb") as fh:
                    if fh.read(4) == b"\x7fELF":
                        return True
            except OSError:
                pass
    return False


def scan(roots, extra_iocs=(), days=7):
    findings, stats = [], {"files": 0, "php": 0, "dirs": 0, "seconds": 0}
    t0, now = time.time(), time.time()
    ioc_rx = [re.compile(re.escape(x), re.I) for x in extra_iocs if x.strip()]
    seen = set()

    byp = {}
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}

    def add(sev, rule, path, why, extra=None):
        key = (rule, path)
        if key in seen:
            return
        seen.add(key)
        old = byp.get(path)
        if old is not None:                       # one line per file: keep the worst reason, remember the others
            if rank[sev] < rank[old["severity"]]:
                old.setdefault("also", []).insert(0, old["rule"])
                old.update({"severity": sev, "rule": rule, "why": why, **(extra or {})})
            else:
                old.setdefault("also", []).append(rule)
            return
        f = {"severity": sev, "rule": rule, "path": path, "why": why}
        byp[path] = f
        try:
            st = os.lstat(path)
            f.update({"size": st.st_size, "mtime": int(st.st_mtime), "mode": oct(st.st_mode & 0o777)})
        except OSError:
            pass
        if extra:
            f.update(extra)
        findings.append(f)

    for root in roots:
        root = os.path.abspath(os.path.expanduser(root))
        if not os.path.isdir(root):
            continue
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if d not in SKIP_DIRS]
            stats["dirs"] += 1
            rel = os.path.relpath(dp, root)
            parts = [] if rel == "." else rel.replace("\\", "/").split("/")
            in_uploads = "uploads" in parts and "wp-content" in parts
            for d in dns:
                full = os.path.join(dp, d)
                web = any(p in WEB for p in parts) or os.path.basename(root) in WEB
                if re.match(r"^\.(?:systemd|dbus|X11|ICE|kworker|sshd|cron)[\w.-]*$|^\.{2,}|^\s|^\.\s", d):
                    add("high", "hidden-dir", full, "odbhut lukano folder (bot / backdoor lukay)")
                elif web and d.startswith(".") and d not in (".well-known", ".git", ".github", ".vscode", ".idea", ".tmb", ".quarantine") and _runnable_inside(full):
                    add("medium", "hidden-dir", full, "web folder-er bhitore lukano folder-e PHP / program")
                try:
                    if stat.S_IMODE(os.lstat(full).st_mode) == 0o777:
                        add("medium", "perm-777-dir", full, "folder-e 777 permission (je keu lekhte pare)")
                except OSError:
                    pass
            for fn in fns:
                full = os.path.join(dp, fn)
                stats["files"] += 1
                try:
                    st = os.lstat(full)
                except OSError:
                    continue
                if stat.S_ISLNK(st.st_mode):
                    continue
                low = fn.lower()
                is_php = low.endswith(PHP_EXT) or low.endswith((".ico.php", ".png.php"))
                mode = stat.S_IMODE(st.st_mode)
                if mode == 0o777 and (is_php or low.endswith((".htaccess", ".sh"))):
                    add("high", "perm-777", full, "PHP / script file-e 777 permission")
                if st.st_size >= 4:
                    try:
                        with open(full, "rb") as fh:
                            head = fh.read(4)
                        if head == b"\x7fELF" and (any(p in WEB for p in parts) or "public_html" in full or "/tmp" in full or ".systemd" in full):
                            add("critical", "elf-binary", full, "web folder-e Linux program (bot / miner)")
                    except OSError:
                        pass
                if low == ".htaccess" and st.st_size < MAX_READ:
                    try:
                        txt = open(full, encoding="utf-8", errors="ignore").read()
                    except OSError:
                        txt = ""
                    for rid, sev, rx, why in HT_RX:
                        m = rx.search(txt)
                        if m:
                            add(sev, rid, full, why, {"snippet": snippet(txt, m)})
                    if in_uploads and re.search(r"php|AddHandler|SetHandler", txt, re.I) and not re.search(r"deny from all|Require all denied|php_flag engine off", txt, re.I):
                        add("high", "ht-uploads", full, "uploads-er .htaccess PHP chalate dey")
                    continue
                if not is_php:
                    if low.endswith((".js",)) and st.st_size < MAX_READ and ("wp-includes" in parts or "wp-content" in parts):
                        try:
                            txt = open(full, encoding="utf-8", errors="ignore").read()
                        except OSError:
                            continue
                        m = re.search(r"String\.fromCharCode\((?:\d{2,3},\s*){40,}|document\.write\(unescape\(|eval\(function\(p,a,c,k,e,|hacklink|62\.60\.131\.169", txt, re.I)
                        if m and "jquery" not in low:
                            add("high", "js-inject", full, "JS file-e lukano script (redirect / spam inject)", {"snippet": snippet(txt, m)})
                    continue
                stats["php"] += 1
                if in_uploads:
                    add("high", "php-in-uploads", full, "uploads folder-e PHP file — WordPress kokhono rakhe na")
                if low == "wp-config.php" and parts and (parts[-1] in (".well-known", "wp-content", "uploads", "plugins", "themes") or ".well-known" in parts):
                    add("critical", "fake-wp-config", full, "bhul jaygay wp-config.php (backdoor database connection)")
                if re.match(r"^[a-z0-9]{6,12}\.php$", low) and not parts and low not in CORE_NAMES:
                    add("medium", "random-name", full, "root-e random naam-er PHP file")
                if st.st_size > MAX_READ:
                    continue
                try:
                    txt = open(full, encoding="utf-8", errors="ignore").read()
                except OSError:
                    continue
                hits = []
                for rid, sev, rx, why in RX:
                    m = rx.search(txt)
                    if m:
                        hits.append((rid, sev, why, snippet(txt, m)))
                for rx in ioc_rx:
                    m = rx.search(txt)
                    if m:
                        hits.append(("ioc", "critical", f"tomar IOC list-er sathe mile: {rx.pattern[:40]}", snippet(txt, m)))
                b, x = BLOB.search(txt), HEXESC.search(txt)
                if (b or x) and not hits:
                    hits.append(("encoded-blob", "medium", "onek lomba encoded lekha (lukano code hote pare)", snippet(txt, b or x, 100)))
                if low == "wp-config.php":
                    mh = re.search(r"define\s*\(\s*['\"]DB_HOST['\"]\s*,\s*['\"]([^'\"]+)['\"]", txt)
                    if mh and not re.match(r"^(localhost|127\.0\.0\.1|::1|localhost:\d+|/.*\.sock)$", mh.group(1).strip(), re.I):
                        hits.append(("external-db", "high", f"database bairer server-e ({mh.group(1)[:60]}) — nijer na hole backdoor", ""))
                if "mu-plugins" in parts and re.search(r"https?://", txt) and re.search(r"\b(?:eval|base64_decode|wp_remote_get|file_get_contents|curl_init)\b", txt):
                    hits.append(("mu-remote", "high", "mu-plugins-e bairer URL theke kichu ane (hacklink loader-er moto)", ""))
                order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
                hits.sort(key=lambda x: order[x[1]])
                if hits:
                    rid, sev, why, snip = hits[0]
                    add(sev, rid, full, why, {"snippet": snip, "also": [x[0] for x in hits[1:]][:6], "sha256": h(full)})
                elif now - st.st_mtime < days * 86400 and ((fn in CORE_NAMES and fn != "wp-config.php") or "wp-includes" in parts or "wp-admin" in parts):
                    add("low", "recent-core", full, f"WordPress core file shesh {days} din-e bodleche")
    for f in findings:                        # fingerprint every serious file (to match it later / share with the host)
        if f["severity"] in ("critical", "high") and "sha256" not in f and os.path.isfile(f["path"]):
            try:
                f["sha256"] = h(f["path"])
            except OSError:
                pass
    recent = [f for f in findings if f["rule"] == "recent-core"]
    if len(recent) > 15:                      # a WordPress update touches hundreds of core files at once: one line, not 800
        findings = [f for f in findings if f["rule"] != "recent-core"]
        findings.append({"severity": "low", "rule": "recent-core", "path": os.path.commonpath([f["path"] for f in recent]),
                         "why": f"{len(recent)} ta WordPress core file shesh {days} din-e bodleche (shombhoboto update; checksum check-e nishchit hobe)"})
    stats["seconds"] = round(time.time() - t0, 1)
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings.sort(key=lambda f: (order.get(f["severity"], 9), f["path"]))
    return {"roots": [os.path.abspath(os.path.expanduser(r)) for r in roots], "findings": findings[:800], "stats": stats,
            "truncated": len(findings) > 800}


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "-"]
    iocs = []
    if args and args[0].startswith("--iocs="):
        iocs = [x for x in args[0][7:].split("|") if x]
        args = args[1:]
    print(json.dumps(scan(args or ["."], iocs)))
