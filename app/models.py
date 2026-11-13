"""Model picker: every model your connected APIs offer, and switch the one DreamOS uses.
Lists come live from each provider's own /models endpoint (cached 10 min), so new models show up without a DreamOS update.
Targets: claude, openai, gemini, gemini_fast, local, strong (saver brain), cloud:<slot name>."""
import json
import time
import re
import httpx
from . import db, providers

_cache = {}
TTL = 600


def targets(ws_id=0):
    from . import cloudslots, quality
    out = []
    for p in ("gemini", "claude", "openai", "local"):
        out.append({"target": p, "label": providers.PROVIDERS[p]["label"], "connected": providers.available(p, ws_id),
                    "current": providers.model_name(p)})
    if providers.available("gemini", ws_id):
        out.append({"target": "gemini_fast", "label": "Gemini (taratari chat)", "connected": True,
                    "current": db.get_setting("model_gemini_fast", "gemini-3.5-flash-lite")})
    for s in cloudslots.slots(ws_id):
        out.append({"target": f"cloud:{s['name']}", "label": f"Cloud: {s.get('label') or s['name']} ({s['name']})", "connected": True, "current": s["model"]})
    sp = quality.strong_provider(ws_id)
    if sp:
        out.append({"target": "strong", "label": f"Saver brain strong model ({providers.PROVIDERS[sp]['label']})", "connected": True,
                    "current": quality.strong_model(sp)})
    return out


def _fetch(target, ws_id):
    from . import cloudslots, quality
    if target in ("gemini", "gemini_fast"):
        r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1000},
                      headers={"x-goog-api-key": providers.key("gemini", ws_id)}, timeout=20)
        r.raise_for_status()
        return [m["name"].split("/", 1)[-1] for m in r.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
    if target == "strong":
        target = quality.strong_provider(ws_id) or ""
    if target == "claude":
        r = httpx.get("https://api.anthropic.com/v1/models", params={"limit": 1000}, timeout=20,
                      headers={"x-api-key": providers.key("claude", ws_id), "anthropic-version": "2023-06-01"})
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]
    if target == "openai":
        r = httpx.get("https://api.openai.com/v1/models", headers={"Authorization": "Bearer " + providers.key("openai", ws_id)}, timeout=20)
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", []) if not any(x in m["id"] for x in ("embedding", "whisper", "tts", "dall-e", "moderation"))]
    if target == "local":
        host = db.get_setting("local_host", "http://127.0.0.1:11434").rstrip("/")
        if db.get_setting("local_kind", "ollama") == "openai":
            r = httpx.get(host + "/v1/models", timeout=10)
            r.raise_for_status()
            return [m["id"] for m in r.json().get("data", [])]
        r = httpx.get(host + "/api/tags", timeout=10)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]
    if target.startswith("cloud:"):
        name = target.split(":", 1)[1]
        s = next((x for x in cloudslots.slots(ws_id) if x["name"] == name), None)
        if not s:
            raise RuntimeError("ei cloud slot nai")
        r = httpx.get(s["base"] + "/models", headers={"Authorization": "Bearer " + s["key"]}, timeout=20)
        r.raise_for_status()
        d = r.json()
        items = d.get("data", d if isinstance(d, list) else [])
        return [m["id"] if isinstance(m, dict) else str(m) for m in items]
    raise RuntimeError("ajana target")


KEY_SETTING = {"gemini": "key_gemini", "claude": "key_anthropic", "openai": "key_openai"}
KEY_HELP = {"gemini": "https://aistudio.google.com/apikey", "claude": "https://console.anthropic.com/settings/keys",
            "openai": "https://platform.openai.com/api-keys"}
KEY_SHAPE = {"gemini": re.compile(r"^AIza[0-9A-Za-z_\-]{20,}$"), "claude": re.compile(r"^sk-ant-[0-9A-Za-z_\-]{20,}$"),
             "openai": re.compile(r"^sk-[0-9A-Za-z_\-]{20,}$")}


def test_key(p, k):
    """Check a key against the provider before saving it. -> (ok, models_or_error, network_problem)."""
    k = (k or "").strip()
    try:
        if p == "gemini":
            r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1000}, headers={"x-goog-api-key": k}, timeout=20)
        elif p == "claude":
            r = httpx.get("https://api.anthropic.com/v1/models", params={"limit": 1000}, timeout=20, headers={"x-api-key": k, "anthropic-version": "2023-06-01"})
        elif p == "openai":
            r = httpx.get("https://api.openai.com/v1/models", headers={"Authorization": "Bearer " + k}, timeout=20)
        else:
            return False, "ajana provider", False
    except httpx.HTTPError as ex:
        return False, f"internet / server-e pouchate parlam na ({type(ex).__name__})", True
    if r.status_code in (400, 401, 403):
        return False, "key thik na (provider bollo: " + str(r.status_code) + ") — abar copy kore paste koro", False
    if r.status_code == 429:
        return True, [], False          # valid key, just rate-limited / out of quota right now
    if r.status_code >= 400:
        return False, f"provider error {r.status_code}", True
    d = r.json()
    if p == "gemini":
        return True, [m["name"].split("/", 1)[-1] for m in d.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])], False
    return True, [m["id"] for m in d.get("data", [])], False


def connect(p, k, ws_id=0):
    """Validate + save a provider key (global, or the workspace's own when ws_id>0). Never returns the key."""
    if p not in KEY_SETTING:
        return {"ok": False, "error": "ei provider-e key lage na"}
    k = re.sub(r"\s+", "", k or "")
    if len(k) < 20:
        return {"ok": False, "error": "puro key paste koro"}
    ok, res, net = test_key(p, k)
    if not ok and not net:
        return {"ok": False, "error": res}
    (db.set_setting_ws(ws_id, KEY_SETTING[p], k) if ws_id else db.set_setting(KEY_SETTING[p], k))
    _cache.pop((p, ws_id), None)
    if p == "gemini":
        _cache.pop(("gemini_fast", ws_id), None)
    warn = "" if KEY_SHAPE[p].match(k) else " (key-er shape ektu alada — kaj na korle abar dekho)"
    if not ok:
        return {"ok": True, "checked": False, "note": res + " — tobu save korlam, internet thik hole kaj korbe" + warn}
    return {"ok": True, "checked": True, "models": len(res), "note": f"✓ connect holo — {len(res)} ta model" + warn}


def disconnect(p, ws_id=0):
    if p in KEY_SETTING:
        (db.set_setting_ws(ws_id, KEY_SETTING[p], "") if ws_id else db.set_setting(KEY_SETTING[p], ""))
        _cache.pop((p, ws_id), None)
    return {"ok": True}


def list_models(target, ws_id=0, fresh=False):
    """-> (models, error)."""
    k = (target, ws_id)
    hit = _cache.get(k)
    if hit and not fresh and time.time() - hit[0] < TTL:
        return hit[1], ""
    try:
        ms = sorted(set(m for m in _fetch(target, ws_id) if m))
    except Exception as e:
        msg = str(e)
        for p in ("claude", "openai", "gemini"):
            kv = providers.key(p, ws_id) if providers.PROVIDERS[p]["key"] else ""
            if kv:
                msg = msg.replace(kv, "***")
        return [], msg[:200]
    _cache[k] = (time.time(), ms)
    return ms, ""


def set_model(target, model):
    model = (model or "").strip()
    if not model or len(model) > 150 or any(c.isspace() for c in model):
        raise ValueError("model naam thik na")
    from . import cloudslots
    keys = {"claude": "model_claude", "openai": "model_openai", "gemini": "model_gemini", "local": "model_local",
            "gemini_fast": "model_gemini_fast", "strong": "strong_model"}
    if target in keys:
        db.set_setting(keys[target], model)
        return True
    if target.startswith("cloud:"):
        name = target.split(":", 1)[1]
        if name == "main":
            db.set_setting("model_cloud", model)
            return True
        items = cloudslots._extra()
        for s in items:
            if s["name"] == name:
                s["model"] = model
                db.set_setting("cloud_slots", json.dumps(items))
                return True
    raise ValueError("ei target nai")


def command(arg, ws_id=0):
    """chat / Telegram: `model` (list), `model <target> <model>` (switch), `models <target>` (what is available)."""
    parts = (arg or "").split()
    ts = targets(ws_id)
    if len(parts) >= 2:
        t, m = parts[0].lower(), parts[1]
        try:
            set_model(t, m)
        except ValueError as e:
            return f"❌ {e}. Target: " + ", ".join(x["target"] for x in ts)
        return f"✅ {t} ekhon: {m}"
    if len(parts) == 1:
        ms, err = list_models(parts[0].lower(), ws_id)
        if err:
            return f"❌ List ana gelo na: {err}"
        return f"{parts[0]} e {len(ms)} ta model:\n" + "\n".join("• " + m for m in ms[:80]) + f"\n\nBodlate: `model {parts[0]} <naam>`"
    rows = [f"• {x['target']}: {x['current'] if x['connected'] else '(connect nai)'}" for x in ts]
    return ("🤖 Ekhon kon model:\n" + "\n".join(rows) +
            "\n\nKi ki model ache: `models gemini` (ba claude, openai, local, cloud:<slot>)\nBodlate: `model gemini gemini-3.6-flash`\n"
            "Shohoje: Control center > Models tab")
