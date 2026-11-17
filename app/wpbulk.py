"""Fleet — look after ALL of Noman's WordPress sites at once.

  fleet health            every site you added (`wp add …` or `siteguard add …`): is it up, how fast, how many days of SSL left,
                          and — for sites with SSH + WP-CLI — which plugins/themes/core have updates waiting
  fleet updates [site]    only the pending updates (SSH + WP-CLI sites)
  fleet update <site> [plugins|themes]
                          update with a safety net: database export first, versions recorded, update, then the site is opened; if
                          it is broken (HTTP 5xx or a PHP Fatal on the page) every updated plugin/theme is put back to its old version.
Read-only except `fleet update`, which needs your approval each time (it changes a live site). WordPress CORE updates are never done
here — do those from wp-admin on purpose."""
import re
import shlex
import time

from . import db, siteguard, wpagent

FATAL_RX = re.compile(r"Fatal error|Parse error|Uncaught|There has been a critical error")


def _host(url):
    return re.sub(r"^https?://", "", (url or "").lower()).split("/")[0].split(":")[0].removeprefix("www.")


def all_sites():
    """Merge wpagent + siteguard sites by host -> [{'name','url','ssh': site|None}]"""
    out = {}
    for s in wpagent._sites():
        out[_host(s["url"])] = {"name": s["name"], "url": s["url"], "ssh": None}
    for s in siteguard.sites():
        for u in s.get("urls") or []:
            h = _host(u)
            if h in out:
                out[h]["ssh"] = s
            else:
                out[h] = {"name": s["name"], "url": u, "ssh": s}
        if not s.get("urls"):
            out[s["name"]] = {"name": s["name"], "url": "", "ssh": s}
    return list(out.values())


def _default_fetch(url):
    import httpx
    t0 = time.time()
    r = httpx.get(url, timeout=25, follow_redirects=True, headers={"User-Agent": "DreamOS-Fleet/1.0"})
    return r.status_code, int((time.time() - t0) * 1000), r.text[:300000]


def probe(url, fetch=None):
    """-> {'code','ms','fatal','err'}"""
    try:
        code, ms, body = (fetch or _default_fetch)(url)
    except Exception as ex:
        return {"code": 0, "ms": 0, "fatal": False, "err": str(ex)[:80]}
    return {"code": code, "ms": ms, "fatal": bool(FATAL_RX.search(body or "")), "err": ""}


def updates_script(root):
    q = shlex.quote(root)
    return f"""cd {q} || {{ echo '==ERR no-root'; exit 0; }}
command -v wp >/dev/null 2>&1 || {{ echo '==ERR no-wpcli'; exit 0; }}
echo '==VERSION'; wp core version --skip-plugins --skip-themes 2>/dev/null
echo '==CORE'; wp core check-update --format=csv --skip-plugins --skip-themes 2>/dev/null | tail -n +2 | head -3
echo '==PLUGINS'; wp plugin list --update=available --fields=name,version,update_version --format=csv --skip-plugins --skip-themes 2>/dev/null | tail -n +2
echo '==THEMES'; wp theme list --update=available --fields=name,version,update_version --format=csv --skip-plugins --skip-themes 2>/dev/null | tail -n +2
echo '==END'
"""


def _secs(out):
    secs, cur = {}, None
    for ln in out.splitlines():
        m = re.match(r"^==(\S+)(?: (.*))?$", ln)
        if m:
            cur = m.group(1)
            secs[cur] = [m.group(2)] if m.group(2) else []
        elif cur:
            secs[cur].append(ln.rstrip())
    return secs


def _csv_rows(lines, n):
    rows = []
    for ln in lines:
        parts = [x.strip() for x in ln.split(",")]
        if len(parts) >= n and parts[0]:
            rows.append(parts[:n])
    return rows


def parse_updates(out):
    s = _secs(out)
    err = next((k for k in s if k == "ERR"), None)
    if err:
        return {"error": "WP root pai ni" if "no-root" in " ".join(s[err]) else "server-e WP-CLI (`wp`) nai"}
    return {"version": (s.get("VERSION") or [""])[0].strip(), "core": _csv_rows(s.get("CORE", []), 2),
            "plugins": _csv_rows(s.get("PLUGINS", []), 3), "themes": _csv_rows(s.get("THEMES", []), 3)}


def _wp_root(site, t):
    roots = siteguard.wp_roots(site.get("roots") or [t.home()], t)
    return roots[0] if roots else None


def site_updates(site, t=None):
    t = t or siteguard.transport(site)
    root = _wp_root(site, t)
    if not root:
        return {"error": "WordPress (wp-config.php) pai ni"}
    code, out = t.sh(updates_script(root), 300)
    u = parse_updates(out)
    u["root"] = root
    return u


def _upd_line(u):
    if "error" in u:
        return f"updates: ? ({u['error']})"
    bits = []
    if u["core"]:
        bits.append(f"core {u['core'][0][0] if u['core'][0] else ''} available")
    if u["plugins"]:
        bits.append(f"{len(u['plugins'])} plugin")
    if u["themes"]:
        bits.append(f"{len(u['themes'])} theme")
    return "updates: " + (", ".join(bits) if bits else "shob up-to-date ✅") + (f" (WP {u['version']})" if u.get("version") else "")


def health(ctx, fetch=None, ssl_fn=None, t_for=None):
    sites = all_sites()
    if not sites:
        return "Kono WordPress site nei. `wp add <naam> https://site.com <user> <app-password>` ba `siteguard add <naam> user@host <url>`."
    if ssl_fn is None:
        from . import monitor
        ssl_fn = monitor.ssl_days
    ssh_ok = any(s["ssh"] for s in sites) and ctx.need("site.scan", "fleet", "shob site-er update-er tottho SSH diye porte (shudhu pore)")
    out, alerts = [f"🚦 Fleet health — {len(sites)} ta site"], []
    for s in sites:
        line = f"\n• {s['name']}"
        if s["url"]:
            p = probe(s["url"], fetch)
            if p["code"] == 0:
                line += f" — ❌ khulche na ({p['err']})"
                alerts.append(s["name"])
            else:
                ok = p["code"] == 200 and not p["fatal"]
                line += f" — {'🟢' if ok else '🔴'} HTTP {p['code']}, {p['ms']}ms" + (" — PHP Fatal dekhacche!" if p["fatal"] else "")
                if not ok:
                    alerts.append(s["name"])
                elif p["ms"] > 3000:
                    line += " 🐢 dhire"
            days = ssl_fn(_host(s["url"])) if s["url"].startswith("https") else None
            if days is not None:
                line += f" · SSL {days} din" + (" ⚠️" if days < 14 else "")
                if days < 14:
                    alerts.append(s["name"] + " SSL")
        if s["ssh"] and ssh_ok:
            try:
                u = site_updates(s["ssh"], t_for(s["ssh"]) if t_for else None)
                line += "\n    " + _upd_line(u)
            except Exception as ex:
                line += f"\n    updates: ? ({str(ex)[:100]})"
        out.append(line)
    if alerts and getattr(ctx, "unattended", False):
        try:
            from .agent import notify
            notify("🚦 Fleet: shomossha", ", ".join(alerts[:6]))
        except Exception:
            pass
    out.append("\n\n`fleet update <site> plugins` — backup + update + auto-rollback shoho." if any(s["ssh"] for s in sites) else
               "\n\nℹ️ Update dekhte site-ke `siteguard add` diye SSH-e jukto koro.")
    return "".join(out)


def updates_cmd(ctx, name="", t_for=None):
    ss = [s for s in all_sites() if s["ssh"] and (not name or s["name"] == name.lower() or s["ssh"]["name"] == name.lower())]
    if not ss:
        return "SSH-jukto kono site nei" + (f" ('{name}')" if name else "") + ". `siteguard add <naam> user@host <url>`."
    if not ctx.need("site.scan", "fleet", "update-er tottho SSH diye porte (shudhu pore)"):
        return "DENIED"
    out = []
    for s in ss:
        try:
            u = site_updates(s["ssh"], t_for(s["ssh"]) if t_for else None)
        except Exception as ex:
            out.append(f"❌ {s['name']}: {str(ex)[:150]}")
            continue
        if "error" in u:
            out.append(f"❌ {s['name']}: {u['error']}")
            continue
        out.append(f"📦 {s['name']} — {_upd_line(u)}")
        for n, v, nv in u["plugins"][:15]:
            out.append(f"   plugin {n}: {v} → {nv}")
        for n, v, nv in u["themes"][:10]:
            out.append(f"   theme {n}: {v} → {nv}")
    return "\n".join(out)


def update_script(root, what, stamp):
    q = shlex.quote(root)
    kind = "plugin" if what == "plugins" else "theme"
    return f"""cd {q} || {{ echo '==ERR no-root'; exit 0; }}
command -v wp >/dev/null 2>&1 || {{ echo '==ERR no-wpcli'; exit 0; }}
echo '==DB'; wp db export "$HOME/dreamos-pre-update-{stamp}.sql" 2>&1 | tail -n 1; echo "rc=${{PIPESTATUS[0]}}"
echo '==BEFORE'; wp {kind} list --update=available --fields=name,version,update_version --format=csv --skip-plugins --skip-themes 2>/dev/null | tail -n +2
echo '==UPDATE'; wp {kind} update --all 2>&1 | tail -n 25; echo "rc=${{PIPESTATUS[0]}}"
echo '==END'
"""


def rollback_script(root, what, items):
    kind = "plugin" if what == "plugins" else "theme"
    lines = [f"cd {shlex.quote(root)} || exit 0"]
    for name, old, _new in items:
        if re.match(r"^[\w\-.]+$", name) and re.match(r"^[\w\-.+]+$", old):
            lines.append(f"echo '==RB {name}'; wp {kind} install {shlex.quote(name)} --version={shlex.quote(old)} --force 2>&1 | tail -n 2; echo \"rc=${{PIPESTATUS[0]}}\"")
    lines.append("echo '==END'")
    return "\n".join(lines)


def update_site(ctx, name, what="plugins", t=None, fetch=None):
    what = "themes" if what.startswith("theme") else "plugins"
    s = next((x for x in all_sites() if x["ssh"] and (x["name"] == name.lower() or x["ssh"]["name"] == name.lower())), None)
    if not s:
        return f"'{name}' SSH-jukto site nei. `fleet health` dekho."
    if not ctx.need("deploy.production", s["name"], f"'{s['name']}' live site-er {what} UPDATE korbe (age database export, kichu bhanglei auto-rollback)"):
        return "DENIED"
    t = t or siteguard.transport(s["ssh"])
    root = _wp_root(s["ssh"], t)
    if not root:
        return "WordPress pai ni."
    pre = probe(s["url"], fetch) if s["url"] else None
    if pre and (pre["code"] != 200 or pre["fatal"]):
        return f"⛔ Update-er age-i site thik na (HTTP {pre['code']}{' + Fatal' if pre['fatal'] else ''}). Age site thik koro, tarpor update."
    stamp = time.strftime("%Y%m%d-%H%M%S")
    ctx.log(f"📦 {s['name']}: database export + {what} update…")
    code, out = t.sh(update_script(root, what, stamp), 1200)
    sec = _secs(out)
    err = next((k for k in sec if k == "ERR"), None)
    if err:
        return "❌ " + ("WP root pai ni" if "no-root" in " ".join(sec[err]) else "server-e WP-CLI nai")
    db_ok = any("rc=0" in ln for ln in sec.get("DB", []))
    if not db_ok:
        return "⛔ Database export hoy ni — safety-r jonno update korlam na.\n" + "\n".join(sec.get("DB", [])[:3])
    before = _csv_rows(sec.get("BEFORE", []), 3)
    if not before:
        return f"✅ {s['name']}: kono {what[:-1]} update baki nei. (DB backup: ~/dreamos-pre-update-{stamp}.sql)"
    post = probe(s["url"], fetch) if s["url"] else None
    broken = bool(post and (post["code"] >= 500 or post["code"] == 0 or post["fatal"] or post["code"] == 404 and pre and pre["code"] == 200))
    lines = [f"📦 {s['name']}: {len(before)} ta {what[:-1]} update holo — " + ", ".join(f"{n} {v}→{nv}" for n, v, nv in before[:8])]
    if not broken:
        lines.append(f"✅ Site update-er por thik ache" + (f" (HTTP {post['code']}, {post['ms']}ms)" if post else "") + f". DB backup: ~/dreamos-pre-update-{stamp}.sql")
        return "\n".join(lines)
    lines.append(f"🔴 Update-er por site bhenge gese (HTTP {post['code']}{' + PHP Fatal' if post['fatal'] else ''}) — purono version-e ferot jachhi…")
    code, rb = t.sh(rollback_script(root, what, before), 900)
    ok = rb.count("rc=0")
    post2 = probe(s["url"], fetch) if s["url"] else None
    healed = bool(post2 and post2["code"] == 200 and not post2["fatal"])
    lines.append(f"↩️ {ok}/{len(before)} ta purono version-e fera holo. " + ("✅ Site abar thik." if healed else
                 f"❌ Ekhono thik na — manually dekho; DB backup: ~/dreamos-pre-update-{stamp}.sql (paid/premium plugin hole wp.org theke ferano jay na, zip dia restore koro)."))
    return "\n".join(lines)


def detect(text):
    if re.match(r"^\s*fleet(?:\s+health)?\s*$", text, re.I):
        return ("fleet_health",)
    m = re.match(r"^\s*fleet\s+updates\s*(\S*)\s*$", text, re.I)
    if m:
        return ("fleet_updates", m.group(1))
    m = re.match(r"^\s*fleet\s+update\s+(\S+)(?:\s+(plugins?|themes?))?\s*$", text, re.I)
    if m:
        return ("fleet_update", m.group(1).lower(), (m.group(2) or "plugins").lower())
    return None
