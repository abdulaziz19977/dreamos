"""Local model manager for Ollama (free models on your own GPU/CPU)."""
import json, threading
import httpx
from .. import db

PULLS = {}  # model -> {"status","pct","error"}

CATALOG = [  # suggestions only; approximate sizes
    {"name": "qwen2.5:7b", "note": "general + Bangla/English ok, ~5GB, 8GB VRAM"},
    {"name": "llama3.1:8b", "note": "general chat, ~5GB, 8GB VRAM"},
    {"name": "gemma2:9b", "note": "good writing, ~6GB, 8-12GB VRAM"},
    {"name": "qwen2.5-coder:7b", "note": "coding helper, ~5GB"},
    {"name": "qwen2.5vl:7b", "note": "VISION (image/video frame), ~6GB, 10GB VRAM"},
    {"name": "llava:7b", "note": "VISION, smaller, ~5GB"},
    {"name": "qwen2.5:14b", "note": "smarter, ~9GB, 16GB VRAM"},
    {"name": "llama3.2:3b", "note": "small + fast, CPU-friendly, ~2GB"},
    {"name": "phi4:14b", "note": "strong reasoning, ~9GB, 16GB VRAM"},
    {"name": "deepseek-r1:8b", "note": "step-by-step thinking, ~5GB"},
    {"name": "mistral:7b", "note": "fast general model, ~4GB"},
    {"name": "nomic-embed-text", "note": "EMBEDDING model for smart memory recall (required for semantic memory), ~0.3GB"},
]


def host():
    return db.get_setting("local_host", "http://127.0.0.1:11434").rstrip("/")


def kind():
    return db.get_setting("local_kind", "ollama")


def status():
    try:
        if kind() == "openai":
            r = httpx.get(host() + "/v1/models", timeout=4)
            r.raise_for_status()
            models = [{"name": m["id"], "gb": 0} for m in r.json().get("data", [])]
        else:
            r = httpx.get(host() + "/api/tags", timeout=4)
            r.raise_for_status()
            models = [{"name": m["name"], "gb": round(m.get("size", 0) / 1e9, 1)} for m in r.json().get("models", [])]
        return {"running": True, "kind": kind(), "models": models, "default": db.get_setting("model_local", "qwen2.5:7b"),
                "vision": db.get_setting("model_local_vision"), "enabled": db.get_setting("local_enabled", "0") == "1",
                "catalog": CATALOG, "pulls": PULLS}
    except Exception as e:
        return {"running": False, "kind": kind(), "error": f"Ollama chalu nai ({host()}): install: https://ollama.com/download", "models": [],
                "catalog": CATALOG, "pulls": PULLS, "enabled": db.get_setting("local_enabled", "0") == "1",
                "default": db.get_setting("model_local", "qwen2.5:7b"), "vision": db.get_setting("model_local_vision")}


def _pull(model):
    PULLS[model] = {"status": "starting", "pct": 0}
    try:
        with httpx.stream("POST", host() + "/api/pull", json={"name": model, "stream": True}, timeout=None) as r:
            for ln in r.iter_lines():
                if not ln:
                    continue
                d = json.loads(ln)
                if d.get("error"):
                    PULLS[model] = {"status": "error", "pct": 0, "error": d["error"]}
                    return
                pct = round(100 * d["completed"] / d["total"]) if d.get("total") and d.get("completed") else PULLS[model]["pct"]
                PULLS[model] = {"status": d.get("status", ""), "pct": pct}
        PULLS[model] = {"status": "done", "pct": 100}
    except Exception as e:
        PULLS[model] = {"status": "error", "pct": 0, "error": str(e)}


def pull(model):
    t = PULLS.get(model)
    if t and t["status"] not in ("done", "error"):
        return False
    threading.Thread(target=_pull, args=(model,), daemon=True).start()
    return True


def set_default(model, vision=False):
    db.set_setting("model_local_vision" if vision else "model_local", model)
    if not vision:
        db.set_setting("local_enabled", "1")


def delete(model):
    r = httpx.request("DELETE", host() + "/api/delete", json={"name": model}, timeout=30)
    return r.status_code < 300
