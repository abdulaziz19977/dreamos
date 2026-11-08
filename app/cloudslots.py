"""Several OpenAI-compatible cloud AI accounts at once (Ollama Cloud, OpenRouter, Groq, Mistral, Together, DeepSeek ...).
They are tried in YOUR order; when one hits its free limit (429), is down (5xx/timeout) or the key is bad, DreamOS moves to
the next one by itself and keeps that slot on a short cooldown. Per-task models can name a slot: "groq@<model>".
Keys are stored encrypted (settings key_cloudslot_<name>)."""
import json, re, time
import httpx
from . import db

PRESETS = {
    "ollama": {"label": "Ollama Cloud", "base": "https://ollama.com/v1", "hint": "glm-5.3, kimi-k3, mimo-v2.6-pro, qwen3-coder:480b"},
    "openrouter": {"label": "OpenRouter", "base": "https://openrouter.ai/api/v1", "hint": "model id from openrouter.ai/models (free ones end in :free)"},
    "groq": {"label": "Groq", "base": "https://api.groq.com/openai/v1", "hint": "model id from console.groq.com/docs/models"},
    "mistral": {"label": "Mistral AI", "base": "https://api.mistral.ai/v1", "hint": "model id from docs.mistral.ai"},
    "together": {"label": "Together AI", "base": "https://api.together.xyz/v1", "hint": "model id from api.together.ai/models"},
    "custom": {"label": "Other (OpenAI-compatible)", "base": "", "hint": "base URL ending in /v1"},
}
NAME = re.compile(r"^[a-z0-9][a-z0-9\-]{0,20}$")
_cool = {}            # slot name -> until (epoch)
COOL_LIMIT, COOL_AUTH = 600, 3600


def _extra():
    try:
        return json.loads(db.get_setting("cloud_slots") or "[]")
    except Exception:
        return []


def slots(ws_id=0, include_cooling=True):
    """Ordered list. The old single 'Open cloud model' setting is the first slot ('main')."""
    out = []
    order = [s for s in (db.get_setting("cloud_slot_order") or "").split(",") if s]
    main_key = db.get_setting_ws(ws_id, "key_cloud")
    if main_key and db.get_setting("cloud_base"):
        out.append({"name": "main", "label": "Main", "base": db.get_setting("cloud_base").rstrip("/"), "model": db.get_setting("model_cloud", "deepseek/deepseek-chat"),
                    "vision": db.get_setting("cloud_vision", "0") == "1", "key": main_key})
    for s in _extra():
        k = db.get_setting(f"key_cloudslot_{s['name']}")
        if k and s.get("base") and s.get("model"):
            out.append({**s, "key": k, "vision": bool(s.get("vision"))})
    if order:
        out.sort(key=lambda s: order.index(s["name"]) if s["name"] in order else 999)
    if not include_cooling:
        now = time.time()
        out = [s for s in out if _cool.get(s["name"], 0) < now]
    return out


def public():
    now = time.time()
    return [{k: v for k, v in s.items() if k != "key"} | {"cooldown_s": max(0, int(_cool.get(s["name"], 0) - now))} for s in slots()]


def save(d):
    name = str(d.get("name", "")).strip().lower()
    if not NAME.match(name) or name == "main":
        raise ValueError("naam: chhoto hater a-z, 0-9, - (main chhara)")
    preset = d.get("preset") if d.get("preset") in PRESETS else "custom"
    base = (str(d.get("base") or "") or PRESETS[preset]["base"]).rstrip("/")
    if not re.match(r"^https://[^\s/]+", base):
        raise ValueError("base URL https:// diye")
    model = str(d.get("model", "")).strip()
    if not model:
        raise ValueError("model naam dao (" + PRESETS[preset]["hint"] + ")")
    items = [s for s in _extra() if s["name"] != name]
    items.append({"name": name, "label": PRESETS[preset]["label"], "preset": preset, "base": base, "model": model[:120], "vision": 1 if d.get("vision") else 0})
    db.set_setting("cloud_slots", json.dumps(items))
    if d.get("key"):
        db.set_setting(f"key_cloudslot_{name}", str(d["key"]).strip())
    return name


def remove(name):
    db.set_setting("cloud_slots", json.dumps([s for s in _extra() if s["name"] != name]))
    db.x("DELETE FROM settings WHERE key=?", (f"key_cloudslot_{name}",))


def set_order(names):
    db.set_setting("cloud_slot_order", ",".join(n for n in names if NAME.match(n)))


def _post(slot, model, system, messages):
    from .providers import _openai_msg
    r = httpx.post(slot["base"] + "/chat/completions", timeout=300, headers={"Authorization": "Bearer " + slot["key"]},
                   json={"model": model, "messages": [{"role": "system", "content": system}] + [_openai_msg(m) for m in messages]})
    r.raise_for_status()
    d = r.json()
    u = d.get("usage", {}) or {}
    return d["choices"][0]["message"]["content"] or "", u.get("prompt_tokens", 0), u.get("completion_tokens", 0)


def call(system, messages, ws_id=0, want=None, need_vision=False):
    """want: None | "<model>" (for the first slot) | "<slot>@<model>". Fails over through the other slots."""
    pref_slot, pref_model = None, None
    if want and "@" in want:
        pref_slot, pref_model = want.split("@", 1)
    elif want:
        pref_model = want
    order = slots(ws_id)
    if need_vision:
        order = [s for s in order if s["vision"]] or order
    if pref_slot:
        order.sort(key=lambda s: 0 if s["name"] == pref_slot else 1)
    if not order:
        raise RuntimeError("Kono cloud slot set kora nai")
    now, last, tried = time.time(), None, 0
    for i, s in enumerate(order):
        if _cool.get(s["name"], 0) > now and i < len(order) - 1:
            continue
        mine = (pref_slot and s["name"] == pref_slot) or (not pref_slot and s is order[0])
        model = pref_model if (pref_model and mine) else s["model"]
        tried += 1
        try:
            out = _post(s, model, system, messages)
            _cool.pop(s["name"], None)
            return out
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            _cool[s["name"]] = time.time() + (COOL_AUTH if code in (401, 403) else COOL_LIMIT)
            last = RuntimeError(f"{s['name']}: HTTP {code} {e.response.text[:160]}")
        except Exception as e:
            _cool[s["name"]] = time.time() + COOL_LIMIT
            last = RuntimeError(f"{s['name']}: {type(e).__name__}")
    raise last or RuntimeError("cloud slot fail")


def test(s):
    t = time.time()
    try:
        out, _, _ = _post(s, s["model"], "Reply with the single word OK.", [{"role": "user", "content": "ping"}])
        return True, f"{s['model']} · {time.time() - t:.1f}s · '{out.strip()[:15]}'"
    except httpx.HTTPStatusError as e:
        return False, f"HTTP {e.response.status_code} {e.response.text[:100]}"
    except Exception as e:
        return False, type(e).__name__
