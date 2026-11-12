"""Provider adapters. Keys are stored in data/dreamos.db (settings) and added later from the UI."""
import httpx
from . import db

PROVIDERS = {
    "claude": {"label": "Claude", "key": "key_anthropic", "model_key": "model_claude", "model_default": "claude-sonnet-5-5",
               "price": (2.0, 10.0)},  # Sonnet 5.5; Opus 5.5 = (4,20) via price_claude setting
    "openai": {"label": "GPT", "key": "key_openai", "model_key": "model_openai", "model_default": "gpt-4o-mini",
               "price": (0.15, 0.6)},
    "gemini": {"label": "Gemini", "key": "key_gemini", "model_key": "model_gemini", "model_default": "gemini-3.8-flash",
               "price": (0.3, 2.5)},
    "cloud": {"label": "Open cloud model", "key": "key_cloud", "model_key": "model_cloud", "model_default": "deepseek/deepseek-chat",
              "price": (0.5, 2.0)},  # any OpenAI-compatible cloud API (OpenRouter, DeepSeek, Moonshot/Kimi, Alibaba Qwen...); price via price_cloud "in,out"
    "local": {"label": "Local (Ollama)", "key": None, "model_key": "model_local", "model_default": "qwen2.5:7b",
              "price": (0.0, 0.0)},
}


def model_name(p):
    cfg = PROVIDERS[p]
    return db.get_setting(cfg["model_key"], cfg["model_default"])


def key(p, ws_id=0):
    """API key for a provider: the workspace's own key if it has one (client-paid), else the global key."""
    return db.get_setting_ws(ws_id, PROVIDERS[p]["key"])


def available(p, ws_id=0):
    if p == "local":
        return str(db.get_setting("local_enabled", "0")).strip().lower() in ("1", "on", "true", "yes", "hae", "ha")
    if p == "cloud":
        from . import cloudslots
        return bool(cloudslots.slots(ws_id))
    return bool(key(p, ws_id))


def vision(p):
    """Can this provider take images? (local only if a vision model is configured, e.g. llava / qwen2.5vl)"""
    if p == "local":
        return bool(db.get_setting("model_local_vision"))
    if p == "cloud":
        from . import cloudslots
        return any(s["vision"] for s in cloudslots.slots())
    return True


def est_cost(p, in_tok, out_tok):
    over = db.get_setting(f"price_{p}")  # optional override "in,out" USD per 1M tokens
    try:
        pi, po = [float(x) for x in over.split(",")] if over else PROVIDERS[p]["price"]
    except Exception:
        pi, po = PROVIDERS[p]["price"]
    return (in_tok * pi + out_tok * po) / 1_000_000


def rough_tokens(text):
    return max(1, len(text) // 4)


def _claude_msg(m):
    if not m.get("images"):
        return {"role": m["role"], "content": m["content"]}
    parts = [{"type": "image", "source": {"type": "base64", "media_type": i["mime"], "data": i["b64"]}} for i in m["images"]]
    return {"role": m["role"], "content": parts + [{"type": "text", "text": m["content"]}]}


def _openai_msg(m):
    if not m.get("images"):
        return {"role": m["role"], "content": m["content"]}
    parts = [{"type": "text", "text": m["content"]}] + [
        {"type": "image_url", "image_url": {"url": f"data:{i['mime']};base64,{i['b64']}"}} for i in m["images"]]
    return {"role": m["role"], "content": parts}


def _ollama_msg(m):
    d = {"role": m["role"], "content": m["content"]}
    if m.get("images"):
        d["images"] = [i["b64"] for i in m["images"]]
    return d


TASK_MODELS = ("code", "ads", "research", "write")   # per-task cloud model: setting model_cloud_<task>


def model_for(p, task=None):
    if p == "cloud" and task in TASK_MODELS and db.get_setting(f"model_cloud_{task}"):
        return db.get_setting(f"model_cloud_{task}")
    return model_name(p)


def call(p, system, messages, ws_id=0, task=None, model=None):
    """messages: [{'role','content', optional 'images':[{'mime','b64'}]}]. Returns (text, in_tok, out_tok).
    task: lets the open cloud provider use a different model per kind of work (code -> GLM, ads -> Kimi ...)."""
    name = model or model_for(p, task)
    if p == "local" and any(m.get("images") for m in messages) and db.get_setting("model_local_vision"):
        name = db.get_setting("model_local_vision")
    if p == "claude":
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=120, headers={
            "x-api-key": key("claude", ws_id), "anthropic-version": "2023-06-01"},
            json={"model": name, "max_tokens": 4096, "system": claude_system(system), "messages": [_claude_msg(m) for m in messages]})
        r.raise_for_status()
        d = r.json()
        text = "".join(b.get("text", "") for b in d["content"])
        return text, claude_in_tokens(d["usage"]), d["usage"]["output_tokens"]
    if p == "openai":
        r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=120,
                       headers={"Authorization": "Bearer " + key("openai", ws_id)},
                       json={"model": name, "messages": [{"role": "system", "content": system}] + [_openai_msg(m) for m in messages]})
        r.raise_for_status()
        d = r.json()
        return d["choices"][0]["message"]["content"], d["usage"]["prompt_tokens"], d["usage"]["completion_tokens"]
    if p == "gemini":
        contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}] + [{"inline_data": {"mime_type": i["mime"], "data": i["b64"]}} for i in m.get("images", [])]} for m in messages]
        quick = task in (None, "simple", "write", "report", "vision")
        if model:
            chain = [name]
        else:   # quick jobs (understand / classify / chat) start on the fast model; busy or slow model -> next Gemini model
            fast = db.get_setting("model_gemini_fast", "gemini-3.5-flash-lite") if task == "simple" and db.get_setting("main_provider", "auto") != "gemini" else ""
            chain = list(dict.fromkeys(m for m in (fast, name, "gemini-3.6-flash", "gemini-3.5-flash-lite") if m))
        wait = 45 if quick else 150
        last = None
        for nm in chain:
            body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents}
            lvl = db.get_setting("gemini_thinking", "auto")
            if lvl == "auto":                   # quick chat = little thinking (much faster); code/plans keep the model default
                lvl = "low" if (quick and "lite" not in nm) else ""
            if lvl in ("minimal", "low", "medium", "high") and nm.startswith("gemini-3"):
                body["generationConfig"] = {"thinkingConfig": {"thinkingLevel": lvl}}
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{nm}:generateContent"
            try:
                r = httpx.post(url, timeout=httpx.Timeout(wait, connect=10), headers={"x-goog-api-key": key("gemini", ws_id)}, json=body)
                if r.status_code == 400 and "generationConfig" in body:      # model does not accept that level: retry plain
                    body.pop("generationConfig")
                    r = httpx.post(url, timeout=httpx.Timeout(wait, connect=10), headers={"x-goog-api-key": key("gemini", ws_id)}, json=body)
            except httpx.TimeoutException:
                last = RuntimeError(f"Gemini {nm}: {wait}s e uttor dilo na (Google busy)")
                continue
            if r.status_code in (400, 404, 429, 500, 503) and nm != chain[-1]:   # 400: model takes another API (e.g. agent-only) -> next
                last = RuntimeError(f"Gemini {nm}: HTTP {r.status_code}")
                continue
            r.raise_for_status()
            d = r.json()
            text = "".join(pt.get("text", "") for pt in d["candidates"][0]["content"]["parts"] if not pt.get("thought"))
            u = d.get("usageMetadata", {})
            return text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0)
        raise last or RuntimeError("Gemini fail")
    if p == "cloud":
        from . import cloudslots
        return bool(cloudslots.slots(ws_id))
    return bool(key(p, ws_id))


def vision(p):
    """Can this provider take images? (local only if a vision model is configured, e.g. llava / qwen2.5vl)"""
    if p == "local":
        return bool(db.get_setting("model_local_vision"))
    if p == "cloud":
        from . import cloudslots
        return any(s["vision"] for s in cloudslots.slots())
    return True


def est_cost(p, in_tok, out_tok):
    over = db.get_setting(f"price_{p}")  # optional override "in,out" USD per 1M tokens
    try:
        pi, po = [float(x) for x in over.split(",")] if over else PROVIDERS[p]["price"]
    except Exception:
        pi, po = PROVIDERS[p]["price"]
    return (in_tok * pi + out_tok * po) / 1_000_000


def rough_tokens(text):
    return max(1, len(text) // 4)


def _claude_msg(m):
    if not m.get("images"):
        return {"role": m["role"], "content": m["content"]}
    parts = [{"type": "image", "source": {"type": "base64", "media_type": i["mime"], "data": i["b64"]}} for i in m["images"]]
    return {"role": m["role"], "content": parts + [{"type": "text", "text": m["content"]}]}


def _openai_msg(m):
    if not m.get("images"):
        return {"role": m["role"], "content": m["content"]}
    parts = [{"type": "text", "text": m["content"]}] + [
        {"type": "image_url", "image_url": {"url": f"data:{i['mime']};base64,{i['b64']}"}} for i in m["images"]]
    return {"role": m["role"], "content": parts}


def _ollama_msg(m):
    d = {"role": m["role"], "content": m["content"]}
    if m.get("images"):
        d["images"] = [i["b64"] for i in m["images"]]
    return d


TASK_MODELS = ("code", "ads", "research", "write")   # per-task cloud model: setting model_cloud_<task>


def model_for(p, task=None):
    if p == "cloud" and task in TASK_MODELS and db.get_setting(f"model_cloud_{task}"):
        return db.get_setting(f"model_cloud_{task}")
    return model_name(p)


def call(p, system, messages, ws_id=0, task=None, model=None):
    """messages: [{'role','content', optional 'images':[{'mime','b64'}]}]. Returns (text, in_tok, out_tok).
    task: lets the open cloud provider use a different model per kind of work (code -> GLM, ads -> Kimi ...)."""
    name = model or model_for(p, task)
    if p == "local" and any(m.get("images") for m in messages) and db.get_setting("model_local_vision"):
        name = db.get_setting("model_local_vision")
    if p == "claude":
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=120, headers={
            "x-api-key": key("claude", ws_id), "anthropic-version": "2023-06-01"},
            json={"model": name, "max_tokens": 4096, "system": claude_system(system), "messages": [_claude_msg(m) for m in messages]})
        r.raise_for_status()
        d = r.json()
        text = "".join(b.get("text", "") for b in d["content"])
        return text, claude_in_tokens(d["usage"]), d["usage"]["output_tokens"]
    if p == "openai":
        r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=120,
                       headers={"Authorization": "Bearer " + key("openai", ws_id)},
                       json={"model": name, "messages": [{"role": "system", "content": system}] + [_openai_msg(m) for m in messages]})
        r.raise_for_status()
        d = r.json()
        return d["choices"][0]["message"]["content"], d["usage"]["prompt_tokens"], d["usage"]["completion_tokens"]
    if p == "gemini":
        contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}] + [{"inline_data": {"mime_type": i["mime"], "data": i["b64"]}} for i in m.get("images", [])]} for m in messages]
        lvl = db.get_setting("gemini_thinking", "auto")
        if lvl == "auto":                       # chat + dev-loop steps = little thinking (fast); plans/research keep more
            lvl = "low" if task in (None, "simple", "write", "report", "vision", "code") else "medium"
        read_to = 60 if task in (None, "simple", "write", "vision") else 180
        chain = [name] + ([] if model else [x for x in ("gemini-3.6-flash", "gemini-3.5-flash-lite") if x != name])
        last = None
        for nm in chain:
            body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents}
            if lvl in ("minimal", "low", "medium", "high") and nm.startswith("gemini-3") and "lite" not in nm:
                body["generationConfig"] = {"thinkingConfig": {"thinkingLevel": lvl}}
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{nm}:generateContent"
            try:
                r = httpx.post(url, timeout=httpx.Timeout(read_to, connect=10), headers={"x-goog-api-key": key("gemini", ws_id)}, json=body)
                if r.status_code == 400 and "generationConfig" in body:      # model does not accept that level: retry plain
                    body.pop("generationConfig")
                    r = httpx.post(url, timeout=httpx.Timeout(read_to, connect=10), headers={"x-goog-api-key": key("gemini", ws_id)}, json=body)
            except httpx.TimeoutException:
                last = RuntimeError(f"Gemini {nm}: uttor dite deri ({read_to}s)")
                continue                          # slow / overloaded: next Gemini model
            if r.status_code in (404, 429, 500, 503) or (r.status_code == 400 and nm != chain[-1]):
                last = RuntimeError(f"Gemini {nm}: HTTP {r.status_code} {r.text[:160]}")
                continue
            if r.status_code in (401, 403):
                r.raise_for_status()
            r.raise_for_status()
            d = r.json()
            text = "".join(pt.get("text", "") for pt in d["candidates"][0]["content"]["parts"] if not pt.get("thought"))
            u = d.get("usageMetadata", {})
            return text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0)
        raise last or RuntimeError("Gemini fail")
    if p == "cloud":
        from . import cloudslots
        want = model or (db.get_setting(f"model_cloud_{task}") if task in TASK_MODELS else "") or None
        return cloudslots.call(system, messages, ws_id, want, need_vision=any(m.get("images") for m in messages), task=task)
    if p == "local" and db.get_setting("local_kind", "ollama") == "openai":
        # LM Studio (:1234), llama.cpp server (:8080), vLLM (:8000), Jan ... any OpenAI-compatible local server
        host = db.get_setting("local_host", "http://127.0.0.1:1234").rstrip("/")
        r = httpx.post(host + "/v1/chat/completions", timeout=300,
                       json={"model": name, "messages": [{"role": "system", "content": system}] + [_openai_msg(m) for m in messages]})
        r.raise_for_status()
        d = r.json()
        u = d.get("usage", {})
        return d["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
    if p == "local":
        host = db.get_setting("local_host", "http://127.0.0.1:11434")
        r = httpx.post(host + "/api/chat", timeout=300, json={
            "model": name, "stream": False, "messages": [{"role": "system", "content": system}] + [_ollama_msg(m) for m in messages]})
        r.raise_for_status()
        d = r.json()
        try:
            if d.get("eval_count") and d.get("eval_duration"):
                tps = d["eval_count"] / (d["eval_duration"] / 1e9)
                old = float(db.get_setting("local_tps", "0") or 0)
                db.set_setting("local_tps", f"{(tps if not old else old * 0.7 + tps * 0.3):.1f}")
        except Exception:
            pass
        return d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0)
    raise ValueError(p)


FALLBACK_ORDER = ("cloud", "claude", "gemini", "openai", "local")


def claude_system(system):
    """Prompt caching: a long, repeated system prompt (rules + skills) is cached by Anthropic, so the next calls pay a fraction for it."""
    if len(system or "") < 4000:
        return system
    return [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]


def claude_in_tokens(u):
    """Cost-equivalent input tokens: cache write ~1.25x, cache read ~0.1x of normal input."""
    return int(u.get("input_tokens", 0) + 1.25 * u.get("cache_creation_input_tokens", 0) + 0.1 * u.get("cache_read_input_tokens", 0))


# provider health: a provider that just failed because it is busy (503/429/timeout) is tried LAST for a short while,
# so the next questions go straight to a working AI instead of waiting for the busy one again
_busy = {}
BUSY_RE = r"(503|429|500|502|504|deri|timed? ?out|timeout|overload|unavailable|busy|uttor dilo na|khali)"


def mark_busy(p, err="", secs=90):
    import re as _re
    if _re.search(BUSY_RE, str(err), _re.I):
        _busy[p] = __import__("time").time() + secs


def is_busy(p):
    return _busy.get(p, 0) > __import__("time").time()


def healthy_first(order):
    """Keep the order, but busy providers go to the end (never dropped)."""
    return [p for p in order if not is_busy(p)] + [p for p in order if is_busy(p)]


def call_with_fallback(first, system, messages, ws_id=0, task=None):
    """Try `first`; if it fails (bad model name, limit, down), try the other connected providers.
    Returns (text, in_tok, out_tok, provider_used, notes)."""
    need_vision = any(m.get("images") for m in messages)
    order = healthy_first([first] + [p for p in FALLBACK_ORDER if p != first and available(p, ws_id) and (not need_vision or vision(p))])
    notes = []
    import time as _t
    for p in order:
        try:
            t0 = _t.time()
            text, it, ot = call(p, system, messages, ws_id, task)
            record_speed(p, _t.time() - t0)
            _busy.pop(p, None)
            return text, it, ot, p, notes
        except Exception as e:
            msg = str(e)
            if "🔒" not in msg:
                mark_busy(p, msg)
            hint = " (model naam ta ar nai — Settings e model bodlao)" if "404" in msg else ""
            notes.append(f"{PROVIDERS[p]['label']}: {msg[:120]}{hint}")
    from . import guard
    if notes and all("🔒" in x for x in notes):
        raise RuntimeError(guard.none_safe_message())
    raise RuntimeError("Kono AI uttor dite parlo na:\n" + "\n".join(notes))


def record_speed(p, secs):
    try:
        old = float(db.get_setting(f"speed_{p}", "0") or 0)
        db.set_setting(f"speed_{p}", f"{(secs if not old else old * 0.7 + secs * 0.3):.1f}")
    except Exception:
        pass


def local_is_slow():
    """CPU-only Ollama (no GPU) is slow with long prompts. Measured from real answers (tokens/sec, seconds per reply)."""
    tps = float(db.get_setting("local_tps", "0") or 0)
    secs = float(db.get_setting("speed_local", "0") or 0)
    forced = db.get_setting("local_speed", "auto")
    if forced in ("fast", "slow"):
        return forced == "slow"
    return (tps and tps < 12) or secs > 15


# ---------- gopon data guard: every AI call goes through it (see guard.py) ----------
_raw_call = call


def call(p, system, messages, ws_id=0, task=None, model=None):
    from . import guard, cloudslots
    system, messages, mapping, info = guard.prepare(p, system, messages, ws_id)
    tok = cloudslots.SAFE_ONLY.set(info["level"] == "private") if p == "cloud" else None
    try:
        text, it, ot = _raw_call(p, system, messages, ws_id, task, model)
    finally:
        if tok is not None:
            cloudslots.SAFE_ONLY.reset(tok)
    from . import privacy
    return privacy.unmask(text or "", mapping), it, ot
