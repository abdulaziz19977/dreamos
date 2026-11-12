"""Streaming answers (words appear while the AI is still writing — like ChatGPT/Gemini).
stream(provider, ...) yields text chunks; stream_with_fallback tries the next connected AI if one fails BEFORE the first word.
Gemini: fast model for quick chat + automatic model fallback (busy 503 / closed 404) before leaving Gemini."""
import json
import httpx
from . import db, providers

GEMINI_FALLBACK = ("gemini-3.6-flash", "gemini-3.5-flash-lite")
QUICK = (None, "simple", "write", "report", "vision")


def _sse_lines(resp):
    for line in resp.iter_lines():
        if line and line.startswith("data:"):
            yield line[5:].strip()


def gemini_models(task):
    main = providers.model_for("gemini", task)
    fast = db.get_setting("model_gemini_fast", "gemini-3.5-flash-lite")
    pinned = db.get_setting("main_provider", "auto") == "gemini"   # he picked this exact model in the top bar: use it for everything
    first = fast if (task in QUICK and fast and not pinned) else main
    out = []
    for m in (first, main) + GEMINI_FALLBACK:
        if m and m not in out:
            out.append(m)
    return out


def _gemini(system, messages, ws_id, task):
    """Chat is interactive: little thinking, and if a model sends nothing within FIRST_WAIT seconds (overloaded),
    the next Gemini model is tried right away instead of waiting 90s."""
    contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}] +
                 [{"inline_data": {"mime_type": i["mime"], "data": i["b64"]}} for i in m.get("images", [])]} for m in messages]
    first_wait = float(db.get_setting("gemini_first_wait", "25") or 25)
    last = None
    for model in gemini_models(task):
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents}
        lvl = db.get_setting("gemini_thinking", "auto")
        if lvl == "auto":                   # chat = little thinking (fast); lite models already think minimally
            lvl = "" if "lite" in model else "low"
        if lvl in ("minimal", "low", "medium", "high") and model.startswith("gemini-3"):
            body["generationConfig"] = {"thinkingConfig": {"thinkingLevel": lvl}}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
        got = False
        try:
            with httpx.stream("POST", url, json=body, timeout=httpx.Timeout(connect=10, read=first_wait, write=30, pool=10),
                              headers={"x-goog-api-key": providers.key("gemini", ws_id)}) as r:
                if r.status_code >= 400:
                    r.read()
                    last = RuntimeError(f"Gemini {model}: HTTP {r.status_code}")
                    if r.status_code in (401, 403):
                        break         # bad key: other Gemini models won't help
                    continue          # busy / closed model / unsupported setting -> next Gemini model
                for data in _sse_lines(r):
                    try:
                        d = json.loads(data)
                        txt = "".join(p.get("text", "") for p in d["candidates"][0]["content"].get("parts", []) if not p.get("thought"))
                    except Exception:
                        txt = ""
                    if txt:
                        got = True
                        yield txt
                if got:
                    return
                last = RuntimeError(f"Gemini {model}: khali uttor")
        except httpx.HTTPError as e:
            if got:                   # already showing words: don't restart with another model (would repeat text)
                raise RuntimeError(f"Gemini {model}: {type(e).__name__}")
            last = RuntimeError(f"Gemini {model}: {'uttor dite deri korchhe (' + str(int(first_wait)) + 's)' if isinstance(e, httpx.TimeoutException) else type(e).__name__}")
            if isinstance(e, httpx.TimeoutException) and providers.available("cloud", ws_id):
                break         # Google is slow right now: a free cloud slot (Groq …) answers faster than the next Gemini model
    raise last or RuntimeError("Gemini fail")


def _openai_like(url, key, model, system, messages):
    body = {"model": model, "stream": True, "messages": [{"role": "system", "content": system}] + [providers._openai_msg(m) for m in messages]}
    with httpx.stream("POST", url, json=body, timeout=httpx.Timeout(120, connect=10), headers={"Authorization": "Bearer " + key}) as r:
        if r.status_code >= 400:
            r.read()
            raise RuntimeError(f"HTTP {r.status_code} {r.text[:150]}")
        for data in _sse_lines(r):
            if data == "[DONE]":
                return
            try:
                txt = json.loads(data)["choices"][0].get("delta", {}).get("content") or ""
            except Exception:
                txt = ""
            if txt:
                yield txt


def _cloud(system, messages, ws_id, task):
    from . import cloudslots
    import time
    want = db.get_setting(f"model_cloud_{task}") if task in providers.TASK_MODELS else ""
    pref_slot, pref_model = (want.split("@", 1) if "@" in (want or "") else (None, want or None))
    order = cloudslots.ordered(ws_id, task, any(m.get("images") for m in messages))
    if pref_slot:
        order.sort(key=lambda s: 0 if s["name"] == pref_slot else 1)
    last = None
    for i, s in enumerate(order):
        if (cloudslots._cool.get(s["name"], 0) > time.time() or cloudslots.used_up(s)) and i < len(order) - 1:
            continue
        model = pref_model if (pref_model and ((pref_slot and s["name"] == pref_slot) or (not pref_slot and s is order[0]))) else s["model"]
        got, n = False, 0
        try:
            for t in _openai_like(s["base"] + "/chat/completions", s["key"], model, system, messages):
                got = True
                n += len(t)
                yield t
            if got:
                cloudslots._cool.pop(s["name"], None)
                cloudslots.record(s["name"], (sum(len(m.get("content") or "") for m in messages) + len(system) + n) // 3)
                return
        except Exception as e:
            if got:
                raise
            import re as _re
            m = _re.search(r"HTTP (\d{3})", str(e))
            cloudslots.rest(s["name"], None, int(m.group(1)) if m else 0)
            last = RuntimeError(f"{s['name']}: {e}")
    raise last or RuntimeError("cloud fail")


def _claude(system, messages, ws_id, task):
    body = {"model": providers.model_for("claude", task), "max_tokens": 4096, "stream": True, "system": providers.claude_system(system),
            "messages": [providers._claude_msg(m) for m in messages]}
    with httpx.stream("POST", "https://api.anthropic.com/v1/messages", json=body, timeout=httpx.Timeout(120, connect=10),
                      headers={"x-api-key": providers.key("claude", ws_id), "anthropic-version": "2023-06-01"}) as r:
        if r.status_code >= 400:
            r.read()
            raise RuntimeError(f"HTTP {r.status_code}")
        for data in _sse_lines(r):
            try:
                d = json.loads(data)
            except Exception:
                continue
            if d.get("type") == "content_block_delta":
                t = d.get("delta", {}).get("text")
                if t:
                    yield t


def _local(system, messages, ws_id, task):
    name = providers.model_for("local", task)
    host = db.get_setting("local_host", "http://127.0.0.1:11434")
    body = {"model": name, "stream": True, "messages": [{"role": "system", "content": system}] + [providers._ollama_msg(m) for m in messages]}
    with httpx.stream("POST", host + "/api/chat", json=body, timeout=httpx.Timeout(300, connect=10)) as r:
        if r.status_code >= 400:
            r.read()
            raise RuntimeError(f"HTTP {r.status_code}")
        for line in r.iter_lines():
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            t = (d.get("message") or {}).get("content")
            if t:
                yield t
            if d.get("done") and d.get("eval_count") and d.get("eval_duration"):
                try:
                    db.set_setting("local_tps", f"{d['eval_count'] / (d['eval_duration'] / 1e9):.1f}")
                except Exception:
                    pass


def stream(p, system, messages, ws_id=0, task=None):
    if p == "gemini":
        return _gemini(system, messages, ws_id, task)
    if p == "cloud":
        return _cloud(system, messages, ws_id, task)
    if p == "claude":
        return _claude(system, messages, ws_id, task)
    if p == "openai":
        return _openai_like("https://api.openai.com/v1/chat/completions", providers.key("openai", ws_id), providers.model_for("openai", task), system, messages)
    if p == "local":
        return _local(system, messages, ws_id, task)
    raise ValueError(p)


def stream_with_fallback(first, system, messages, ws_id=0, task=None, short_system=None, status=None):
    """Yields text chunks. status(dict) gets 'provider' and 'notes'. Falls back only before the first chunk."""
    import time
    need_vision = any(m.get("images") for m in messages)
    order = providers.healthy_first([first] + [p for p in providers.FALLBACK_ORDER if p != first and providers.available(p, ws_id) and (not need_vision or providers.vision(p))])
    if "local" in order and order[0] != "local" and providers.local_is_slow():
        order = [p for p in order if p != "local"] + ["local"]
    status = status if status is not None else {}
    status["notes"] = []
    for p in order:
        sysmsg = short_system if (p == "local" and short_system) else system
        msgs = messages[-4:] if p == "local" else messages
        t0, got = time.time(), False
        tok = None
        try:
            from . import guard, cloudslots
            sysmsg, msgs, mapping, info = guard.prepare(p, sysmsg, msgs, ws_id)     # gopon data guard (see guard.py)
            if guard.note(info) and guard.note(info) not in status.get("guard", ""):
                status["guard"] = guard.note(info)
            tok = cloudslots.SAFE_ONLY.set(info["level"] == "private") if p == "cloud" else None
            for chunk in guard.unmask_stream(stream(p, sysmsg, msgs, ws_id, task), mapping):
                if not got:
                    status["provider"], status["first_s"] = p, round(time.time() - t0, 1)
                got = True
                yield chunk
            if got:
                providers.record_speed(p, time.time() - t0)
                providers._busy.pop(p, None)
                return
            status["notes"].append(f"{providers.PROVIDERS[p]['label']}: khali uttor")
        except Exception as e:
            if got:
                yield f"\n\n(⚠️ uttor majhe theme gelo: {str(e)[:120]})"
                return
            if "🔒" not in str(e):
                providers.mark_busy(p, str(e))
            status["notes"].append(f"{providers.PROVIDERS[p]['label']}: {str(e)[:140]}")
        finally:
            if tok is not None:
                try:
                    cloudslots.SAFE_ONLY.reset(tok)
                except ValueError:
                    pass
    from . import guard
    if status["notes"] and all("🔒" in x for x in status["notes"]):
        raise RuntimeError(guard.none_safe_message())
    raise RuntimeError("Kono AI uttor dite parlo na:\n" + "\n".join(status["notes"]))
