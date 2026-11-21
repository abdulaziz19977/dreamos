"""doctor: is everything REALLY working? Checks every connected piece with a tiny real call and reports ✅ / ⚠️ / ❌.
Nothing is changed: AI = one 5-token prompt, connectors = one read-only GET, SSH = `true`, Telegram = getMe."""
import json, shutil, subprocess, time
import httpx
from . import db, providers, vault

READ_PATHS = {"wordpress": "/wp/v2/users/me", "search_console": "/webmasters/v3/sites", "github": "/user",
              "ga4": None, "google_ads": None, "shopify": "/shop.json", "custom": None}


def _ai(rows):
    from . import cloudslots
    for s in cloudslots.slots():
        ok, msg = cloudslots.test(s)
        rows.append((f"Cloud slot {s['name']} ({s.get('label', '')})", "✅" if ok else "❌", msg))
    for p in providers.PROVIDERS:
        if p == "cloud":
            continue
        if not providers.available(p):
            rows.append(("AI " + providers.PROVIDERS[p]["label"], "—", "connect kora nai"))
            continue
        t = time.time()
        try:
            out, _, _ = providers.call(p, "Reply with the single word OK.", [{"role": "user", "content": "ping"}], 0)
            rows.append(("AI " + providers.PROVIDERS[p]["label"], "✅" if out.strip() else "⚠️", f"{providers.model_name(p)} · {time.time() - t:.1f}s · '{out.strip()[:20]}'"))
        except Exception as e:
            rows.append(("AI " + providers.PROVIDERS[p]["label"], "❌", f"{type(e).__name__}: {str(e)[:120]}"))


def _connectors(ctx, rows):
    from .tools import connect
    base_ws = ctx.ws_id
    for c in db.q("SELECT * FROM connectors"):
        ctx.ws_id = c["ws_id"] or base_ws
        path = READ_PATHS.get(c["preset"])
        if c["preset"] == "google_ads":
            cid = db.get_setting("gads_customer_id")
            path = f"/customers/{cid}" if cid else None
        if not path:
            rows.append((f"Connector {c['name']}", "⚠️", f"{c['preset']}: auto-test nai (key set: {', '.join(connect.public(c)['fields_set']) or 'kichu na'})"))
            continue
        r = str(connect.call(ctx, c["name"], "GET", path))
        ok = r.startswith("HTTP 2")
        rows.append((f"Connector {c['name']}", "✅" if ok else "❌", r.split("\n", 1)[0] + ("" if ok else " " + r[r.find("\n") + 1:][:120])))
    ctx.ws_id = base_ws


def _ssh(rows):
    from .tools import deploy
    deploy.ensure()
    for t in db.q("SELECT * FROM deploy_targets"):
        try:
            code, out = deploy._ssh(t, f"cd {t['remote_path']} && git rev-parse --short HEAD", timeout=40)
            rows.append((f"Deploy {t['name']}", "✅" if code == 0 else "❌", (out.strip().splitlines() or [""])[-1][:120]))
        except Exception as e:
            rows.append((f"Deploy {t['name']}", "❌", str(e)[:120]))


def _deps(rows):
    def mod(name, label, hint):
        try:
            __import__(name)
            rows.append((label, "✅", "installed"))
        except Exception:
            rows.append((label, "⚠️", hint))
    mod("playwright", "Browser (Playwright)", "pip install playwright && python -m playwright install chromium")
    mod("cryptography", "Encryption", "pip install cryptography")
    mod("pyautogui", "Desktop control", "pip install pyautogui mss pillow pyperclip (optional)")
    mod("edge_tts", "Voice (TTS)", "pip install edge-tts (optional)")
    for exe, label in (("git", "git"), ("claude", "Claude Code CLI (optional)"), ("ollama", "Ollama (optional)"), ("ffmpeg", "ffmpeg (optional)"), ("tailscale", "Tailscale (phone access, optional)")):
        rows.append((label, "✅" if shutil.which(exe) else "⚠️", shutil.which(exe) or "nai"))
    rows.append(("Secrets", "✅" if vault.status().startswith("✅") else "⚠️", vault.status()))
    tot, used, free = shutil.disk_usage(str(db.DATA))
    rows.append(("Disk", "✅" if free > 2e9 else "⚠️", f"{free / 1e9:.1f} GB free"))
    last = db.get_setting("last_backup")
    rows.append(("Backup", "✅" if last else "⚠️", f"last {last}" if last else "ekhono hoyni (raat 3 tay hoy)"))


def _telegram(rows):
    tok = db.get_setting("telegram_token")
    if not tok:
        rows.append(("Telegram bot", "—", "token nai"))
        return
    try:
        r = httpx.get(f"https://api.telegram.org/bot{tok}/getMe", timeout=15).json()
        paired = db.get_setting("telegram_chat_ids")
        rows.append(("Telegram bot", "✅" if r.get("ok") else "❌", f"@{r.get('result', {}).get('username', '?')} · " + ("paired" if paired else "pair kora hoyni")))
    except Exception as e:
        rows.append(("Telegram bot", "❌", type(e).__name__))


def _speed(rows):
    for p in providers.PROVIDERS:
        s = db.get_setting(f"speed_{p}")
        if s:
            rows.append((f"Speed {providers.PROVIDERS[p]['label']}", "✅" if float(s) < 10 else "⚠️", f"gorr {s}s proti uttor"))
    tps = db.get_setting("local_tps")
    if tps:
        slow = providers.local_is_slow()
        rows.append(("Local model speed", "⚠️" if slow else "✅", f"{tps} token/s" + (" — CPU te cholchhe (GPU nai): boro kaj cloud e jabe, local shudhu backup" if slow else "")))


def run(ctx):
    rows = []
    for part in (_ai, _speed, _deps, _telegram, _ssh):
        try:
            part(rows)
        except Exception as e:
            rows.append((part.__name__, "❌", str(e)[:120]))
    try:
        _connectors(ctx, rows)
    except Exception as e:
        rows.append(("connectors", "❌", str(e)[:120]))
    try:                                   # the real checks of the newer features on THIS machine (selftest.py)
        from . import selftest
        extra = selftest.collect(ctx)
        import json as _j
        db.set_setting("selftest_last", _j.dumps({"ts": time.time(), **selftest.summary(extra)}))
        rows += extra
    except Exception as e:
        rows.append(("selftest", "❌", str(e)[:120]))
    bad = sum(1 for r in rows if r[1] == "❌")
    warn = sum(1 for r in rows if r[1] == "⚠️")
    head = f"🩺 DreamOS doctor — {len(rows)} check · ❌ {bad} · ⚠️ {warn}"
    return head + "\n" + "\n".join(f"{s} {n}: {d}" for n, s, d in rows)
