"""Deeper, real-world tools the specialist agents use: dependency CVE scan (OSV), security-header check, PageSpeed / Core Web Vitals,
and a lint / type-check runner. All read-only (they report, they don't change files). Network calls use the DreamOS host's own
internet (on Noman's PC) and fail gracefully when offline / blocked."""
import json
import re
import shutil
import subprocess
from pathlib import Path

ECO = {"requirements.txt": "PyPI", "pyproject.toml": "PyPI", "package.json": "npm", "composer.json": "Packagist", "Gemfile.lock": "RubyGems"}


def _http():
    import httpx
    return httpx


# ---------------------------------------------------------------- dependency CVE scan (OSV)
def parse_deps(folder):
    """Find dependency manifests in a folder and return [(ecosystem, name, version)]. Best-effort, version optional."""
    out, t = [], Path(folder)
    if not t.is_dir():
        return out
    rq = t / "requirements.txt"
    if rq.is_file():
        for ln in rq.read_text(errors="replace").splitlines():
            m = re.match(r"^\s*([A-Za-z0-9_.\-]+)\s*==\s*([0-9][\w.\-]*)", ln)
            if m:
                out.append(("PyPI", m.group(1), m.group(2)))
    pj = t / "package.json"
    if pj.is_file():
        try:
            d = json.loads(pj.read_text(errors="replace"))
            for sec in ("dependencies", "devDependencies"):
                for name, ver in (d.get(sec) or {}).items():
                    out.append(("npm", name, re.sub(r"^[^\d]*", "", str(ver))))
        except Exception:
            pass
    cj = t / "composer.json"
    if cj.is_file():
        try:
            d = json.loads(cj.read_text(errors="replace"))
            for name, ver in (d.get("require") or {}).items():
                if "/" in name:
                    out.append(("Packagist", name, re.sub(r"^[^\d]*", "", str(ver))))
        except Exception:
            pass
    return out[:120]


def dep_scan(folder):
    deps = parse_deps(folder)
    if not deps:
        return "Kono dependency file (requirements.txt / package.json / composer.json) pelam na ei folder-e."
    queries = [{"package": {"ecosystem": e, "name": n}, **({"version": v} if v else {})} for e, n, v in deps]
    try:
        r = _http().post("https://api.osv.dev/v1/querybatch", json={"queries": queries}, timeout=40)
        res = r.json().get("results", [])
    except Exception as ex:
        return f"OSV CVE database-e connect kora gelo na ({str(ex)[:80]}). Internet / proxy check koro. {len(deps)} ta dependency pawa geche."
    vuln = []
    for (e, n, v), item in zip(deps, res):
        ids = [x.get("id") for x in (item.get("vulns") or [])]
        if ids:
            vuln.append((e, n, v, ids))
    if not vuln:
        return f"✅ {len(deps)} ta dependency check korechi (OSV) — kono known vulnerability (CVE) pai ni."
    head = f"🔴 {len(vuln)}/{len(deps)} dependency-te known vulnerability ache — update koro:"
    lines = [f"- {n} {v or ''} ({e}): {', '.join(ids[:5])}" + (" …" if len(ids) > 5 else "") for e, n, v, ids in vuln]
    return head + "\n" + "\n".join(lines) + "\n[[details]]\nDetail: https://osv.dev/ — proti id-r jonno fix version ache. Agobe version-e upgrade koro."


# ---------------------------------------------------------------- security headers
_SEC_HEADERS = {
    "content-security-policy": "XSS / injection theke bachay",
    "strict-transport-security": "HTTPS force kore (HSTS)",
    "x-frame-options": "clickjacking bondho kore",
    "x-content-type-options": "MIME-sniffing bondho kore (nosniff)",
    "referrer-policy": "referrer leak komay",
    "permissions-policy": "camera/mic/geo API limit kore",
}


def security_headers(url):
    if not re.match(r"^https?://", url or ""):
        url = "https://" + (url or "").strip()
    try:
        r = _http().get(url, timeout=20, follow_redirects=True, headers={"User-Agent": "DreamOS-Security/1.0"})
    except Exception as ex:
        return f"'{url}' kholte parlam na ({str(ex)[:80]})."
    h = {k.lower(): v for k, v in r.headers.items()}
    present = [(k, d) for k, d in _SEC_HEADERS.items() if k in h]
    missing = [(k, d) for k, d in _SEC_HEADERS.items() if k not in h]
    extra = []
    if h.get("server"):
        extra.append(f"Server header version dekhacche ({h['server']}) — hide kora bhalo.")
    if "x-powered-by" in h:
        extra.append(f"X-Powered-By dekhacche ({h['x-powered-by']}) — hide koro.")
    head = ("✅ Shob joruri security header ache." if not missing else f"🟠 {len(missing)} ta security header nei: " + ", ".join(k for k, _ in missing))
    lines = [f"❌ {k} — {d}" for k, d in missing] + [f"✅ {k}" for k, _ in present] + extra
    return head + "\n[[details]]\n" + f"URL: {r.url} (HTTP {r.status_code})\n" + "\n".join(lines)


# ---------------------------------------------------------------- PageSpeed / Core Web Vitals
def pagespeed(url, key=None, strategy="mobile"):
    if not re.match(r"^https?://", url or ""):
        url = "https://" + (url or "").strip()
    params = {"url": url, "strategy": strategy, "category": "performance"}
    if key:
        params["key"] = key
    try:
        r = _http().get("https://www.googleapis.com/pagespeedonline/v5/runPagespeed", params=params, timeout=60)
        d = r.json()
    except Exception as ex:
        return f"PageSpeed API-te connect kora gelo na ({str(ex)[:80]}). Beshi barbar dakle Google key lage (key_pagespeed set koro)."
    if d.get("error"):
        return f"PageSpeed error: {str(d['error'].get('message'))[:140]}"
    lh = d.get("lighthouseResult", {})
    score = (lh.get("categories", {}).get("performance", {}) or {}).get("score")
    au = lh.get("audits", {})

    def metric(k):
        return (au.get(k, {}) or {}).get("displayValue", "?")
    sc = round(score * 100) if isinstance(score, (int, float)) else "?"
    icon = "🟢" if isinstance(sc, int) and sc >= 90 else "🟡" if isinstance(sc, int) and sc >= 50 else "🔴"
    lines = [f"LCP {metric('largest-contentful-paint')} (target <2.5s)", f"CLS {metric('cumulative-layout-shift')} (<0.1)",
             f"TBT {metric('total-blocking-time')}", f"Speed Index {metric('speed-index')}", f"FCP {metric('first-contentful-paint')}"]
    opps = [a.get("title") for a in au.values() if isinstance(a, dict) and a.get("details", {}).get("type") == "opportunity"
            and (a.get("score") or 1) < 0.9][:6]
    return (f"{icon} PageSpeed ({strategy}): {sc}/100\n[[details]]\n" + "\n".join(lines) +
            ("\n\nThik korar sujog:\n- " + "\n- ".join(opps) if opps else ""))


# ---------------------------------------------------------------- lint / type-check
def _run(argv, cwd, timeout=120):
    try:
        x = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, errors="replace")
        return x.returncode, (x.stdout or "") + (x.stderr or "")
    except FileNotFoundError:
        return 127, "not-found"
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def lint(folder):
    """Detect the project type and run whatever linter / type-checker is installed. Reports; changes nothing."""
    t = Path(folder)
    if not t.is_dir():
        return f"'{folder}' folder nai."
    out, ran = [], []
    py = list(t.rglob("*.py"))[:1]
    if py:
        if shutil.which("ruff"):
            ran.append("ruff")
            c, o = _run(["ruff", "check", "."], str(t))
            out.append(("ruff", c, o))
        elif shutil.which("flake8"):
            ran.append("flake8")
            c, o = _run(["flake8", "."], str(t))
            out.append(("flake8", c, o))
    if (t / "package.json").is_file():
        has_tsc = (t / "tsconfig.json").is_file()
        npx = shutil.which("npx")
        if has_tsc and npx:
            ran.append("tsc")
            c, o = _run(["npx", "--no-install", "tsc", "--noEmit"], str(t), 180)
            out.append(("tsc", c, o))
        if npx and (t / ".eslintrc").exists() or any(t.glob(".eslintrc*")):
            ran.append("eslint")
            c, o = _run(["npx", "--no-install", "eslint", "."], str(t), 180)
            out.append(("eslint", c, o))
    php = list(t.rglob("*.php"))[:1]
    if php and shutil.which("php"):
        ran.append("php -l")
        bad = []
        for f in list(t.rglob("*.php"))[:400]:
            c, o = _run(["php", "-l", str(f)], str(t), 20)
            if c != 0:
                bad.append(f"{f.name}: {o.strip().splitlines()[0][:100] if o.strip() else 'parse error'}")
        out.append(("php -l", 1 if bad else 0, "\n".join(bad) or "no syntax errors"))
    if not ran:
        return ("Ei project-e install-kora linter pelam na (ruff/flake8/tsc/eslint/php). " +
                "Python hole `pip install ruff`, JS hole project-e eslint/tsc setup koro.")
    good = [n for n, c, _ in out if c == 0]
    bad = [n for n, c, _ in out if c not in (0, 127)]
    head = ("✅ Lint / type-check clean: " + ", ".join(good)) if not bad else ("🟠 Problem pawa gelo: " + ", ".join(bad))
    body = "\n\n".join(f"### {n} (exit {c})\n{(o or '').strip()[:1500]}" for n, c, o in out if c != 127)
    return head + "\n[[details]]\n" + body
