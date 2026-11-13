"""Proof, not opinion: DreamOS runs what it built and measures it.

  1. Run the app      starts it on a free port (build-plan "run" command, or detected from the project), opens every page it can reach
                      at 1440px and 390px in a real browser: console errors, failed requests (4xx/5xx), sideways scroll on mobile,
                      images without alt, slow pages; runs the project's own Playwright e2e tests; a vision AI compares the screens
                      with docs/04-ux-flow.md.
  2. Security tools   gitleaks, semgrep, npm audit, pip-audit, composer audit, govulncheck, dotnet vulnerable packages, OWASP ZAP baseline
                      (whatever is installed) + DreamOS's own secret scan. The coding agent checks each finding against the real code:
                      real ones get a regression test + fix, false positives are written down.
  3. Speed numbers    Lighthouse scores, compression actually negotiated (zstd → br → gzip by Accept-Encoding), JS size, response times,
                      checked against budgets. Under budget = not done: one fix round, then measured again.
Report: docs/09-verify.md. Nothing is deployed."""
import base64
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from . import db

BUDGET = {"performance": 85, "accessibility": 90, "best-practices": 90, "seo": 90, "js_kb": 350, "page_ms": 1500, "api_ms": 400}
SKIP = {".git", "node_modules", "vendor", "dist", "build", ".next", "target", "bin", "obj", "__pycache__", ".venv", "venv", "Pods", "coverage"}
TEXT_EXT = {".js", ".ts", ".tsx", ".jsx", ".py", ".go", ".cs", ".java", ".kt", ".swift", ".php", ".json", ".yml", ".yaml", ".toml", ".env",
            ".ini", ".cfg", ".conf", ".xml", ".properties", ".rb", ".vue", ".html", ".sql", ".sh", ".md", ".txt"}


# ---------------------------------------------------------------- helpers
def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _sh(cmd, cwd, timeout=300, env=None):
    try:
        x = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, **(env or {})}, errors="replace")
        return x.returncode, x.stdout, x.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except Exception as ex:
        return 127, "", str(ex)


def _py():
    return f'"{sys.executable}"' if " " in sys.executable else sys.executable


def run_command(target, port):
    """-> (command, kind) to start the app on `port`, or (None, why)."""
    t = Path(target)
    plan = t / "build-plan.json"
    if plan.is_file():
        try:
            run = (json.loads(plan.read_text(encoding="utf-8")).get("run") or "").strip()
            if run:
                return run.replace("$PORT", str(port)).replace("{port}", str(port)), "plan"
        except Exception:
            pass
    pj = t / "package.json"
    if pj.is_file():
        try:
            sc = json.loads(pj.read_text(encoding="utf-8")).get("scripts", {})
        except Exception:
            sc = {}
        pre = "npm install --no-audit --no-fund --silent && " if not (t / "node_modules").is_dir() else ""
        if "dev" in sc:
            return f"{pre}npm run dev -- --port {port}", "node"
        if "start" in sc:
            return f"{pre}npm start", "node"
    if (t / "artisan").is_file():
        return f"php artisan serve --host=127.0.0.1 --port={port}", "laravel"
    if (t / "manage.py").is_file():
        return f"{_py()} manage.py runserver 127.0.0.1:{port} --noreload", "django"
    for f in ("main.py", "app.py", "app/main.py", "src/main.py"):
        p = t / f
        if p.is_file() and re.search(r"FastAPI\(|Flask\(", p.read_text(encoding="utf-8", errors="ignore")):
            mod = f[:-3].replace("/", ".")
            if "Flask(" in p.read_text(encoding="utf-8", errors="ignore"):
                return f"{_py()} -m flask --app {mod} run --port {port}", "flask"
            return f"{_py()} -m uvicorn {mod}:app --host 127.0.0.1 --port {port}", "fastapi"
    if (t / "go.mod").is_file():
        return "go run .", "go"
    if list(t.glob("*.csproj")) or list(t.glob("src/*/*.csproj")):
        return f"dotnet run --urls http://127.0.0.1:{port}", "dotnet"
    if (t / "pom.xml").is_file():
        return f"mvn -q spring-boot:run -Dspring-boot.run.arguments=--server.port={port}", "java"
    if (t / "index.html").is_file():
        return f"{_py()} -m http.server {port} --bind 127.0.0.1", "static"
    return None, "kivabe chalabo bujhte parlam na (build-plan.json-e \"run\" command dao)"


def start_app(target, port=None, wait=120):
    """-> (proc, url, kind, error)."""
    port = port or free_port()
    cmd, kind = run_command(target, port)
    if not cmd:
        return None, None, None, kind
    kw = {"start_new_session": True} if os.name != "nt" else {"creationflags": 0x00000200}   # own process group -> clean stop
    try:
        proc = subprocess.Popen(cmd, shell=True, cwd=str(target), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                env={**os.environ, "PORT": str(port), "HOST": "127.0.0.1", "BROWSER": "none", "CI": "1"}, **kw)
    except Exception as ex:
        return None, None, kind, str(ex)
    url = f"http://127.0.0.1:{port}"
    import httpx
    end = time.time() + wait
    while time.time() < end:
        if proc.poll() is not None:
            out = (proc.stdout.read() or b"").decode("utf-8", "replace")[-1500:] if proc.stdout else ""
            return None, None, kind, f"app chalu hoyei bondho hoye gelo:\n{out}"
        try:
            r = httpx.get(url, timeout=3)
            if r.status_code < 500:
                return proc, url, kind, ""
        except Exception:
            pass
        time.sleep(1.5)
    stop_app(proc)
    return None, None, kind, f"{wait} sec-eo app port {port}-e shara dey ni ({cmd})"


def stop_app(proc):
    if not proc or proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(f"taskkill /F /T /PID {proc.pid}", shell=True, capture_output=True)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            try:
                proc.wait(5)
            except Exception:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


# ---------------------------------------------------------------- 1. run it in a browser
def crawl(url, limit=10):
    """Open the app like a user. -> {"pages": [...], "shots": [(label, jpeg)], "error": str}"""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return {"pages": [], "shots": [], "error": "Playwright install nai (pip install playwright && playwright install chromium)"}
    pages, shots, seen, queue = [], [], set(), [url]
    try:
        with sync_playwright() as pw:
            from .browserkit import launch as _launch
            b = _launch(pw)
            while queue and len(pages) < limit:
                u = queue.pop(0).split("#")[0]
                if u in seen:
                    continue
                seen.add(u)
                info = {"url": u, "console": [], "failed": [], "api_ms": [], "js_bytes": 0}
                for label, vp in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
                    pg = b.new_page(viewport=vp)
                    if label == "desktop":
                        pg.on("console", lambda m, i=info: i["console"].append(m.text[:200]) if m.type == "error" else None)
                        pg.on("pageerror", lambda e, i=info: i["console"].append(str(e)[:200]))

                        def resp(r, i=info):
                            try:
                                if r.status >= 400:
                                    i["failed"].append(f"{r.status} {r.url[:120]}")
                                rt = r.request.resource_type
                                if rt == "script":
                                    i["js_bytes"] += int(r.headers.get("content-length") or 0) or len(r.body() or b"")
                                if rt in ("xhr", "fetch"):
                                    t = r.request.timing
                                    if t and t.get("responseEnd", -1) > 0:
                                        i["api_ms"].append(round(t["responseEnd"] - max(t.get("requestStart", 0), 0)))
                            except Exception:
                                pass
                        pg.on("response", resp)
                    t0 = time.time()
                    try:
                        r = pg.goto(u, wait_until="networkidle", timeout=30000)
                        if label == "desktop":
                            info["status"] = r.status if r else 0
                            info["ms"] = round((time.time() - t0) * 1000)
                        pg.wait_for_timeout(300)
                        if label == "mobile":
                            info["overflow"] = pg.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
                        else:
                            info["no_alt"] = pg.evaluate("[...document.images].filter(i=>!i.hasAttribute('alt')).length")
                            from .tools.sitecheck import RAW_RX
                            mraw = RAW_RX.search(pg.evaluate("document.body ? document.body.innerText : ''") or "")
                            if mraw:
                                info["raw"] = mraw.group(0)[:60]
                            for h in pg.evaluate("[...document.querySelectorAll('a[href]')].map(a=>a.href)"):
                                if h.startswith(url) and h.split("#")[0] not in seen and not re.search(r"logout|signout|delete|\.(pdf|zip|png|jpg)$", h, re.I):
                                    queue.append(h)
                        if len(shots) < 6:
                            h = min(pg.evaluate("document.documentElement.scrollHeight"), 5000)
                            shots.append((f"{label} {u[len(url):] or '/'}", pg.screenshot(full_page=True, type="jpeg", quality=60,
                                                                                     clip={"x": 0, "y": 0, "width": vp["width"], "height": max(h, 400)})))
                    except Exception as ex:
                        if label == "desktop":
                            info["status"], info["error"] = 0, str(ex)[:200]
                    pg.close()
                pages.append(info)
            b.close()
    except Exception as ex:
        return {"pages": pages, "shots": shots, "error": f"browser chalate parlam na: {str(ex)[:200]}"}
    return {"pages": pages, "shots": shots, "error": ""}


def page_issues(pages):
    out = []
    for p in pages:
        path = p["url"]
        if p.get("error") or not p.get("status") or p["status"] >= 400:
            out.append(f"Page {path} khule na ({p.get('status')}) {p.get('error', '')}")
        if p.get("console"):
            out.append(f"Page {path}: console error — " + " | ".join(dict.fromkeys(p["console"]))[:300])
        if p.get("failed"):
            out.append(f"Page {path}: request fail — " + ", ".join(p["failed"][:5]))
        if p.get("raw"):
            out.append(f"Page {path}: page-e code / object lekha dekhachhe ('{p['raw']}') — render bug")
        if p.get("overflow"):
            out.append(f"Page {path}: mobile (390px)-e pashe scroll ashe")
        if p.get("no_alt"):
            out.append(f"Page {path}: {p['no_alt']} ta image-e alt nai")
        if p.get("ms", 0) > BUDGET["page_ms"]:
            out.append(f"Page {path}: load {p['ms']} ms (budget {BUDGET['page_ms']})")
        slow = [m for m in p.get("api_ms", []) if m > BUDGET["api_ms"]]
        if slow:
            out.append(f"Page {path}: {len(slow)} ta API call {max(slow)} ms porjonto (budget {BUDGET['api_ms']})")
        if p.get("js_bytes", 0) > BUDGET["js_kb"] * 1024:
            out.append(f"Page {path}: JS {p['js_bytes'] // 1024} KB (budget {BUDGET['js_kb']} KB) — code split / lazy load koro")
    return out


def e2e_tests(target):
    """Run the project's own end-to-end tests. -> (ran, ok, output)"""
    t = Path(target)
    if list(t.glob("playwright.config.*")) and shutil.which("npx"):
        code, out, err = _sh("npx playwright test --reporter=line", t, 900, {"CI": "1"})
        return True, code == 0, (out + err)[-2000:]
    if (t / "tests" / "e2e").is_dir() and (t / "pytest.ini").exists() | (t / "pyproject.toml").exists():
        code, out, err = _sh(f"{_py()} -m pytest -q tests/e2e", t, 900)
        return True, code == 0, (out + err)[-2000:]
    return False, True, ""


def vision_check(target, shots, llm, ws_id=0):
    """Vision AI compares the real screens with the planned UX flow. -> (score, issues)"""
    if not shots:
        return None, []
    ux = ""
    f = Path(target) / "docs" / "04-ux-flow.md"
    if f.is_file():
        ux = f.read_text(encoding="utf-8")[:5000]
    imgs = [{"mime": "image/jpeg", "b64": base64.b64encode(b).decode()} for _, b in shots[:6]]
    sys_ = ("You are a senior UI/UX reviewer. These are real screenshots (labels in order: " + ", ".join(l for l, _ in shots[:6]) + "). "
            "Compare them with the planned UX flow and judge like a picky client: layout, spacing (sections must never touch), hierarchy, "
            "alignment, contrast, broken / empty areas, unstyled elements, mobile layout. JSON only: "
            '{"score": 1-10, "issues": ["specific problem -> specific fix"]}')
    try:
        raw = llm(ws_id, sys_, "PLANNED UX FLOW:\n" + (ux or "(none)"), "vision", images=imgs)
        m = re.search(r"\{.*\}", raw or "", re.S)
        d = json.loads(m.group(0)) if m else {}
        return d.get("score"), [str(x) for x in d.get("issues", [])][:8]
    except Exception:
        return None, []


# ---------------------------------------------------------------- 2. security tools
def secret_scan(target):
    """DreamOS's own scan (no tool needed): real-looking secrets committed in files, .env files that git would publish."""
    from . import guard
    t = Path(target)
    out = []
    ignored = ""
    gi = t / ".gitignore"
    if gi.is_file():
        ignored = gi.read_text(encoding="utf-8", errors="ignore")
    for p in t.rglob("*"):
        rel = p.relative_to(t)
        if not p.is_file() or set(rel.parts) & SKIP or p.stat().st_size > 300000:
            continue
        if p.name.startswith(".env") and p.name not in (".env.example", ".env.sample", ".env.template"):
            if not re.search(r"^\.env\b|^\.env\*|^\*\.env", ignored, re.M):
                out.append({"tool": "dreamos", "severity": "high", "file": str(rel), "problem": ".env file .gitignore-e nai — git push korle secret public hobe"})
            continue
        if p.suffix.lower() not in TEXT_EXT or p.name in ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "build-plan.json"):
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for rx in guard.SECRET_RX:
            for m in rx.finditer(txt):
                val = m.group(0)
                if re.search(r"(?i)example|placeholder|changeme|your[_-]|xxx|\*\*\*|<.*>|\$\{|process\.env|os\.environ|getenv|env\(|config\(", val):
                    continue
                line = txt.count("\n", 0, m.start()) + 1
                out.append({"tool": "dreamos", "severity": "high", "file": f"{rel}:{line}", "problem": "hard-coded secret / password — env variable-e nao"})
                break
    return out[:30]


def _tool_findings(target):
    t = Path(target)
    out, ran = [], []

    def add(tool, sev, file, problem):
        out.append({"tool": tool, "severity": sev, "file": file, "problem": problem[:300]})
    if shutil.which("gitleaks"):
        ran.append("gitleaks")
        code, so, _ = _sh("gitleaks detect --no-git --source . --report-format json --report-path - --exit-code 0 --no-banner", t, 300)
        try:
            for f in json.loads(so or "[]")[:20]:
                add("gitleaks", "high", f"{f.get('File')}:{f.get('StartLine')}", f"secret ({f.get('RuleID')})")
        except Exception:
            pass
    if shutil.which("semgrep"):
        ran.append("semgrep")
        code, so, _ = _sh("semgrep scan --config p/owasp-top-ten --config p/secrets --json --quiet --metrics off", t, 900)
        try:
            for r in json.loads(so or "{}").get("results", [])[:40]:
                sev = {"ERROR": "high", "WARNING": "medium"}.get(r.get("extra", {}).get("severity"), "low")
                add("semgrep", sev, f"{r.get('path')}:{r.get('start', {}).get('line')}", f"{r.get('check_id', '').split('.')[-1]}: {r.get('extra', {}).get('message', '')}")
        except Exception:
            pass
    if (t / "package-lock.json").is_file() and shutil.which("npm"):
        ran.append("npm audit")
        code, so, _ = _sh("npm audit --json --omit=dev", t, 300)
        try:
            for name, v in (json.loads(so or "{}").get("vulnerabilities") or {}).items():
                if v.get("severity") in ("high", "critical"):
                    add("npm audit", v["severity"], "package.json", f"{name} {v.get('range', '')} — fixAvailable: {bool(v.get('fixAvailable'))}")
        except Exception:
            pass
    if (t / "requirements.txt").is_file() and shutil.which("pip-audit"):
        ran.append("pip-audit")
        code, so, _ = _sh("pip-audit -r requirements.txt -f json --progress-spinner off", t, 600)
        try:
            d = json.loads(so or "{}")
            for dep in (d.get("dependencies") if isinstance(d, dict) else d) or []:
                for v in dep.get("vulns", []):
                    add("pip-audit", "high", "requirements.txt", f"{dep.get('name')} {dep.get('version')}: {v.get('id')} fix {','.join(v.get('fix_versions', []))}")
        except Exception:
            pass
    if (t / "composer.lock").is_file() and shutil.which("composer"):
        ran.append("composer audit")
        code, so, _ = _sh("composer audit --format=json --no-interaction", t, 300)
        try:
            for pkg, advs in (json.loads(so or "{}").get("advisories") or {}).items():
                for a in advs[:3]:
                    add("composer audit", "high", "composer.json", f"{pkg}: {a.get('title')} ({a.get('cve') or a.get('advisoryId')})")
        except Exception:
            pass
    if (t / "go.mod").is_file() and shutil.which("govulncheck"):
        ran.append("govulncheck")
        code, so, se = _sh("govulncheck ./...", t, 600)
        if code == 3:
            add("govulncheck", "high", "go.mod", (so or se)[:600])
    if (list(t.glob("*.csproj")) or list(t.glob("*.sln"))) and shutil.which("dotnet"):
        ran.append("dotnet vulnerable")
        code, so, _ = _sh("dotnet list package --vulnerable --include-transitive", t, 600)
        if "has the following vulnerable packages" in (so or ""):
            add("dotnet", "high", "*.csproj", so[-600:])
    return out, ran


def zap_scan(url):
    """OWASP ZAP baseline (passive attack scan) — only if Docker has the ZAP image (or setting verify_zap=1 allows the download)."""
    if not url or not shutil.which("docker"):
        return [], ""
    img = "ghcr.io/zaproxy/zaproxy:stable"
    have = subprocess.run(["docker", "image", "inspect", img], capture_output=True).returncode == 0
    if not have and db.get_setting("verify_zap", "0") != "1":
        return [], "ZAP image nai (chaile setting verify_zap=1 dao, ~1.5 GB download)"
    import tempfile
    d = tempfile.mkdtemp(prefix="zap_")
    os.chmod(d, 0o777)
    code, so, se = _sh(f'docker run --rm --network host -v "{d}:/zap/wrk:rw" {img} zap-baseline.py -t {url} -J zap.json -I -m 3', d, 900)
    out = []
    try:
        rep = json.loads(Path(d, "zap.json").read_text())
        for site in rep.get("site", []):
            for a in site.get("alerts", []):
                rc = int(a.get("riskcode", 0))
                if rc >= 2:
                    out.append({"tool": "zap", "severity": "high" if rc == 3 else "medium", "file": url, "problem": f"{a.get('name')}: {re.sub('<[^>]+>', '', a.get('solution', ''))[:200]}"})
    except Exception:
        return [], f"ZAP chalate parlam na ({(se or so)[-200:]})"
    return out, "zap"


def security(target, url=None):
    """-> (findings, tools_ran)"""
    f, ran = _tool_findings(target)
    f = secret_scan(target) + f
    ran = ["dreamos secret scan"] + ran
    z, note = zap_scan(url)
    f += z
    if note:
        ran.append(note)
    return f, ran


# ---------------------------------------------------------------- 3. speed numbers
def compression(url):
    """Which encoding the server really sends for each Accept-Encoding. -> {"zstd": "zstd"|..., "br": ..., "gzip": ..., "ok": bool}"""
    import httpx
    res = {}
    for enc in ("zstd", "br", "gzip"):
        try:
            with httpx.stream("GET", url, headers={"Accept-Encoding": enc}, timeout=15) as r:
                res[enc] = (r.headers.get("content-encoding") or "none").lower()
        except Exception as ex:
            res[enc] = f"error {type(ex).__name__}"
    try:
        with httpx.stream("GET", url, headers={"Accept-Encoding": "zstd, br, gzip"}, timeout=15) as r:
            res["best"] = (r.headers.get("content-encoding") or "none").lower()
            res["vary"] = "accept-encoding" in (r.headers.get("vary") or "").lower()
    except Exception:
        res["best"], res["vary"] = "error", False
    res["ok"] = res.get("gzip") == "gzip" and res.get("br") in ("br", "gzip") and res.get("best") in ("zstd", "br")
    return res


def lighthouse(url):
    """-> ({category: score 0-100}, top failing audits) or (None, why)."""
    if not shutil.which("npx"):
        return None, "Node (npx) nai — Lighthouse chalate Node install koro"
    env = {}
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            env["CHROME_PATH"] = pw.chromium.executable_path
    except Exception:
        pass
    if not os.path.isfile(env.get("CHROME_PATH", "")):             # Playwright Chromium never downloaded: use Edge / Chrome on this PC
        for c in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"), os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
                  os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"), "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/microsoft-edge"):
            if "%" not in c and os.path.isfile(c):
                env["CHROME_PATH"] = c
                break
        else:
            env.pop("CHROME_PATH", None)
    cmd = (f'npx --yes lighthouse@12 {url} --output=json --output-path=stdout --quiet '
           '--only-categories=performance,accessibility,best-practices,seo --chrome-flags="--headless=new --no-sandbox"')
    code, so, se = _sh(cmd, str(Path.home()), 300, env)
    try:
        d = json.loads(so[so.index("{"):])
    except Exception:
        return None, f"Lighthouse chalate parlam na ({(se or so)[-200:]})"
    scores = {k: round((v.get("score") or 0) * 100) for k, v in d.get("categories", {}).items()}
    bad = [a for a in d.get("audits", {}).values() if a.get("score") is not None and a["score"] < 0.9 and a.get("scoreDisplayMode") in ("binary", "numeric", "metricSavings")]
    bad.sort(key=lambda a: a.get("score", 1))
    return scores, [f"{a.get('title')}" + (f" ({a.get('displayValue')})" if a.get("displayValue") else "") for a in bad[:8]]


def perf_issues(comp, lh, kind):
    out = []
    if comp and kind != "static" and not comp.get("ok"):
        out.append(f"Compression thik nai: zstd→{comp.get('zstd')}, br→{comp.get('br')}, gzip→{comp.get('gzip')}, best→{comp.get('best')}. "
                   "Server-e Accept-Encoding dekhe zstd → br → gzip → none negotiation + 'Vary: Accept-Encoding' dao (static asset pre-compress)")
    if comp and kind != "static" and comp.get("best") not in ("error",) and not comp.get("vary"):
        out.append("Response-e 'Vary: Accept-Encoding' header nai (CDN/cache bhul version dite pare)")
    scores = lh[0] if lh else None
    if scores:
        for k, v in scores.items():
            if v < BUDGET.get(k, 0):
                out.append(f"Lighthouse {k}: {v} (budget {BUDGET[k]})")
        if any(v < BUDGET.get(k, 0) for k, v in scores.items()) and lh[1]:
            out.append("Lighthouse-er boro shomossa: " + "; ".join(lh[1][:6]))
    return out


# ---------------------------------------------------------------- all together
def measure(ctx, target, llm, with_security=True):
    t = Path(target)
    ws_id = getattr(ctx, "ws_id", 0)
    res = {"started": False, "kind": None, "url": None, "pages": [], "vision": (None, []), "e2e": (False, True, ""), "comp": None,
           "lh": None, "sec": [], "tools": [], "notes": []}
    proc, url, kind, err = start_app(t)
    res["kind"] = kind
    try:
        if proc:
            res["started"], res["url"] = True, url
            ctx.log(f"▶️ App chalu: {url} — browser-e page gulo khule dekhchhi")
            c = crawl(url)
            res["pages"] = c["pages"]
            if c["error"]:
                res["notes"].append(c["error"])
            res["vision"] = vision_check(t, c["shots"], llm, ws_id)
            ctx.log("⚡ Compression + Lighthouse mapchhi")
            res["comp"] = compression(url)
            lh = lighthouse(url)
            res["lh"] = lh if lh[0] is not None else None
            if lh[0] is None:
                res["notes"].append(lh[1])
            if with_security:
                ctx.log("🛡 Security scanner chalacchi")
                res["sec"], res["tools"] = security(t, url)
        else:
            res["notes"].append("App chalu kora gelo na: " + (err or ""))
            if with_security:
                res["sec"], res["tools"] = security(t, None)
        res["e2e"] = e2e_tests(t)
    finally:
        stop_app(proc)
    return res


def issues_of(res):
    out = []
    if not res["started"]:
        out.append("App local-e chalu hoy na — " + (res["notes"][0] if res["notes"] else "") + ". Run command thik koro (build-plan.json \"run\", $PORT use koro)")
    out += page_issues(res["pages"])
    ran, ok, o = res["e2e"]
    if ran and not ok:
        out.append("E2E test fail:\n" + o[-800:])
    sc, vi = res["vision"]
    if sc is not None and sc < 8:
        out += [f"UI: {x}" for x in vi]
    out += perf_issues(res["comp"], res["lh"], res["kind"])
    return out


def sec_real(res):
    return [f for f in res["sec"] if f["severity"] in ("high", "critical")]


def render(res, title="Verify"):
    L = [f"# {title}", ""]
    L.append(f"App: {'✅ chalu ' + res['url'] if res['started'] else '❌ chalu hoy ni'}  ({res['kind'] or '-'})")
    if res["pages"]:
        L.append(f"Page khule dekhechi: {len(res['pages'])} ta (1440px + 390px)")
        for p in res["pages"]:
            L.append(f"- {p['url']}  status {p.get('status')}  {p.get('ms', '-')} ms  console error {len(p.get('console', []))}  "
                     f"fail request {len(p.get('failed', []))}  JS {p.get('js_bytes', 0) // 1024} KB" + ("  ⚠ mobile overflow" if p.get("overflow") else ""))
    ran, ok, _ = res["e2e"]
    L.append(f"E2E test: {('✅ pass' if ok else '❌ fail') if ran else '— project-e e2e test nai'}")
    sc, vi = res["vision"]
    if sc is not None:
        L.append(f"UI (vision AI vs UX flow): {sc}/10" + ("" if not vi else " — " + "; ".join(vi[:4])))
    if res["comp"]:
        c = res["comp"]
        L.append(f"Compression: zstd→{c.get('zstd')} · br→{c.get('br')} · gzip→{c.get('gzip')} · best→{c.get('best')} · Vary {'✅' if c.get('vary') else '❌'}"
                 + ("  (static test server — ashol server .htaccess / _headers dekhe)" if res["kind"] == "static" else ""))
    if res["lh"]:
        L.append("Lighthouse: " + " · ".join(f"{k} {v}{'' if v >= BUDGET.get(k, 0) else ' ❌'}" for k, v in res["lh"][0].items()))
    L.append("Security tool: " + ", ".join(res["tools"] or ["-"]))
    real = sec_real(res)
    L.append(f"Security finding: {len(res['sec'])} ta ({len(real)} ta high/critical)")
    for f in res["sec"][:15]:
        L.append(f"- [{f['severity']}] {f['tool']} {f['file']}: {f['problem']}")
    for n in res["notes"]:
        L.append(f"Note: {n}")
    return "\n".join(L)


def run_all(ctx, target, llm=None, runner=None, fix=True):
    """Measure → (one fix round by the coding agent) → measure again. Writes docs/09-verify.md. -> short report."""
    from . import stacks
    t = Path(target)
    if llm is None:
        from . import agent
        llm = agent.llm
    if not ctx.need("shell.run", f"verify {t}", f"'{t}' er app chalu kore browser test, security scanner ar Lighthouse chalate"):
        return "DENIED"
    before = measure(ctx, t, llm)
    probs, real = issues_of(before), sec_real(before)
    text = render(before, "Verify — prothom map")
    after, fixed_note = None, ""
    if fix and runner is not False and (probs or real):
        if runner is None:
            from .sysbuilder import _default_runner as runner
        ctx.log(f"🔧 {len(probs)} ta shomossa + {len(real)} ta security finding — thik korchhi")
        instr = ("VERIFY FIX. DreamOS ran the app in a real browser, ran security tools and measured speed. Fix these, keep all tests passing.\n")
        if probs:
            instr += "\nPROBLEMS (measured):\n- " + "\n- ".join(probs)
        if real:
            instr += ("\n\nSECURITY TOOL FINDINGS. For each: open the code and decide if it is REAL. Real → first add a regression test that "
                      "reproduces it, then fix. False positive → do not change code; list it with the reason under '## False positives' in "
                      "docs/09-verify.md.\n" + json.dumps(real[:20], ensure_ascii=False, indent=1))
        runner(ctx, t, instr, stacks.verify_cmd(t) or "")
        try:
            from .tools import code
            code._git(["add", "-A"], t)
            code._git(["-c", "user.name=Noman", "-c", "user.email=dreamlanceit@gmail.com", "commit", "-qm", "Verify fixes (browser, security, speed)"], t)
        except Exception:
            pass
        ctx.log("📏 Abar mapchhi")
        after = measure(ctx, t, llm)
        text += "\n\n" + render(after, "Verify — fix-er por")
        fixed_note = f"{len(probs) + len(real)} → {len(issues_of(after)) + len(sec_real(after))} ta shomossa"
    (t / "docs").mkdir(exist_ok=True)
    fp = t / "docs" / "09-verify.md"
    keep = ""
    if fp.is_file():
        old = fp.read_text(encoding="utf-8")
        if "## False positives" in old:
            keep = "\n\n" + old[old.index("## False positives"):]
    fp.write_text(text + keep + "\n", encoding="utf-8")
    final = after or before
    left = issues_of(final) + [f"[{f['severity']}] {f['tool']}: {f['problem']}" for f in sec_real(final)]
    head = "✅ Verify pass — app chole, security clean, speed budget-er moddhe" if not left else f"⚠️ Verify: {len(left)} ta shomossa baki"
    out = [head + (f" ({fixed_note})" if fixed_note else ""), _summary_line(final), "Puro report: docs/09-verify.md"]
    if left:
        out += ["Baki:"] + [f"  • {x[:200]}" for x in left[:8]]
    return "\n".join(out)


def _summary_line(r):
    bits = []
    if r["started"]:
        bits.append(f"{len(r['pages'])} page test")
    if r["lh"]:
        bits.append("Lighthouse " + "/".join(str(v) for v in r["lh"][0].values()))
    if r["comp"]:
        bits.append("compression " + str(r["comp"].get("best")))
    bits.append(f"security {len(sec_real(r))} high ({', '.join(x.split(' (')[0] for x in r['tools'][:4])})")
    return " · ".join(bits)


def detect(text):
    m = re.match(r"^\s*(?:verify|test koro|check koro)\s+(.+?)\s*$", text, re.I)
    if m and ("/" in m.group(1) or "\\" in m.group(1) or m.group(1).startswith("~")):
        return ("verify", m.group(1).strip().strip('"'))
    return None
