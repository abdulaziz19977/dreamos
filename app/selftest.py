"""Real self-test — is each newer DreamOS feature actually working ON THIS PC, with YOUR accounts? (`doctor` runs this too; `selftest` runs only this part.)

Most of DreamOS's newer features were built and unit-tested with stand-ins for the real services. This runs small REAL, read-only checks on your machine:
  engine      Python version, every DreamOS file compiles, the sandbox really runs a script, exact-maths engine, encryption / push keys
  tools       git, node, php, composer, npm, pip-audit, ffmpeg, Tesseract (+ Bangla), Docker (+ sandbox image), the voice stack (PyAV new enough for faster-whisper)
  endpoints   this PC's own DreamOS answers on /healthz, /hook, /mcp, /fb/webhook the way it should (loopback, no outside traffic)
  accounts    each database connector (connect + SELECT 1), each MCP server (tools/list), Notion (who-am-I), Figma (who-am-I), Slack bot (auth.test),
              Discord webhook (reads its info — sends nothing), Google Business (lists accounts)
  windows     tray script: PowerShell parses it and the Ctrl+Alt+D hotkey class compiles
  AI          which model answers your chat, and whether it is a small / fast model or a strong one
Nothing is changed, nothing is sent to a customer or a channel (a Slack WEBHOOK cannot be tested without posting, so it is only format-checked).
❌ = broken, ⚠️ = missing / optional / could not be verified, ✅ = really worked just now. Each ❌/⚠️ line says what to do.
Honest limits: it proves the connection and the basic call — not every command of every feature. An MCP server check starts that server's program for a moment."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import db

OK, WARN, BAD, NA = "✅", "⚠️", "❌", "—"
SMALL = re.compile(r"(?i)flash[-_ ]?lite|flash-8b|\b8b\b|(?<![a-z])mini\b|nano\b|haiku|small|tiny|instant|gemma|phi-?\d|llama-?3\.[12]-(?:1|3|8)b|qwen.*(?:0\.5|1\.5|3|7)b|:[1-9]b\b|1\.5-flash")
STRONG = re.compile(r"(?i)opus|sonnet|fable|mythos|gpt-5(?!.*(?:mini|nano))|gpt-4\.1(?!-(?:mini|nano))|gpt-4o(?!-mini)|\bo[134]\b(?!-mini)|gemini-[\d.]+-pro|pro-preview|deepseek-(?:reasoner|r1)|r1\b|kimi-k2|qwen[-\d.]*max|grok-[34](?!-mini)|llama-?3\.3-70b|70b|405b")


def model_strength(name):
    n = name or ""
    if STRONG.search(n):
        return "strong"
    if SMALL.search(n):
        return "small"
    return "medium"


def _engine(rows):
    v = sys.version_info
    rows.append(("Python", OK if v >= (3, 10) else BAD, f"{v.major}.{v.minor}.{v.micro}" + ("" if v >= (3, 10) else " — 3.10+ lage")))
    base, bad = Path(__file__).parent, []
    for f in list(base.glob("*.py")) + list((base / "tools").glob("*.py")):
        try:
            compile(f.read_text(encoding="utf-8"), str(f), "exec")
        except SyntaxError as e:
            bad.append(f"{f.name}:{e.lineno}")
    rows.append(("DreamOS code ei Python-e compile hoy", BAD if bad else OK, ("bhanga: " + ", ".join(bad[:5]) + " — notun installer dao / amake janao") if bad else "shob file thik"))
    try:
        from . import analyst
        ok, out, _ = analyst.execute_ex("print(6*7)", [])
        layers = [n.split(" (")[0] for n, on in analyst.sandbox_status() if on]
        rows.append(("Analysis sandbox (real run)", OK if ok and "42" in out else BAD, f"script cholche · {len(layers)} protection layer" + (" · Docker ON" if analyst.docker_ok() else "") if ok and "42" in out else out[:140]))
    except Exception as e:
        rows.append(("Analysis sandbox (real run)", BAD, f"{type(e).__name__}: {str(e)[:120]}"))
    try:
        from . import calc
        good = abs(calc.evaluate("3 lakh er 12%") - 36000) < 1e-6 and calc.check_answer("2 * 3 = 7")
        rows.append(("Exact hishab engine", OK if good else BAD, "thik" if good else "bhul uttor"))
    except Exception as e:
        rows.append(("Exact hishab engine", BAD, str(e)[:100]))
    try:
        from . import webpush
        webpush.ensure()
        k = webpush.public_key()
        n = db.q("SELECT COUNT(*) n FROM push_subs", one=True)["n"]
        rows.append(("Push notification key", OK if len(webpush.unb64u(k)) == 65 else BAD, f"{n} ta device subscribe kora" + ("" if n else " — 🔔 switch on koro (phone-e https lage)")))
    except Exception as e:
        rows.append(("Push notification key", BAD, f"{type(e).__name__}: {str(e)[:100]}"))


def _tools(rows):
    def exe(name, label, hint, need=False):
        p = shutil.which(name)
        rows.append((label, OK if p else (BAD if need else WARN), p or hint))
        return p
    exe("git", "git", "install koro — import / PR / atlas-er jonno lage", need=True)
    exe("node", "node (JS syntax check, npm audit)", "optional: nodejs.org")
    exe("php", "php (PHP syntax check)", "optional: PHP install thakle bughunt PHP syntax dhore")
    exe("composer", "composer (dependency audit)", "optional")
    exe("pip-audit", "pip-audit (Python dependency audit)", "optional: pip install pip-audit")
    exe("ffmpeg", "ffmpeg (video / audio)", "optional: `install ffmpeg`")
    try:
        from . import ocr
        e = ocr.engine()
        ls = ocr.langs() if e else []
        rows.append(("OCR (Tesseract)", OK if e and "ben" in ls else WARN, (f"bhasha: {', '.join(ls[:8])}" + ("" if "ben" in ls else " — Bangla (ben) nai")) if e else "install nai: `install tesseract`"))
    except Exception as e:
        rows.append(("OCR (Tesseract)", WARN, str(e)[:100]))
    try:
        from . import analyst
        if shutil.which("docker"):
            on = db.get_setting("sandbox_docker", "0") == "1"
            alive = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=10)
            img = subprocess.run(["docker", "image", "inspect", analyst.docker_image()], capture_output=True, timeout=10).returncode == 0 if alive.returncode == 0 else False
            rows.append(("Docker sandbox", OK if alive.returncode == 0 and img and on else WARN,
                         "Docker cholche na (Docker Desktop kholo)" if alive.returncode else (f"v{alive.stdout.strip()} · image {'ache' if img else 'nai'} · {'ON' if on else 'off'}" + ("" if img and on else " — `analysis sandbox build`"))))
        else:
            rows.append(("Docker sandbox", WARN, "Docker nai (optional — chhaRa-o sandbox-er baki layer kaj kore)"))
    except Exception as e:
        rows.append(("Docker sandbox", WARN, str(e)[:100]))
    try:
        import importlib.util
        if importlib.util.find_spec("faster_whisper"):
            import av
            import inspect
            good = "metadata_errors" in inspect.signature(av.open).parameters
            rows.append(("Voice → lekha (faster-whisper + PyAV)", OK if good else BAD, f"av {av.__version__}" + ("" if good else " — purano: `pip install -U av faster-whisper` (eta-i 'metadata_errors' error-er karon)")))
        else:
            rows.append(("Voice → lekha (faster-whisper)", WARN, "install nai (optional): `install voice`"))
    except Exception as e:
        rows.append(("Voice → lekha (faster-whisper + PyAV)", BAD, f"{type(e).__name__}: {str(e)[:100]} — `pip install -U av faster-whisper`"))
    for mod, label in (("pandas", "pandas (data analysis)"), ("matplotlib", "matplotlib (chart)"), ("pymysql", "MySQL driver"), ("psycopg", "PostgreSQL driver")):
        try:
            __import__(mod)
            rows.append((label, OK, "installed"))
        except Exception:
            rows.append((label, WARN, f"optional: pip install {'psycopg[binary]' if mod == 'psycopg' else mod}"))


def _loopback(rows):
    import httpx
    port = os.environ.get("DREAMOS_PORT", "8000")
    base = f"http://127.0.0.1:{port}"
    try:
        if httpx.get(base + "/healthz", timeout=4).status_code != 200:
            raise RuntimeError("healthz")
    except Exception:
        rows.append(("Nijer server (loopback)", WARN, f"{base} e pouchate pari ni — port alada? (DREAMOS_PORT)"))
        return
    from . import mcpserver
    checks = [("Webhook endpoint /hook", "POST", "/hook/__selftest__", {401}, "bhul secret refuse kore"),
              ("MCP server endpoint /mcp", "POST", "/mcp", {401} if mcpserver.enabled() else {404}, "ON — key chhaRa refuse kore" if mcpserver.enabled() else "off (chalu: `mcp server on`)"),
              ("Messenger webhook /fb/webhook", "GET", "/fb/webhook?hub.mode=subscribe&hub.verify_token=x&hub.challenge=1", {403}, "bhul token refuse kore"),
              ("2FA endpoint /auth/otp", "POST", "/auth/otp", {401}, "token/code chhaRa refuse kore")]
    for label, method, path, want, note in checks:
        try:
            r = httpx.request(method, base + path, json={} if method == "POST" else None, timeout=6)
            rows.append((label, OK if r.status_code in want else BAD, note if r.status_code in want else f"HTTP {r.status_code} (asha chilo {sorted(want)})"))
        except Exception as e:
            rows.append((label, BAD, f"{type(e).__name__}"))
    pub = db.get_setting("public_url", "")
    rows.append(("Baire theke pouchano (public_url)", OK if pub.startswith("https://") else WARN, pub or "set kora nai — baire theke webhook, phone-e push, WhatsApp/Messenger-er jonno https public_url/tunnel lage"))
    try:
        from . import totp
        rows.append(("2FA", OK if totp.enabled() else WARN, "ON" if totp.enabled() else "off — baire theke khulle `2fa setup` kora bhalo"))
    except Exception:
        pass


def _accounts(ctx, rows):
    import httpx
    from . import vault
    from .tools import connect

    def tok(c):
        try:
            return json.loads(vault.dec(c["secret_json"]) or "{}")
        except Exception:
            return {}

    def get(url, headers):
        r = httpx.get(url, headers=headers, timeout=15, follow_redirects=False)
        try:
            return r.status_code, r.json()
        except Exception:
            return r.status_code, {}
    for c in db.q("SELECT * FROM connectors ORDER BY name"):
        p, t, name = c["preset"], tok(c).get("token", ""), f"Connector {c['name']}"
        try:
            if p in ("mysql", "postgres", "sqlite"):
                from . import dbconn
                cols, data, _ = dbconn.run_sql(c, "SELECT 1")
                rows.append((f"Database {c['name']} ({p})", OK if data and str(data[0][0]) == "1" else BAD, "connect + SELECT 1 thik — read-only session"))
            elif p == "notion":
                st, d = get("https://api.notion.com/v1/users/me", {"Authorization": "Bearer " + t, "Notion-Version": "2022-06-28"})
                rows.append((name + " (Notion)", OK if st == 200 else BAD, (d.get("name") or "integration thik") if st == 200 else f"HTTP {st} — token dekho"))
            elif p == "figma":
                st, d = get("https://api.figma.com/v1/me", {"X-Figma-Token": t})
                rows.append((name + " (Figma)", OK if st == 200 else BAD, d.get("handle", "thik") if st == 200 else f"HTTP {st} — token dekho"))
            elif p == "slack":
                if t.startswith("xox"):
                    st, d = get("https://slack.com/api/auth.test", {"Authorization": "Bearer " + t})
                    rows.append((name + " (Slack bot)", OK if d.get("ok") else BAD, d.get("team", "thik") if d.get("ok") else f"{d.get('error', st)}"))
                else:
                    rows.append((name + " (Slack webhook)", WARN if t.startswith("https://hooks.slack.com/") else BAD,
                                 "format thik — pathano chhaRa test hoy na (`slack send: test` diye dekho)" if t.startswith("https://hooks.slack.com/") else "eta Slack webhook URL na"))
            elif p == "discord":
                if t.startswith(("https://discord.com/api/webhooks/", "https://discordapp.com/api/webhooks/")):
                    st, d = get(t, {})
                    rows.append((name + " (Discord webhook)", OK if st == 200 else BAD, f"#{d.get('name', '?')} — kichu pathano hoy ni" if st == 200 else f"HTTP {st} — webhook muche gese?"))
                else:
                    rows.append((name + " (Discord webhook)", BAD, "eta Discord webhook URL na"))
        except ImportError as e:
            rows.append((name, WARN, f"driver nai: {e.name} — pip install koro"))
        except Exception as e:
            msg = str(e)
            for k2, v in tok(c).items():
                if k2 in ("password", "token", "client_secret", "refresh_token") and v and len(str(v)) > 2:
                    msg = msg.replace(str(v), "***")
            rows.append((name, BAD, f"{type(e).__name__}: {msg[:120]}"))
    try:
        from . import mcpclient
        mcpclient.ensure()
        for s in db.q("SELECT * FROM mcp_servers ORDER BY name"):
            try:
                n = len(mcpclient.fetch_tools(dict(s)))
                rows.append((f"MCP server {s['name']}", OK if n else WARN, f"{n} ta tool"))
            except Exception as e:
                rows.append((f"MCP server {s['name']}", BAD, mcpclient.mask(str(e)[:120], dict(s))))
    except Exception:
        pass
    try:
        from . import oauth
        if oauth.connected("google", ctx.ws_id, "business"):
            from . import reviews
            st, d = reviews._api(ctx, "GET", reviews.ACC + "/accounts")
            rows.append(("Google Business (review)", OK if st == 200 else BAD, f"{len(d.get('accounts') or [])} ta account" if st == 200 else reviews._err(st, d)[2:]))
        else:
            rows.append(("Google Business (review)", NA, "connect kora nai"))
    except Exception as e:
        rows.append(("Google Business (review)", BAD, f"{type(e).__name__}"))
    for label, key in (("WhatsApp webhook secret", "wa_app_secret"), ("Messenger webhook secret", "fb_app_secret")):
        rows.append((label, OK if db.get_setting(key) else NA, "dewa ache" if db.get_setting(key) else "setup kora nai"))
    try:
        from . import atlas
        atlas.ensure()
        rs = db.q("SELECT * FROM atlas WHERE ws_id=?", (ctx.ws_id,))
        gone = [r["name"] for r in rs if not Path(r["path"]).is_dir()]
        rows.append(("System Atlas", OK if rs and not gone else WARN, (f"{len(rs)} system, {sum(1 for r in rs if r['learned'])} ta shikha" + (f" · folder nai: {', '.join(gone[:4])}" if gone else "")) if rs else "khali — `atlas scan`"))
    except Exception:
        pass


def _windows(rows):
    if os.name != "nt":
        rows.append(("Tray + Ctrl+Alt+D hotkey", NA, "shudhu Windows-e"))
        return
    tray = next((p for p in (Path(__file__).resolve().parent.parent / "tray.ps1", Path(__file__).resolve().parent.parent / "packaging" / "windows" / "tray.ps1") if p.is_file()), None)
    if not tray:
        rows.append(("Tray script", WARN, "tray.ps1 pai ni (installer diye install kora?)"))
        return
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        rows.append(("Tray script", WARN, "PowerShell pai ni"))
        return
    q = str(tray).replace("'", "''")
    try:
        r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command",
                            f"$e=$null;$t=$null;[void][System.Management.Automation.Language.Parser]::ParseFile('{q}',[ref]$t,[ref]$e);if($e.Count){{$e|%{{$_.Message}};exit 1}}"], capture_output=True, text=True, timeout=40)
        rows.append(("Tray script (PowerShell parse)", OK if r.returncode == 0 else BAD, "syntax thik" if r.returncode == 0 else (r.stdout + r.stderr).strip()[:160]))
        src = tray.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'-TypeDefinition @"\r?\n(.*?)\r?\n"@', src, re.S)
        if m:
            tmp = db.DATA / "selftest_hotkey.cs"
            tmp.write_text(m.group(1), encoding="utf-8")
            tq = str(tmp).replace("'", "''")
            c = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command",
                                f"try{{Add-Type -ReferencedAssemblies System.Windows.Forms -TypeDefinition (Get-Content -Raw '{tq}');'ok'}}catch{{$_.Exception.Message;exit 1}}"], capture_output=True, text=True, timeout=90)
            rows.append(("Ctrl+Alt+D hotkey class (compile)", OK if c.returncode == 0 else BAD, "compile hoy" if c.returncode == 0 else (c.stdout + c.stderr).strip()[:160]))
            try:
                tmp.unlink()
            except OSError:
                pass
        alive = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", "(Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | ? { $_.CommandLine -like '*tray.ps1*' }).Count"], capture_output=True, text=True, timeout=40)
        n = (alive.stdout or "0").strip() or "0"
        rows.append(("Tray icon cholche", OK if n not in ("0", "") else WARN, "ha" if n not in ("0", "") else "na — DreamOS shortcut diye abar kholo"))
    except Exception as e:
        rows.append(("Tray script", WARN, f"{type(e).__name__}: {str(e)[:100]}"))


def _models(ctx, rows):
    try:
        from . import providers, quality, router
        seen = []
        for task in ("simple", "write", "code", "strategy"):
            p = router.choose(task, ctx.ws_id)[0]
            if p:
                seen.append((task, p, providers.model_name(p)))
        if not seen:
            rows.append(("AI model", BAD, "kono AI connect kora nai — Control center > Cloud AI"))
            return
        names = sorted({f"{providers.PROVIDERS[p]['label']} {m}" for _, p, m in seen})
        best = "strong" if any(model_strength(m) == "strong" for _, _, m in seen) else ("medium" if any(model_strength(m) == "medium" for _, _, m in seen) else "small")
        sp = quality.strong_provider(ctx.ws_id)
        if sp:
            best = "strong"
        msg = {"strong": "strong model ache — kothin kaj-e oi-i plan/review kore",
               "medium": "majhari model — protidiner kaj-e bhalo; kothin code / siddhante ekta strong model (Claude / GPT / Gemini Pro) dile lafh hobe",
               "small": "CHHOTO / drut model — shosta, kintu kothin kaj-e durbol. Ekta strong model-er key dao: eta-i DreamOS-er shobcheye boRo unnoti"}[best]
        rows.append(("AI model-er shokti", OK if best == "strong" else WARN, f"{', '.join(names)[:120]} → {msg}"))
        last = db.q("SELECT total, ts FROM eval_runs ORDER BY id DESC LIMIT 1", one=True) if db.q("SELECT name FROM sqlite_master WHERE name='eval_runs'", one=True) else None
        rows.append(("Uttor-er man mapa (eval)", OK if last else WARN, f"shesh score {last['total']:.1f}/10 ({time.strftime('%d %b', time.localtime(last['ts']))})" if last else "ekhono mapa hoy ni — `eval` chalao (`eval auto on` = proti shoptahe nijei)"))
    except Exception as e:
        rows.append(("AI model", WARN, f"{type(e).__name__}: {str(e)[:100]}"))


def collect(ctx):
    rows = []
    for part in (_engine, _tools, _loopback, _windows):
        try:
            part(rows)
        except Exception as e:
            rows.append((part.__name__.strip("_"), BAD, f"{type(e).__name__}: {str(e)[:120]}"))
    for part in (_accounts, _models):
        try:
            part(ctx, rows)
        except Exception as e:
            rows.append((part.__name__.strip("_"), BAD, f"{type(e).__name__}: {str(e)[:120]}"))
    return rows


def summary(rows):
    return {"total": len(rows), "ok": sum(r[1] == OK for r in rows), "warn": sum(r[1] == WARN for r in rows), "bad": sum(r[1] == BAD for r in rows)}


def text(rows):
    s = summary(rows)
    L = [f"🧪 **Real self-test (ei PC-te, ekhon)** — {s['total']} check · ✅ {s['ok']} · ⚠️ {s['warn']} · ❌ {s['bad']}"]
    order = {BAD: 0, WARN: 1, OK: 2, NA: 3}
    L += [f"{st} {n}: {d}" for n, st, d in sorted(rows, key=lambda r: order[r[1]])]
    if s["bad"]:
        L.append("\n❌ gulo age thik koro. Bujhte na parle `bug report` likhe file-ta amake (Claude-ke) dao.")
    return "\n".join(L)


def run(ctx):
    rows = collect(ctx)
    db.set_setting("selftest_last", json.dumps({"ts": time.time(), **summary(rows), "bad": [f"{n}: {d}"[:160] for n, st, d in rows if st == BAD]}))
    return text(rows)


def detect(t):
    return ("selftest",) if re.match(r"^\s*(?:self[\s-]?test|real\s+test|shob\s+test\s+koro)\s*$", t or "", re.I) else None
