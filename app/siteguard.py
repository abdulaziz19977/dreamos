"""Site Guard — finds and removes malware, webshells, hacklink / SEO spam and bot downloaders on your websites (cPanel or any
Linux hosting with SSH), and watches them every day.

  siteguard key                          SSH key for cPanel → SSH Access → Import Key → Authorize (no password ever)
  siteguard add <naam> user@host[:port] [url]   e.g. `siteguard add shopnow almasud1@shopnowbd.net:22 https://shopnowbd.net`
  siteguard scan <naam|all>              read-only: files + WordPress + database + cron + processes + how Google sees the site
  siteguard clean <naam>                 backup → quarantine (never delete) / reinstall core & plugins → site check → re-scan
  siteguard restore <naam> [time]        put quarantined files back
  siteguard local <folder>               scan a downloaded backup / local copy
Safety: scan only reads. Cleaning needs your approval each time, moves files to ~/dreamos-quarantine/<time>/ (restorable), exports
the database first, and if the site breaks after a move it restores that batch by itself. Root-level problems (other accounts, .cagefs,
firewall) are written as a ready support ticket for your host."""
import json
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

from . import db

SCAN_SRC = Path(__file__).with_name("siteguard_scan.py")
NAME_RX = re.compile(r"^[a-z0-9][a-z0-9\-]{0,30}$")
SPAM_SQL = ("casino|slot gacor|situs slot|judi|togel|viagra|cialis|replica watch|bahis|deneme bonusu|hacklink|"
            "<script|display: ?none[^>]*><a |position: ?absolute; ?left: ?-")
REMOVE_RULES = {"php-in-uploads", "fake-wp-config", "elf-binary", "hidden-dir", "random-name", "shell-marker", "eval-input",
                "c2-ioc", "downloader", "ioc", "js-inject", "ht-uploads"}
CORE_DIRS = ("wp-admin", "wp-includes")
CORE_ROOT = {"index.php", "wp-load.php", "wp-settings.php", "wp-blog-header.php", "wp-login.php", "xmlrpc.php", "wp-cron.php",
             "wp-signup.php", "wp-activate.php", "wp-comments-post.php", "wp-links-opml.php", "wp-mail.php", "wp-trackback.php"}
SEV_ICON = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}


# ------------------------------------------------------------------ config
def _dir():
    d = db.DATA / "siteguard"
    d.mkdir(parents=True, exist_ok=True)
    return d


def sites():
    try:
        return json.loads(db.get_setting("siteguard_sites") or "[]")
    except Exception:
        return []


def _save_sites(ss):
    db.set_setting("siteguard_sites", json.dumps(ss))


def get_site(name):
    return next((s for s in sites() if s["name"] == (name or "").lower()), None)


def add_site(name, target, url="", roots=None):
    name = (name or "").lower().strip()
    if not NAME_RX.match(name):
        return "Naam choto english-e dao (a-z, 0-9, -), jemon `shopnow`"
    m = re.match(r"^([a-zA-Z0-9_.\-]+)@([a-zA-Z0-9.\-]+)(?::(\d{1,5}))?$", target or "")
    if not m:
        return "Server dao ei bhabe: `user@host` ba `user@host:port` (cPanel username @ domain ba server IP)"
    url = url.strip()
    if url and not re.match(r"^https?://[\w.\-]+", url):
        url = "https://" + url.lstrip("/")
    ss = [s for s in sites() if s["name"] != name]
    ss.append({"name": name, "user": m.group(1), "host": m.group(2), "port": int(m.group(3) or 22), "urls": [url] if url else [],
               "roots": roots or [], "added": int(time.time())})
    _save_sites(ss)
    return (f"✅ Site Guard-e '{name}' jog holo ({m.group(1)}@{m.group(2)}:{int(m.group(3) or 22)}).\n"
            f"Ekhon: `siteguard key` dekhe key ta cPanel-e authorize koro, tarpor `siteguard scan {name}`")


def remove_site(name):
    _save_sites([s for s in sites() if s["name"] != name])


def key_path():
    return _dir() / "id_ed25519"


def ensure_key():
    """-> public key text (creates an ed25519 key pair on this PC the first time; the private key never leaves this PC)."""
    k = key_path()
    if not k.exists():
        subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C", "dreamos-siteguard", "-f", str(k)], capture_output=True, timeout=30)
        try:
            k.chmod(0o600)
        except Exception:
            pass
    pub = k.with_suffix(".pub")
    return pub.read_text().strip() if pub.exists() else ""


def key_help():
    pub = ensure_key()
    if not pub:
        return "SSH key banate parlam na (ssh-keygen nai). Linux: `sudo apt install openssh-client`, Windows-e OpenSSH Client feature chalu koro."
    return ("🔑 Site Guard-er SSH key (password lage na, private key shudhu ei PC-te thake):\n\n" + pub + "\n\n"
            "cPanel-e: Security → SSH Access → Manage SSH Keys → Import Key → naam `dreamos`, upore-r public key paste → Import → "
            "tarpor list-e 'Authorize' chapo. (SSH Access na thakle host-ke bolo shell access chalu korte.)\n"
            "Hostinger: hPanel → Advanced → SSH Access → SSH keys → Add.\n"
            "Tarpor: `siteguard scan <naam>`")


# ------------------------------------------------------------------ transports
class Local:
    """A folder on this PC (downloaded backup) — also used by tests."""
    def __init__(self, root):
        self.root, self.name = str(Path(root).expanduser()), "local"

    def sh(self, script, timeout=300):
        try:
            r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=timeout, errors="replace")
            return r.returncode, (r.stdout or "") + (r.stderr or "")
        except subprocess.TimeoutExpired:
            return 124, "timeout"

    def scan(self, roots, iocs=()):
        from . import siteguard_scan
        return siteguard_scan.scan(roots or [self.root], iocs)

    def home(self):
        return self.root


class SSH:
    def __init__(self, site):
        self.s, self.name = site, site["name"]

    def _cmd(self, remote):
        return ["ssh", "-i", str(key_path()), "-p", str(self.s["port"]), "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
                "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=30", "-o", "LogLevel=ERROR",
                f"{self.s['user']}@{self.s['host']}", remote]

    def sh(self, script, timeout=300):
        try:
            r = subprocess.run(self._cmd("bash -lc " + shlex.quote(script)), capture_output=True, text=True, timeout=timeout, errors="replace")
            return r.returncode, (r.stdout or "") + (r.stderr or "")
        except subprocess.TimeoutExpired:
            return 124, "timeout"
        except FileNotFoundError:
            return 127, "ssh program nai ei PC-te"

    def scan(self, roots, iocs=()):
        src = SCAN_SRC.read_text(encoding="utf-8")
        args = (["--iocs=" + "|".join(iocs)] if iocs else []) + [r or "~" for r in (roots or ["~"])]
        py = ("for p in python3 /usr/bin/python3 /opt/alt/python3*/bin/python3 /usr/local/bin/python3 python; do "
              "command -v $p >/dev/null 2>&1 && exec $p - " + " ".join(shlex.quote(a) for a in args) + "; done; echo NO_PYTHON >&2; exit 127")
        try:
            r = subprocess.run(self._cmd("bash -lc " + shlex.quote(py)), input=src, capture_output=True, text=True, timeout=1800, errors="replace")
        except subprocess.TimeoutExpired:
            raise RuntimeError("scan 30 minute-eo shesh hoy ni")
        if r.returncode != 0:
            raise RuntimeError(_ssh_error(r.stderr or r.stdout))
        return json.loads(r.stdout[r.stdout.index("{"):])

    def home(self):
        c, o = self.sh("echo HOME=$HOME", 30)
        m = re.search(r"^HOME=(/\S*)$", o, re.M)
        if not m:
            raise RuntimeError(_ssh_error(o))
        return m.group(1)


def _ssh_error(err):
    e = (err or "")[-400:]
    if "Permission denied" in e:
        return "SSH login hoy ni — key ta cPanel-e Import + Authorize korecho? (`siteguard key`)"
    if "Could not resolve" in e or "Name or service" in e:
        return "host khuje pai ni — domain / IP thik ache?"
    if "timed out" in e or "Connection refused" in e:
        return "server-e SSH port khola nai / bhul port (cPanel-e SSH Access chalu kina dekho)"
    if "NO_PYTHON" in e:
        return "server-e python3 nai — host-ke bolo, ba backup namiye `siteguard local <folder>`"
    return e or "SSH-e shomossa"


def transport(site_or_folder):
    if isinstance(site_or_folder, dict):
        return SSH(site_or_folder)
    return Local(site_or_folder)


# ------------------------------------------------------------------ WordPress / cron / process checks
def wp_roots(findings_roots, t):
    """Folders that hold a wp-config.php (max depth 4 under the scan roots)."""
    script = "for r in " + " ".join(shlex.quote(r) for r in findings_roots) + "; do find \"$r\" -maxdepth 4 -name wp-config.php " \
             "-not -path '*/.well-known/*' -not -path '*/wp-content/*' -not -path '*/dreamos-quarantine/*' 2>/dev/null; done | head -20"
    c, o = t.sh(script, 120)
    return sorted({str(Path(x.strip()).parent) for x in o.splitlines() if x.strip().endswith("wp-config.php")})


def wp_check_script(root):
    q = shlex.quote(root)
    sk = "--skip-plugins --skip-themes"
    return f"""cd {q} || exit 0
if command -v wp >/dev/null 2>&1; then
 P=$(wp db prefix {sk} 2>/dev/null)
 echo "##VERSION"; wp core version {sk} 2>&1 | tail -1
 echo "##CORE"; wp core verify-checksums {sk} 2>&1 | tail -60
 echo "##PLUGINS"; wp plugin verify-checksums --all --format=csv {sk} 2>&1 | tail -80
 echo "##PLUGINLIST"; wp plugin list --fields=name,version,status --format=csv {sk} 2>&1 | head -80
 echo "##ADMINS"; wp user list --role=administrator --fields=ID,user_login,user_registered --format=csv {sk} 2>&1 | head -30
 echo "##URL"; wp option get siteurl {sk} 2>&1 | tail -1; wp option get home {sk} 2>&1 | tail -1
 echo "##SPAM"; wp db query "SELECT ID,post_status,post_type,LEFT(post_title,70) FROM ${{P}}posts WHERE post_status IN ('publish','draft','private') AND post_content REGEXP '{SPAM_SQL}' LIMIT 40" --skip-column-names {sk} 2>&1 | head -45
 echo "##OPTSPAM"; wp db query "SELECT option_name FROM ${{P}}options WHERE (option_value LIKE '%<script%' OR option_value LIKE '%eval(%' OR option_value LIKE '%base64_decode%') AND option_name NOT LIKE '%transient%' LIMIT 25" --skip-column-names {sk} 2>&1 | head -30
else echo "##NOWP"; fi
"""


ACCOUNT_SCRIPT = r"""echo "##CRON"; crontab -l 2>&1 | head -60
echo "##PROC"; ps -u "$(id -u)" -o pid=,etime=,args= 2>/dev/null | grep -Ei 'bot_linux|xmrig|kinsing|kdevtmpfsi|\.systemd|/tmp/|wget +http|curl +http|perl -e|python -c|base64 -d|nc -e' | grep -v grep | head -20
echo "##HOME"; echo $HOME
"""


def _sections(out):
    sec, cur = {}, None
    for line in out.splitlines():
        m = re.match(r"^##([A-Z]+)\s*$", line.strip())
        if m:
            cur = m.group(1)
            sec[cur] = []
        elif cur:
            sec[cur].append(line.rstrip())
    return sec


def parse_wp(root, out, site_url=""):
    s, f, info = _sections(out), [], {"root": root}
    if "NOWP" in s:
        info["wpcli"] = False
        return f, info
    info["wpcli"] = True
    info["version"] = (s.get("VERSION") or [""])[-1].strip()
    for line in s.get("CORE", []):
        m = re.search(r"File doesn't verify against checksum:\s*(\S+)|File should not exist:\s*(\S+)", line)
        if m:
            p = m.group(1) or m.group(2)
            bad = "should not exist" in line
            f.append({"severity": "critical" if bad and p.endswith(".php") else "high", "rule": "core-extra" if bad else "core-modified",
                      "path": f"{root}/{p}", "why": "WordPress core-e baire-r file" if bad else "WordPress core file bodlano hoyeche"})
    plist = {}
    for line in s.get("PLUGINLIST", [])[1:]:
        parts = line.split(",")
        if len(parts) >= 2:
            plist[parts[0]] = parts[1]
    info["plugins"] = plist
    for line in s.get("PLUGINS", [])[1:]:
        parts = [x.strip('"') for x in line.split(",")]
        if len(parts) >= 3 and re.search(r"checksum|added|should not exist", parts[2], re.I):
            f.append({"severity": "high", "rule": "plugin-modified", "path": f"{root}/wp-content/plugins/{parts[0]}/{parts[1]}",
                      "why": f"plugin '{parts[0]}' er file official copy-r sathe mile na ({parts[2][:60]})", "plugin": parts[0]})
    admins = []
    for line in s.get("ADMINS", [])[1:]:
        parts = line.split(",")
        if len(parts) >= 3:
            admins.append({"id": parts[0], "login": parts[1], "registered": parts[2]})
            try:
                if time.time() - time.mktime(time.strptime(parts[2][:10], "%Y-%m-%d")) < 30 * 86400:
                    f.append({"severity": "medium", "rule": "new-admin", "path": f"{root} (user #{parts[0]} {parts[1]})",
                              "why": "shesh 30 din-e notun administrator — tumi banao ni hole hacker-er"})
            except Exception:
                pass
    info["admins"] = admins
    urls = [x.strip() for x in s.get("URL", []) if x.strip().startswith("http")]
    info["urls"] = urls
    if site_url and urls:
        dom = re.sub(r"^https?://(www\.)?", "", site_url).split("/")[0].lower()
        for u in urls:
            if dom and dom not in u.lower():
                f.append({"severity": "critical", "rule": "siteurl-hijack", "path": f"{root} ({u})", "why": "site-er address onno domain-e bodle deoa"})
    spam = [x for x in s.get("SPAM", []) if re.match(r"^\d+\t", x)]
    if spam:
        f.append({"severity": "high", "rule": "db-spam", "path": f"{root} (database)", "why": f"{len(spam)} ta post/page-e spam link ba script",
                  "items": spam[:20]})
    opt = [x.strip() for x in s.get("OPTSPAM", []) if x.strip() and not x.startswith("Error")]
    if opt:
        f.append({"severity": "medium", "rule": "db-option-script", "path": f"{root} (options)", "why": "settings-e script / eval: " + ", ".join(opt[:8]),
                  "items": opt[:25]})
    return f, info


def parse_account(out):
    s, f = _sections(out), []
    for line in s.get("CRON", []):
        if re.search(r"wget\s+.*https?://|curl\s+.*https?://|base64|/tmp/|\.systemd|bot_linux|\d{1,3}(\.\d{1,3}){3}|python\s+-c|perl\s+-e", line, re.I) and not line.startswith("#"):
            f.append({"severity": "critical", "rule": "cron-malware", "path": "crontab", "why": "cron job internet theke kichu namiye chalay", "line": line[:300]})
    for line in s.get("PROC", []):
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit():
            f.append({"severity": "critical", "rule": "bad-process", "path": f"process {parts[0]}", "why": "shondehojonok process cholche", "pid": int(parts[0]),
                      "line": parts[2][:200]})
    home = (s.get("HOME") or [""])[-1].strip()
    return f, home


# ------------------------------------------------------------------ how visitors and Google see the site
def outside_check(url):
    import httpx
    out = {"url": url, "findings": []}
    hdr_user = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
    hdr_bot = {"User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"}
    hdr_ref = {**hdr_user, "Referer": "https://www.google.com/"}
    res = {}
    for k, hd in (("user", hdr_user), ("bot", hdr_bot), ("google_ref", hdr_ref)):
        try:
            r = httpx.get(url, headers=hd, follow_redirects=True, timeout=25)
            res[k] = {"status": r.status_code, "final": str(r.url), "body": r.text[:400000]}
        except Exception as ex:
            res[k] = {"status": 0, "final": "", "body": "", "error": type(ex).__name__}
    out["status"] = res["user"]["status"]
    dom = re.sub(r"^https?://(www\.)?", "", url).split("/")[0].lower()
    for k in ("bot", "google_ref"):
        fin = res[k]["final"].lower()
        if fin and dom not in fin:
            out["findings"].append({"severity": "critical", "rule": "redirect-" + k, "path": url,
                                    "why": ("Google bot-ke" if k == "bot" else "Google theke asha visitor-ke") + f" onno site-e pathay: {res[k]['final'][:100]}"})
    spam_rx = re.compile(r"slot\s*gacor|situs\s*slot|judi|togel|casino|viagra|cialis|bahis|deneme bonusu|hacklink", re.I)
    for k in ("user", "bot"):
        m = spam_rx.search(res[k]["body"])
        if m and not spam_rx.search(dom):
            out["findings"].append({"severity": "high", "rule": "spam-" + k, "path": url,
                                    "why": ("Google bot-er page-e" if k == "bot" else "page-e") + f" spam lekha: '{m.group(0)}'"})
    if res["bot"]["body"] and res["user"]["body"]:
        bl, ul = len(res["bot"]["body"]), len(res["user"]["body"])
        bot_links = set(re.findall(r'href=["\'](https?://[^"\']+)', res["bot"]["body"]))
        usr_links = set(re.findall(r'href=["\'](https?://[^"\']+)', res["user"]["body"]))
        extra = [u for u in bot_links - usr_links if dom not in u.lower()]
        if len(extra) >= 3:
            out["findings"].append({"severity": "high", "rule": "cloaking", "path": url, "why": f"Google bot shudhu dekhe emon {len(extra)} ta bairer link (hacklink)",
                                    "items": extra[:10]})
        elif abs(bl - ul) > max(20000, ul * 0.5):
            out["findings"].append({"severity": "medium", "rule": "cloaking-size", "path": url, "why": "Google bot ar manush alada page pay"})
    hidden = re.findall(r'<(?:div|span|p)[^>]+style=["\'][^"\']*(?:display:\s*none|left:\s*-\d{3,}px|font-size:\s*0)[^"\']*["\'][^>]*>\s*(?:<[^>]+>\s*)*<a\s+href=["\'](https?://[^"\']+)', res["user"]["body"], re.I)
    hidden = [h for h in hidden if dom not in h.lower()]
    if hidden:
        out["findings"].append({"severity": "high", "rule": "hidden-links", "path": url, "why": f"{len(hidden)} ta lukano bairer link", "items": hidden[:10]})
    scripts = set(re.findall(r'<script[^>]+src=["\'](?:https?:)?//([^/"\']+)', res["user"]["body"], re.I))
    bad = [s for s in scripts if re.search(r"\d{1,3}(\.\d{1,3}){3}|\.(?:tk|ml|ga|cf|gq|top|xyz|click|work)$", s)]
    if bad:
        out["findings"].append({"severity": "high", "rule": "bad-script", "path": url, "why": "shondehojonok jaygar script: " + ", ".join(bad[:5])})
    if res["user"]["status"] >= 500 or res["user"]["status"] == 0:
        out["findings"].append({"severity": "high", "rule": "site-down", "path": url, "why": f"site khule na ({res['user']['status'] or res['user'].get('error')})"})
    return out


# ------------------------------------------------------------------ scan
def _iocs():
    f = _dir() / "iocs.txt"
    return [x.strip() for x in f.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")] if f.is_file() else []


def scan_site(ctx, site, t=None):
    """Full read-only scan. -> report dict (also saved as the site's last scan)."""
    t = t or transport(site)
    home = t.home()
    roots = site.get("roots") or [home]
    ctx.log(f"🔍 {site['name']}: file scan ({', '.join(roots)})")
    rep = t.scan(roots, _iocs())
    findings = rep["findings"]
    ctx.log(f"🔍 {site['name']}: WordPress, database, cron, process check")
    if isinstance(t, SSH):                     # cron + processes belong to the server account, not to this PC
        c, out = t.sh(ACCOUNT_SCRIPT, 120)
        af, h2 = parse_account(out)
        findings += af
    wps = []
    for r in wp_roots(roots, t):
        c, out = t.sh(wp_check_script(r), 600)
        wf, info = parse_wp(r, out, (site.get("urls") or [""])[0])
        findings += wf
        wps.append(info)
    outs = []
    for u in site.get("urls") or []:
        ctx.log(f"🌐 {u}: manush ar Google bot hishebe khule dekhchhi")
        o = outside_check(u)
        findings += o["findings"]
        outs.append({"url": u, "status": o["status"]})
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings.sort(key=lambda f: (order.get(f["severity"], 9), f["path"]))
    for i, f in enumerate(findings, 1):
        f["n"] = i
        f["action"] = plan_action(f)
    res = {"site": site["name"], "ts": int(time.time()), "home": home, "roots": roots, "findings": findings, "stats": rep.get("stats", {}),
           "wp": wps, "outside": outs}
    prev = last(site["name"])
    res["new"] = sorted({(f["rule"], f["path"]) for f in findings if f["severity"] in ("critical", "high")} -
                        {(f["rule"], f["path"]) for f in (prev or {}).get("findings", []) if f["severity"] in ("critical", "high")})
    (_dir() / f"{site['name']}-last.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return res


def last(name):
    f = _dir() / f"{name}-last.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
    except Exception:
        return None


def plan_action(f):
    """What cleaning would do with this finding: quarantine | core | plugin | chmod | cron | kill | manual | none."""
    r, p = f["rule"], f["path"]
    parts = p.replace("\\", "/").split("/")
    if r in ("core-modified", "core-extra"):
        return "core" if r == "core-modified" else "quarantine"
    if r == "plugin-modified":
        return "plugin"
    if r in ("perm-777", "perm-777-dir") and f["severity"] != "critical":
        return "chmod"
    if r == "cron-malware":
        return "cron"
    if r == "ht-prepend":
        return "htfix"                                    # remove only the bad lines; the file also holds your permalink rules
    if r in ("ht-redirect-bot", "ht-handler"):
        return "manual"
    if r == "bad-process":
        return "kill"
    if r in ("db-spam", "db-option-script", "siteurl-hijack", "new-admin", "external-db", "cloaking", "cloaking-size", "hidden-links",
             "spam-user", "spam-bot", "redirect-bot", "redirect-google_ref", "bad-script", "site-down", "recent-core", "encoded-blob", "goto-obf"):
        return "manual"
    if f["severity"] not in ("critical", "high"):
        return "none"
    name = parts[-1]
    if name == "wp-config.php" and r != "fake-wp-config":
        return "manual"                                   # the real config holds your DB password: never moved
    if any(d in parts for d in CORE_DIRS) or (name in CORE_ROOT and "wp-content" not in parts):
        return "core"
    if "plugins" in parts and "wp-content" in parts and r not in REMOVE_RULES:
        return "plugin"
    if "themes" in parts and "wp-content" in parts and r not in REMOVE_RULES and name in ("functions.php", "header.php", "footer.php", "index.php", "style.css"):
        return "manual"                                   # injected into a real theme file: reinstall the theme from its original zip
    return "quarantine"


def render(res, limit=25):
    fs = res["findings"]
    cnt = {k: sum(1 for f in fs if f["severity"] == k) for k in ("critical", "high", "medium", "low")}
    st = res.get("stats", {})
    head = (f"🛡 Site Guard — {res['site']}: " + ("✅ kono boro shomossa pai ni" if not cnt["critical"] and not cnt["high"] else
            f"🔴 {cnt['critical']} critical · 🟠 {cnt['high']} high") + f" · 🟡 {cnt['medium']} medium")
    L = [head, f"{st.get('files', 0)} file ({st.get('php', 0)} PHP) {st.get('seconds', 0)} sec-e dekhechi"
         + (f" · WordPress: {', '.join((w.get('root', '').split('/')[-1] or '/') + (' ' + w['version'] if w.get('version') else '') for w in res.get('wp', []))}" if res.get("wp") else "")]
    if any(not w.get("wpcli", True) for w in res.get("wp", [])):
        L.append("ℹ️ Server-e wp-cli nai — core/plugin checksum ar database check hoy ni (cPanel-e onek shomoy thake; na thakle host-ke bolo)")
    for o in res.get("outside", []):
        L.append(f"🌐 {o['url']} → {o['status']}")
    if res.get("new"):
        L.append(f"🆕 Ager scan-er por notun {len(res['new'])} ta shomossa")
    act = {"htfix": "kharap line muchbo", "quarantine": "quarantine korbo", "core": "WordPress core reinstall", "plugin": "plugin reinstall", "chmod": "permission thik",
           "cron": "cron muchbo", "kill": "process bondho", "manual": "tumi dekho", "none": ""}
    for f in fs[:limit]:
        extra = f" — `{f['snippet'][:90]}`" if f.get("snippet") else (f" — {f['line'][:90]}" if f.get("line") else "")
        L.append(f"{f['n']}. {SEV_ICON.get(f['severity'], '')} {f['path']}\n    {f['why']}{extra}" + (f"  → {act[f['action']]}" if act.get(f["action"]) else ""))
    if len(fs) > limit:
        L.append(f"… aro {len(fs) - limit} ta (puro list: Control center → Site Guard)")
    if cnt["critical"] or cnt["high"]:
        L.append(f"\nThik korte: `siteguard clean {res['site']}` (age backup nibe, file muchhe na — quarantine-e rakhe, tumi approve korle)")
    return "\n".join(L)


# ------------------------------------------------------------------ clean
def _pick(ans, fs):
    a = (ans or "").strip().lower()
    if re.match(r"^(na|no|stop|thak|না)\b", a) or not a:
        return []
    if a in ("all", "shob", "sob", "ha", "haa", "yes", "ok", "হ্যাঁ"):
        return [f for f in fs if f["action"] not in ("manual", "none") and f["severity"] in ("critical", "high")]
    nums = {int(x) for x in re.findall(r"\d+", a)}
    for lo, hi in re.findall(r"(\d+)\s*-\s*(\d+)", a):
        nums |= set(range(int(lo), int(hi) + 1))
    return [f for f in fs if f["n"] in nums and f["action"] not in ("manual", "none")]


def clean(ctx, site, t=None, answer=None):
    t = t or transport(site)
    res = last(site["name"])
    if not res or time.time() - res["ts"] > 6 * 3600:
        res = scan_site(ctx, site, t)
    fs = res["findings"]
    doable = [f for f in fs if f["action"] not in ("manual", "none")]
    if not doable:
        return render(res) + "\n\nNijer theke thik korar moto kichu nai" + (" — 'tumi dekho' gulo niche bujhiye dilam." if fs else ".") + _manual_help(fs)
    if answer is None:
        answer = ctx.ask_input(render(res, 40) + "\n\nKon gulo thik korbo? `all` = shob critical + high (manual chara), ba number likho (jemon `1,2,5-8`), "
                               "`na` = kichu na.", "all")
    pick = _pick(answer, fs)
    if not pick:
        return "Kichu bodlai ni."
    summary = "\n".join(f"• {f['n']}. {f['path']} → {f['action']}" for f in pick[:30])
    if not ctx.need("site.clean", site["name"], f"'{site['name']}' server-e {len(pick)} ta jinish thik korte (age backup + quarantine, restore kora jabe):\n{summary}"):
        return "DENIED"
    ts = time.strftime("%Y%m%d-%H%M%S")
    home = res.get("home") or t.home()
    qdir = f"{home}/dreamos-quarantine/{ts}"
    log, failed, manifest = [], [], []
    t.sh(f"mkdir -p {shlex.quote(qdir)} && chmod 700 {shlex.quote(home + '/dreamos-quarantine')}", 60)
    wroots = sorted({w["root"] for w in res.get("wp", []) if w.get("wpcli")})
    for r in wroots:                                         # 1) database backup first
        c, o = t.sh(f"cd {shlex.quote(r)} && wp db export {shlex.quote(qdir + '/db-' + Path(r).name + '.sql')} --skip-plugins --skip-themes 2>&1 | tail -2", 900)
        log.append(f"💾 database backup ({Path(r).name}): {'ok' if c == 0 else o.strip()[-120:]}")
    before = {u: outside_status(u) for u in site.get("urls") or []}
    # 2) quarantine whole-file malware (moved, not deleted)
    moved_dirs = []
    for f in sorted([x for x in pick if x["action"] == "quarantine"], key=lambda x: len(x["path"])):
        src = f["path"]
        if any(src.startswith(d + "/") for d in moved_dirs):
            continue                                       # already went with its folder
        if f["rule"] == "hidden-dir":
            moved_dirs.append(src)
        dst = qdir + "/files" + (src if src.startswith("/") else "/" + src)
        c, o = t.sh(f"mkdir -p {shlex.quote(str(Path(dst).parent))} && mv -f -- {shlex.quote(src)} {shlex.quote(dst)}", 60)
        if c == 0:
            manifest.append({"src": src, "dst": dst, "rule": f["rule"]})
        else:
            failed.append({"path": src, "error": o.strip()[-150:]})
    for f in [x for x in pick if x["action"] == "htfix"]:
        p = f["path"]
        bak = qdir + "/files" + (p if p.startswith("/") else "/" + p)
        c, o = t.sh(f"mkdir -p {shlex.quote(str(Path(bak).parent))} && cp -p -- {shlex.quote(p)} {shlex.quote(bak)} && "
                    f"sed -i -E '/(php_value|php_admin_value)[[:space:]]+auto_(prepend|append)_file/d' -- {shlex.quote(p)}", 60)
        if c == 0:
            manifest.append({"src": p, "dst": bak, "rule": f["rule"], "copy": True})
            log.append(f"✂️ {p}: lukano auto_prepend line muchhechi (baki rule thik ache)")
        else:
            failed.append({"path": p, "error": o.strip()[-150:]})
    # 3) permissions
    for f in [x for x in pick if x["action"] == "chmod"]:
        mode = "755" if f["rule"] == "perm-777-dir" else "644"
        c, o = t.sh(f"chmod {mode} -- {shlex.quote(f['path'])}", 30)
        (log.append(f"🔧 {f['path']} → {mode}") if c == 0 else failed.append({"path": f["path"], "error": o.strip()[-150:]}))
    # 4) WordPress core / plugins from the official copy (same version)
    for r in sorted({_wp_root_of(f["path"], wroots) for f in pick if f["action"] == "core"} - {None}):
        c, o = t.sh(f"cd {shlex.quote(r)} && V=$(wp core version --skip-plugins --skip-themes) && wp core download --force --skip-content --version=$V "
                    f"--skip-plugins --skip-themes 2>&1 | tail -3", 900)
        log.append(f"♻️ WordPress core reinstall ({Path(r).name}): {'ok' if c == 0 else o.strip()[-150:]}")
    plugs = {}
    for f in [x for x in pick if x["action"] == "plugin"]:
        r = _wp_root_of(f["path"], wroots)
        slug = f.get("plugin") or _plugin_slug(f["path"])
        if r and slug:
            plugs.setdefault(r, set()).add(slug)
        else:
            failed.append({"path": f["path"], "error": "wp-cli nai / plugin chinte parlam na — plugin-ta official zip theke abar install koro"})
    for r, slugs in plugs.items():
        info = next((w for w in res.get("wp", []) if w["root"] == r), {})
        for slug in sorted(slugs):
            ver = (info.get("plugins") or {}).get(slug, "")
            c, o = t.sh(f"cd {shlex.quote(r)} && wp plugin install {shlex.quote(slug)} --force" + (f" --version={shlex.quote(ver)}" if ver else "")
                        + " --skip-plugins --skip-themes 2>&1 | tail -3", 600)
            if c == 0:
                log.append(f"♻️ plugin {slug} {ver} official copy diye bodlalam")
            else:
                failed.append({"path": f"plugin {slug}", "error": "wordpress.org-e nai (premium?) — official zip theke abar install koro: " + o.strip()[-100:]})
    # 5) cron + processes
    bad_cron = [f["line"] for f in pick if f["action"] == "cron" and f.get("line")]
    if bad_cron:
        t.sh(f"crontab -l > {shlex.quote(qdir + '/crontab.bak')} 2>/dev/null", 30)
        flt = " | ".join("grep -vF -- " + shlex.quote(x) for x in bad_cron)
        c, o = t.sh(f"crontab -l 2>/dev/null | {flt} | crontab -", 30)
        log.append(f"⏱ {len(bad_cron)} ta kharap cron muchhechi (backup: crontab.bak)" if c == 0 else f"cron muchte parlam na: {o[-120:]}")
    for f in [x for x in pick if x["action"] == "kill" and x.get("pid")]:
        c, o = t.sh(f"kill -9 {int(f['pid'])}", 30)
        log.append(f"⛔ process {f['pid']} bondho" if c == 0 else f"process {f['pid']} bondho korte parlam na (onno user-er? host-ke bolo)")
    t.sh(f"cat > {shlex.quote(qdir + '/manifest.json')} <<'DREAMOS_EOF'\n{json.dumps(manifest)}\nDREAMOS_EOF", 30)
    # 6) did anything break? then put this batch back by itself
    broke = [u for u, s0 in before.items() if 0 < s0 < 500 and not (0 < outside_status(u) < 500)]
    if broke and manifest:
        restore(ctx, site, ts, t, auto=True)
        log.append(f"↩️ {', '.join(broke)} kaj korchhilo na tai file gulo FEROT dilam — eta tumi / developer-ke diye dekhate hobe")
    moved = 0 if broke else len(manifest)
    ctx.log("🔁 Abar scan korchhi")
    after = scan_site(ctx, site, t)
    left = sum(1 for f in after["findings"] if f["severity"] in ("critical", "high"))
    out = [f"🧹 {site['name']} clean: {moved} ta file quarantine-e ({qdir})"] + log
    if failed:
        out.append(f"\n⚠️ {len(failed)} ta jinish ami korte parini:")
        out += [f"  • {x['path']}: {x['error']}" for x in failed[:15]]
    out.append(f"\nAbar scan: {left} ta critical/high baki" + (" ✅" if not left else ""))
    if left or failed:
        out.append(_manual_help(after["findings"]))
        if failed or any(f["rule"] in ("bad-process", "elf-binary", "c2-ioc") for f in after["findings"]):
            out.append("\n📨 Host-ke pathanor ticket ready: `siteguard ticket " + site["name"] + "`")
    out.append(f"\nSob ferot ante: `siteguard restore {site['name']} {ts}`\nEkhon tumi nije korba: cPanel, WordPress admin ar database password bodlao "
               "(hacker purono password jante pare), ar nulled theme / plugin thakle official copy kino.")
    return "\n".join(out)


def _manual_help(fs):
    man = [f for f in fs if f.get("action") == "manual" and f["severity"] in ("critical", "high", "medium")]
    if not man:
        return ""
    tips = {"db-spam": "WordPress admin-e oi post gulo khule spam link muchho (ID list Control center-e)",
            "siteurl-hijack": "Settings → General-e site address thik koro, tarpor password bodlao",
            "new-admin": "Users-e giye ajana admin delete koro",
            "external-db": "wp-config.php-er DB_HOST nijer na hole host-ke diye dekhao",
            "cloaking": "theme/plugin-e lukano code ache — upore-r file list dekho, ba theme official zip theke abar install koro",
            "hidden-links": "theme footer / widget-e lukano link — Appearance → Widgets / Theme file dekho",
            "redirect-bot": ".htaccess ar theme-er header.php / functions.php dekho (Google bot redirect)",
            "redirect-google_ref": ".htaccess-e Referer redirect rule dekho"}
    out, seen = ["\n👀 Tumi dekho (ami auto bodlai ni, karon site bhangte pare):"], set()
    for f in man[:12]:
        tip = tips.get(f["rule"], "theme bhitore inject kora code — theme-ta original zip theke abar upload koro" if "themes" in f["path"] else "file ta dekhe nao")
        if (f["rule"], tip) in seen:
            continue
        seen.add((f["rule"], tip))
        out.append(f"  • {f['n']}. {f['why']} — {tip}")
    return "\n".join(out)


def _wp_root_of(path, roots):
    best = None
    for r in roots:
        if path.startswith(r.rstrip("/") + "/") or path.startswith(r + " "):
            if not best or len(r) > len(best):
                best = r
    return best


def _plugin_slug(path):
    m = re.search(r"/wp-content/plugins/([^/]+)/", path)
    return m.group(1) if m else ""


def outside_status(url):
    import httpx
    try:
        return httpx.get(url, timeout=25, follow_redirects=True).status_code
    except Exception:
        return 0


def restore(ctx, site, ts=None, t=None, auto=False):
    t = t or transport(site)
    home = t.home()
    base = f"{home}/dreamos-quarantine"
    if not ts:
        c, o = t.sh(f"ls -1 {shlex.quote(base)} 2>/dev/null | sort | tail -1", 30)
        ts = o.strip().splitlines()[-1] if o.strip() else ""
    if not re.match(r"^\d{8}-\d{6}$", ts or ""):
        return "Kon shomoyer quarantine ferot anbo? (`siteguard restore <naam> 20261113-210000`)"
    if not auto and not ctx.need("site.clean", site["name"], f"'{site['name']}' server-e {ts} er quarantine kora file ager jaygay ferot dite"):
        return "DENIED"
    c, o = t.sh(f"cat {shlex.quote(base + '/' + ts + '/manifest.json')}", 30)
    try:
        man = json.loads(o[o.index("["):])
    except Exception:
        return f"{ts} er manifest pai ni"
    ok = 0
    for m in man:
        c, _ = t.sh(f"mkdir -p {shlex.quote(str(Path(m['src']).parent))} && mv -f -- {shlex.quote(m['dst'])} {shlex.quote(m['src'])}", 60)
        ok += c == 0
    return f"↩️ {ok}/{len(man)} ta file ager jaygay ferot dilam ({ts})."


def ticket(site):
    res = last(site["name"])
    if not res:
        return f"Age `siteguard scan {site['name']}` chalao."
    bad = [f for f in res["findings"] if f["severity"] in ("critical", "high")]
    ips = sorted(set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", json.dumps(bad))) - {"127.0.0.1"})
    lines = [f"Subject: Malware on my hosting account {site['user']} — need server-level help", "",
             "Hello Support,", "",
             f"My account '{site['user']}' on {site['host']} has malware that I cannot fully remove from my side. "
             "I have quarantined what I can as a normal user. Please help with the server-level part:", ""]
    lines += [f"- {f['path']} — {f['why']}" for f in bad[:20]]
    lines += ["", "Please:", "1. Run a root-level malware scan (Imunify360 / Maldet) on my account and remove anything my user cannot delete "
              "(including files inside .cagefs and system folders).",
              "2. Kill any processes running under my account that I did not start, and check for persistence (cron, systemd, .bashrc).",
              ("3. Block outbound connections to these IPs from my account: " + ", ".join(ips)) if ips else "3. Check outbound connections from my account for bot traffic.",
              "4. Tell me if other accounts on the same server are infected, and how the attacker got in if your logs show it.", "",
              "Thank you,", "Noman — DreamLance IT"]
    return "📨 Host-ke pathanor ticket (copy kore support-e dao; ami nije pathai na):\n\n" + "\n".join(lines)


# ------------------------------------------------------------------ commands
def status():
    ss = sites()
    if not ss:
        return ("🛡 Site Guard — website-er malware, webshell, hacklink / spam, bot khuje ber kore, quarantine kore, proti din pahara dey.\n"
                "Shuru: 1) `siteguard key` → key ta cPanel-e authorize  2) `siteguard add shopnow user@shopnowbd.net https://shopnowbd.net`  "
                "3) `siteguard scan shopnow`\nBackup folder scan: `siteguard local <folder>`")
    out = ["🛡 Site Guard sites:"]
    for s in ss:
        r = last(s["name"])
        if r:
            c = sum(1 for f in r["findings"] if f["severity"] == "critical")
            hh = sum(1 for f in r["findings"] if f["severity"] == "high")
            out.append(f"• {s['name']} ({s['user']}@{s['host']}) — shesh scan {time.strftime('%d %b %H:%M', time.localtime(r['ts']))}: "
                       + ("✅ clean" if not c and not hh else f"🔴 {c} · 🟠 {hh}"))
        else:
            out.append(f"• {s['name']} ({s['user']}@{s['host']}) — ekhono scan hoy ni")
    out.append("\n`siteguard scan all` · `siteguard clean <naam>` · proti din auto: `routine on siteguard`")
    return "\n".join(out)


def scan_cmd(ctx, which):
    targets = sites() if which in ("all", "shob", "sob") else [get_site(which)]
    if not targets or targets == [None]:
        return f"'{which}' naame site nai. `siteguard` dekho."
    if not ctx.need("site.scan", "siteguard", "website-er server-e SSH diye shudhu pore malware scan korte (kichu bodlay na)"):
        return "DENIED"
    ensure_key()
    out, alerts = [], []
    for s in targets:
        try:
            r = scan_site(ctx, s)
            out.append(render(r, 15 if len(targets) > 1 else 30))
            if r.get("new"):
                alerts.append(f"{s['name']}: {len(r['new'])} ta notun shomossa")
        except Exception as ex:
            out.append(f"🛡 {s['name']}: ❌ {str(ex)[:300]}")
    if alerts and getattr(ctx, "unattended", False):
        try:
            from .agent import notify
            notify("🛡 Site Guard: notun shomossa", "; ".join(alerts) + " — DreamOS-e `siteguard clean <naam>`")
        except Exception:
            pass
    return "\n\n".join(out)


def local_cmd(ctx, folder):
    p = Path(folder).expanduser()
    if not p.is_dir():
        return f"Folder nai: {p}"
    if not ctx.need("files.read", str(p), f"'{p}' folder-e malware scan korte (shudhu pore)"):
        return "DENIED"
    site = {"name": "local-" + re.sub(r"[^a-z0-9]+", "-", p.name.lower())[:20], "user": "", "host": "local", "port": 0, "urls": [], "roots": [str(p)]}
    r = scan_site(ctx, site, Local(p))
    return render(r, 40)


def detect(text):
    t = text.strip()
    if re.match(r"^(site\s*guard|siteguard|malware|virus scan)\s*$", t, re.I):
        return ("sg_status",)
    m = re.match(r"^(?:site\s*guard|siteguard|sg)\s+(key|add|scan|clean|restore|ticket|local|remove)\b\s*(.*)$", t, re.I | re.S)
    if not m:
        m2 = re.match(r"^(?:malware|virus|hack)\s+(?:scan|check|khojo)\s+(\S+)\s*$", t, re.I)
        return ("sg_scan", m2.group(1).lower()) if m2 else None
    cmd, rest = m.group(1).lower(), m.group(2).strip()
    if cmd == "key":
        return ("sg_key",)
    if cmd == "add":
        a = rest.split()
        return ("sg_add", a[0] if a else "", a[1] if len(a) > 1 else "", a[2] if len(a) > 2 else "")
    if cmd == "restore":
        a = rest.split()
        return ("sg_restore", (a[0] if a else "").lower(), a[1] if len(a) > 1 else "")
    if cmd == "local":
        return ("sg_local", rest.strip('"'))
    return ("sg_" + cmd, rest.lower())


def dispatch(run, intent):
    k = intent[0]
    if k == "sg_status":
        return status()
    if k == "sg_key":
        return key_help()
    if k == "sg_add":
        return add_site(intent[1], intent[2], intent[3])
    if k == "sg_scan":
        return scan_cmd(run, intent[1] or "all")
    if k == "sg_local":
        return local_cmd(run, intent[1])
    if k == "sg_remove":
        remove_site(intent[1])
        return f"'{intent[1]}' Site Guard theke bad dilam."
    s = get_site(intent[1])
    if not s:
        return f"'{intent[1]}' naame site nai. `siteguard` dekho."
    if k == "sg_clean":
        return clean(run, s)
    if k == "sg_restore":
        return restore(run, s, intent[2] or None)
    if k == "sg_ticket":
        return ticket(s)
    return status()
