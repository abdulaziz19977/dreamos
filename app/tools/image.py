"""Cloud image generation (OpenAI Images or Gemini). Costs API credit -> needs the 'ai.generate' permission every session.
Written against the public API docs; model names are settings because they change often. Needs a real key to verify."""
import base64, time, re
import httpx
from .. import db

IMG = db.DATA / "images"


def _save(b64, ext="png"):
    IMG.mkdir(parents=True, exist_ok=True)
    name = f"img-{int(time.time())}.{ext}"
    (IMG / name).write_bytes(base64.b64decode(b64))
    return name


def generate(ctx, prompt):
    ws = ctx.ws_id
    if db.get_setting_ws(ws, "key_openai"):
        prov = "openai"
    elif db.get_setting_ws(ws, "key_gemini"):
        prov = "gemini"
    else:
        return "Image generate korte OpenAI ba Gemini API key lagbe (Settings e dao)."
    if not ctx.need("ai.generate", prov, f"Image generate korte ({prov} API credit khoroch hobe): {prompt[:100]}"):
        return "DENIED"
    if prov == "openai":
        r = httpx.post("https://api.openai.com/v1/images/generations", timeout=180,
                       headers={"Authorization": "Bearer " + db.get_setting_ws(ws, "key_openai")},
                       json={"model": db.get_setting("model_image_openai", "gpt-image-1"), "prompt": prompt, "size": "1024x1024"})
        if r.status_code >= 400:
            return f"OpenAI error: {r.text[:300]}"
        d = r.json()["data"][0]
        if d.get("b64_json"):
            n = _save(d["b64_json"])
        else:
            n = _save(base64.b64encode(httpx.get(d["url"], timeout=60).content).decode())
    else:
        m = db.get_setting("model_image_gemini", "gemini-2.5-flash-image")
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", timeout=180,
                       headers={"x-goog-api-key": db.get_setting_ws(ws, "key_gemini")},
                       json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}})
        if r.status_code >= 400:
            return f"Gemini error: {r.text[:300]}"
        parts = r.json()["candidates"][0]["content"]["parts"]
        img = next((p["inlineData"]["data"] for p in parts if "inlineData" in p), None)
        if not img:
            return "Gemini kono image ferot dey nai (model name check koro)."
        n = _save(img)
    return f"[image:{n}] Image ready ({prov})."
