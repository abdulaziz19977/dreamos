"""Provider adapters. Keys are stored in data/dreamos.db (settings) and added later from the UI."""
import httpx
from . import db

PROVIDERS = {
    "claude": {"label": "Claude", "key": "key_anthropic", "model_key": "model_claude", "model_default": "claude-sonnet-5-5",
               "price": (3.0, 15.0)},
    "openai": {"label": "GPT", "key": "key_openai", "model_key": "model_openai", "model_default": "gpt-4o-mini",
               "price": (0.15, 0.6)},
    "gemini": {"label": "Gemini", "key": "key_gemini", "model_key": "model_gemini", "model_default": "gemini-2.5-flash",
               "price": (0.3, 2.5)},
    "local": {"label": "Local (Ollama)", "key": None, "model_key": "model_local", "model_default": "qwen2.5:7b",
              "price": (0.0, 0.0)},
}


def model_name(p):
    cfg = PROVIDERS[p]
    return db.get_setting(cfg["model_key"], cfg["model_default"])


def available(p):
    if p == "local":
        return db.get_setting("local_enabled", "0") == "1"
    return bool(db.get_setting(PROVIDERS[p]["key"]))


def est_cost(p, in_tok, out_tok):
    pi, po = PROVIDERS[p]["price"]
    return (in_tok * pi + out_tok * po) / 1_000_000


def rough_tokens(text):
    return max(1, len(text) // 4)


def call(p, system, messages):
    """messages: [{'role','content'}]. Returns (text, in_tok, out_tok)."""
    name = model_name(p)
    if p == "claude":
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=120, headers={
            "x-api-key": db.get_setting("key_anthropic"), "anthropic-version": "2023-06-01"},
            json={"model": name, "max_tokens": 4096, "system": system, "messages": messages})
        r.raise_for_status()
        d = r.json()
        text = "".join(b.get("text", "") for b in d["content"])
        return text, d["usage"]["input_tokens"], d["usage"]["output_tokens"]
    if p == "openai":
        r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=120,
                       headers={"Authorization": "Bearer " + db.get_setting("key_openai")},
                       json={"model": name, "messages": [{"role": "system", "content": system}] + messages})
        r.raise_for_status()
        d = r.json()
        return d["choices"][0]["message"]["content"], d["usage"]["prompt_tokens"], d["usage"]["completion_tokens"]
    if p == "gemini":
        contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]} for m in messages]
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent", timeout=120,
                       headers={"x-goog-api-key": db.get_setting("key_gemini")},
                       json={"systemInstruction": {"parts": [{"text": system}]}, "contents": contents})
        r.raise_for_status()
        d = r.json()
        text = "".join(pt.get("text", "") for pt in d["candidates"][0]["content"]["parts"])
        u = d.get("usageMetadata", {})
        return text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0)
    if p == "local":
        host = db.get_setting("local_host", "http://127.0.0.1:11434")
        r = httpx.post(host + "/api/chat", timeout=300, json={
            "model": name, "stream": False, "messages": [{"role": "system", "content": system}] + messages})
        r.raise_for_status()
        d = r.json()
        return d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0)
    raise ValueError(p)
