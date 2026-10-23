import time
from app import db
from app.tools import ollama


class R:
    status_code = 200
    def __init__(s, d=None, lines=()): s._d, s._l = d, lines
    def json(s): return s._d
    def raise_for_status(s): pass
    def iter_lines(s): return iter(s._l)
    def __enter__(s): return s
    def __exit__(s, *a): pass


def test_status_down(monkeypatch):
    def boom(*a, **k): raise OSError("refused")
    monkeypatch.setattr(ollama.httpx, "get", boom)
    s = ollama.status(); assert not s["running"] and s["catalog"]


def test_status_up_and_default(monkeypatch):
    monkeypatch.setattr(ollama.httpx, "get", lambda *a, **k: R({"models": [{"name": "qwen2.5:7b", "size": 4.7e9}]}))
    assert ollama.status()["models"][0]["gb"] == 4.7
    ollama.set_default("llava:7b", vision=True); ollama.set_default("gemma2:9b")
    assert db.get_setting("model_local_vision") == "llava:7b" and db.get_setting("model_local") == "gemma2:9b" and db.get_setting("local_enabled") == "1"


def test_pull_progress(monkeypatch):
    lines = ['{"status":"pulling","total":100,"completed":50}', '{"status":"success"}']
    monkeypatch.setattr(ollama.httpx, "stream", lambda *a, **k: R(lines=lines))
    assert ollama.pull("x:1")
    for _ in range(50):
        if ollama.PULLS["x:1"]["status"] == "done": break
        time.sleep(0.05)
    assert ollama.PULLS["x:1"]["pct"] == 100
