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
            json={"model": name, "max_tokens": 4096, "system": system, "messages": [_claude_msg(m) for m in messages]})
        r.raise_for_status()
        d = r.json()
        text = "".join(b.get("text", "") for b in d["content"])
        return text, d["usage"]["input_tokens"], d["usage"]["output_tokens"]
    if p == "openai":
        r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=120,
                       headers={"Authorization": "Bearer " + key("openai", ws_id)},
                       json={"model": name, "messages": [{"role": "system", "content": system}] + [_openai_msg(m) for m in messages]})
        r.raise_for_status()
        d = r.json()
        return d["choices"][0]["message"]["content"], d["usage"]["prompt_tokens"], d["usage"]["completion_tokens"]
    if p == "gemini":
        contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}] + [{"inline_data": {"mime_type": i["mime"], "data": i["b64"]}} for i in m.get("images", [])]} for m in messages]
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent", timeout=120,
                       headers={"x-goog-api-key": key("gemini", ws_id)},
                       json={"systemInstruction": {"parts": [{"text": system}]}, "contents": contents})
        r.raise_for_status()
        d = r.json()
        text = "".join(pt.get("text", "") for pt in d["candidates"][0]["content"]["parts"])
        u = d.get("usageMetadata", {})
        return text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0)
    if p == "cloud":
        from . import cloudslots
        want = model or (db.get_setting(f"model_cloud_{task}") if task in TASK_MODELS else "") or None
        return cloudslots.call(system, messages, ws_id, want, need_vision=any(m.get("images") for m in messages))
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
        return d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0)
    raise ValueError(p)


FALLBACK_ORDER = ("cloud", "claude", "gemini", "openai", "local")


def call_with_fallback(first, system, messages, ws_id=0, task=None):
    """Try `first`; if it fails (bad model name, limit, down), try the other connected providers.
    Returns (text, in_tok, out_tok, provider_used, notes)."""
    need_vision = any(m.get("images") for m in messages)
    order = [first] + [p for p in FALLBACK_ORDER if p != first and available(p, ws_id) and (not need_vision or vision(p))]
    notes = []
    for p in order:
        try:
            text, it, ot = call(p, system, messages, ws_id, task)
            return text, it, ot, p, notes
        except Exception as e:
            msg = str(e)
            hint = " (model naam ta ar nai — Settings e model bodlao)" if "404" in msg else ""
            notes.append(f"{PROVIDERS[p]['label']}: {msg[:120]}{hint}")
    raise RuntimeError("Kono AI uttor dite parlo na:\n" + "\n".join(notes))
