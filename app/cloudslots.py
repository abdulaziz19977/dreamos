"""Several OpenAI-compatible cloud AI accounts at once (Ollama Cloud, OpenRouter, Groq, Mistral, Together, DeepSeek ...).
They are tried in YOUR order; when one hits its free limit (429), is down (5xx/timeout) or the key is bad, DreamOS moves to
the next one by itself and keeps that slot on a short cooldown. Per-task models can name a slot: "groq@<model>".
Keys are stored encrypted (settings key_cloudslot_<name>)."""
import contextvars, json, re, time
import httpx
from . import db

PRESETS = {
    # free stack (Nov 2026): what each is best at, its free daily limit and whether free prompts may be used for training
    "groq": {"label": "Groq", "base": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b",
             "hint": "openai/gpt-oss-120b · openai/gpt-oss-20b · qwen/qwen3.8-27b (console.groq.com/docs/models)",
             "roles": {"simple": 0, "report": 1, "write": 1, "ads": 2, "research": 2, "strategy": 2, "code": 2, "action": 2},
             "rpd": 1000, "tpd": 200000, "trains": False, "fast": True, "signup": "https://console.groq.com/keys",
             "good": "Shob theke druto. Gemini busy hole chat, report; mic-er kotha lekhay (Whisper, din-e 8 ghonta free)."},
    "zai": {"label": "Z.ai (GLM)", "base": "https://api.z.ai/api/paas/v4", "model": "glm-4.7-flash",
            "hint": "glm-4.7-flash (free) · glm-4.6v-flash (chobi bujhe, free)",
            "roles": {"code": 0, "strategy": 1, "research": 1, "write": 1, "ads": 1, "report": 2, "simple": 2, "action": 2},
            "rpd": 1000, "tpd": 0, "trains": None, "concurrency": 1, "signup": "https://z.ai/manage-apikey/apikey-list",
            "good": "Free coding model (200K context): website/app/code-er kaj, Gemini-r quota bachay."},
    "cloudflare": {"label": "Cloudflare Workers AI", "base": "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1",
                   "model": "@cf/google/gemma-4-26b-a4b-it", "needs_account": True,
                   "hint": "@cf/google/gemma-4-26b-a4b-it · @cf/meta/llama-4-scout-17b-16e-instruct (chobi) · @cf/openai/gpt-oss-120b",
                   "roles": {"simple": 1, "report": 1, "write": 2, "ads": 3, "research": 3, "strategy": 3, "code": 3, "action": 3},
                   "rpd": 300, "tpd": 0, "trains": False, "signup": "https://dash.cloudflare.com/profile/api-tokens",
                   "good": "Din-e 10,000 Neuron free (~300 choto chat), data train kore na, byabsar kaje OK. Extra backup."},
    "openrouter": {"label": "OpenRouter", "base": "https://openrouter.ai/api/v1", "model": "z-ai/glm-4.7-flash:free",
                   "hint": "model id from openrouter.ai/models (free ones end in :free)",
                   "roles": {}, "rpd": 50, "tpd": 0, "trains": None, "signup": "https://openrouter.ai/keys",
                   "good": "Din-e 50 request free (ekbar $10 dile 1,000). Shesh backup."},
    "muse": {"label": "Meta Muse Wonder", "base": "https://api.meta.ai/v1", "model": "muse-wonder-1.0",
             "hint": "muse-wonder-1.0 (1M context; Wonder Full shudhu Muse Code app-e, API-te nai)",
             "roles": {"code": 0, "strategy": 0.5, "research": 3, "ads": 3, "write": 4, "report": 4, "simple": 5, "action": 3},
             "rpd": 0, "tpd": 0, "trains": False, "slow": True, "signup": "https://dev.meta.ai",
             "good": "Boro code / build kaj-e khub bhalo (DeepSWE-e Opus 5.5-er upore), 1M context. Dhir (~30 sec por uttor shuru), tai chat / voice-e "
                     "use hoy na; tottho-r kaje bhul beshi, tai research-e shesh-e. API-te tomar data train kore na."},
    "ollama": {"label": "Ollama Cloud", "base": "https://ollama.com/v1", "hint": "glm-5.3, kimi-k3, mimo-v2.6-pro, qwen3-coder:480b"},
    "mistral": {"label": "Mistral AI", "base": "https://api.mistral.ai/v1", "model": "mistral-small-latest", "hint": "mistral-small-latest · codestral-latest (docs.mistral.ai)",
                "roles": {"code": 1}, "trains": None},
    "together": {"label": "Together AI", "base": "https://api.together.xyz/v1", "hint": "model id from api.together.ai/models"},
    "custom": {"label": "Other (OpenAI-compatible)", "base": "", "hint": "base URL ending in /v1"},
}
FREE = ("groq", "zai", "cloudflare", "openrouter")
FEATURED = ("muse",) + FREE          # cards on Control center -> Cloud AI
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
    if "{account}" in base:
        acc = str(d.get("account", "")).strip()
        if not re.fullmatch(r"[0-9a-f]{32}", acc):
            raise ValueError("Cloudflare Account ID dao (dash.cloudflare.com-e dan pashe, 32 okkhor)")
        base = base.replace("{account}", acc)
    if not re.match(r"^https://[^\s/]+", base):
        raise ValueError("base URL https:// diye")
    model = str(d.get("model", "")).strip() or PRESETS[preset].get("model", "")
    if not model:
        raise ValueError("model naam dao (" + PRESETS[preset]["hint"] + ")")
    items = [s for s in _extra() if s["name"] != name]
    old = next((s for s in _extra() if s["name"] == name), {})
    items.append({"name": name, "label": PRESETS[preset]["label"], "preset": preset, "base": base, "model": model[:120], "vision": 1 if d.get("vision") else 0,
                  "trusted": 1 if d.get("trusted", old.get("trusted")) else 0})
    db.set_setting("cloud_slots", json.dumps(items))
    if d.get("key"):
        db.set_setting(f"key_cloudslot_{name}", str(d["key"]).strip())
    return name


def remove(name):
    db.set_setting("cloud_slots", json.dumps([s for s in _extra() if s["name"] != name]))
    db.x("DELETE FROM settings WHERE key=?", (f"key_cloudslot_{name}",))


def set_trusted(name, on):
    """You say this slot is your own paid account that does not keep / train on prompts: gopon work may use it."""
    if name == "main":
        db.set_setting("cloud_main_trusted", "1" if on else "0"); return
    items = _extra()
    for s in items:
        if s["name"] == name:
            s["trusted"] = 1 if on else 0
    db.set_setting("cloud_slots", json.dumps(items))


def set_order(names):
    db.set_setting("cloud_slot_order", ",".join(n for n in names if NAME.match(n)))


# ---------- free stack: daily usage per slot, task-aware order ----------
_use = {}
SAFE_ONLY = contextvars.ContextVar("safe_only", default=False)    # set by guard for gopon work: only trusted slots


def _today():
    return time.strftime("%Y-%m-%d", time.gmtime())


def _usage():
    if _use.get("day") != _today():
        try:
            saved = json.loads(db.get_setting("cloud_usage") or "{}")
        except Exception:
            saved = {}
        _use.clear()
        _use.update(saved if saved.get("day") == _today() else {"day": _today(), "slots": {}})
        _use.setdefault("slots", {})
    return _use


def record(name, tokens):
    u = _usage()
    s = u["slots"].setdefault(name, {"req": 0, "tok": 0})
    s["req"] += 1
    s["tok"] += int(tokens or 0)
    try:
        db.set_setting("cloud_usage", json.dumps(u))
    except Exception:
        pass


def limits(slot):
    p = PRESETS.get(slot.get("preset") or "", {})
    return p.get("rpd") or 0, p.get("tpd") or 0


def used_up(slot):
    """True when today's free limit of this slot is (almost) used: skip it until the next day instead of hitting 429s."""
    rpd, tpd = limits(slot)
    u = _usage()["slots"].get(slot["name"], {})
    return bool((rpd and u.get("req", 0) >= rpd * 0.97) or (tpd and u.get("tok", 0) >= tpd * 0.97))


def role(slot, task):
    p = PRESETS.get(slot.get("preset") or "", {})
    if "roles" not in p:
        return 0.5                                  # your own (often paid, strong) model: first, in your order
    return p["roles"].get(task or "write", 2.5)


def ordered(ws_id=0, task=None, need_vision=False):
    """Slots in the best order for this task: good-at-this-task first, your order breaks ties; resting or used-up slots go last."""
    base = slots(ws_id)
    if SAFE_ONLY.get():
        from . import guard
        base = [s for s in base if guard.slot_trusted(s)]
    if need_vision:
        base = [s for s in base if s["vision"]] or base
    if db.get_setting("cloud_auto_order", "1") != "1":
        return base
    now = time.time()
    idx = {s["name"]: i for i, s in enumerate(base)}
    return sorted(base, key=lambda s: (_cool.get(s["name"], 0) > now or used_up(s), role(s, task), idx[s["name"]]))


def rest(slot_name, resp=None, code=0):
    secs = COOL_AUTH if code in (401, 403) else COOL_LIMIT
    try:
        ra = resp.headers.get("retry-after") if resp is not None else None
        if ra and code == 429:
            secs = min(max(int(float(ra)), 5), 3600)
    except Exception:
        pass
    _cool[slot_name] = time.time() + secs


def public_usage():
    u = _usage()["slots"]
    out = {}
    for s in slots():
        rpd, tpd = limits(s)
        x = u.get(s["name"], {})
        out[s["name"]] = {"req": x.get("req", 0), "tok": x.get("tok", 0), "rpd": rpd, "tpd": tpd, "used_up": used_up(s)}
    return out


def free_only(ws_id=0):
    """All connected cloud slots are free-tier presets (no paid/custom model of yours)."""
    ss = slots(ws_id)
    return bool(ss) and all(s.get("preset") in FREE for s in ss)


def key_for(preset):
    """API key of the first slot made from a preset (e.g. Groq Whisper uses the Groq slot's key)."""
    for s in slots():
        if s.get("preset") == preset or (preset == "groq" and "api.groq.com" in s.get("base", "")):
            return s["key"]
    return ""


def _post(slot, model, system, messages):
    from .providers import _openai_msg
    r = httpx.post(slot["base"] + "/chat/completions", timeout=300, headers={"Authorization": "Bearer " + slot["key"]},
                   json={"model": model, "messages": [{"role": "system", "content": system}] + [_openai_msg(m) for m in messages]})
    r.raise_for_status()
    d = r.json()
    u = d.get("usage", {}) or {}
    return d["choices"][0]["message"]["content"] or "", u.get("prompt_tokens", 0), u.get("completion_tokens", 0)


def call(system, messages, ws_id=0, want=None, need_vision=False, task=None):
    """want: None | "<model>" (for the first slot) | "<slot>@<model>". Fails over through the other slots (task-aware order)."""
    pref_slot, pref_model = None, None
    if want and "@" in want:
        pref_slot, pref_model = want.split("@", 1)
    elif want:
        pref_model = want
    order = ordered(ws_id, task, need_vision)
    if pref_slot:
        order.sort(key=lambda s: 0 if s["name"] == pref_slot else 1)
    if not order:
        raise RuntimeError("Kono safe cloud slot nai (gopon kaj)" if SAFE_ONLY.get() else "Kono cloud slot set kora nai")
    last = None
    for i, s in enumerate(order):
        now = time.time()
        if (_cool.get(s["name"], 0) > now or used_up(s)) and i < len(order) - 1:
            continue
        mine = (pref_slot and s["name"] == pref_slot) or (not pref_slot and s is order[0])
        model = pref_model if (pref_model and mine) else s["model"]
        try:
            out = _post(s, model, system, messages)
            _cool.pop(s["name"], None)
            record(s["name"], out[1] + out[2])
            return out
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            rest(s["name"], e.response, code)
            last = RuntimeError(f"{s['name']}: HTTP {code} {e.response.text[:160]}")
        except Exception as e:
            rest(s["name"])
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
