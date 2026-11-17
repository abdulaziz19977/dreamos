"""LLM response cache — the same question asked again gets the saved answer instead of paying for a new call.

Exact cache (default ON): key = workspace + task + system + user, whitespace/case-normalised, expires after `llm_cache_hours` (default 12).
Semantic cache (opt-in, `llm_cache_semantic` = on): a near-identical question (embedding cosine >= 0.97) reuses the answer too.
Never caches: image calls, empty answers, tasks that must be fresh (see NEVER), or when `llm_cache` = off. Best-of-N / review calls pass
fresh=True so they always get a genuinely new answer. `cache stats` / `cache clear` commands."""
import hashlib
import json
import re
import time

from . import db

NEVER = {"vision", "review", "judge"}


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS llm_cache(k TEXT PRIMARY KEY, ws_id INTEGER, task TEXT, answer TEXT, emb TEXT, hits INTEGER DEFAULT 0, ts REAL)")


def enabled():
    return (db.get_setting("llm_cache") or "on") == "on"


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def key(ws_id, task, system, user):
    return hashlib.sha256(f"{ws_id}|{task}|{_norm(system)}|{_norm(user)}".encode("utf-8", "replace")).hexdigest()


def _ttl():
    try:
        return max(0.05, float(db.get_setting("llm_cache_hours") or 12)) * 3600
    except ValueError:
        return 12 * 3600


def get(ws_id, task, system, user, images=None):
    if images or task in NEVER or not enabled():
        return None
    ensure()
    k = key(ws_id, task, system, user)
    r = db.q("SELECT answer, ts FROM llm_cache WHERE k=?", (k,), one=True)
    if r and time.time() - r["ts"] < _ttl():
        db.x("UPDATE llm_cache SET hits=hits+1 WHERE k=?", (k,))
        return r["answer"]
    if (db.get_setting("llm_cache_semantic") or "off") == "on":
        return _semantic(ws_id, task, user)
    return None


def _semantic(ws_id, task, user):
    try:
        from . import learn, retrieval
        qv = learn.embed(user[:1500])
        if not qv:
            return None
        rows = db.q("SELECT k, answer, emb FROM llm_cache WHERE ws_id=? AND task=? AND emb IS NOT NULL AND ts>? ORDER BY ts DESC LIMIT 200",
                    (ws_id, task, time.time() - _ttl()))
        best, bs = None, 0.0
        for r in rows:
            v = json.loads(r["emb"])
            if len(v) == len(qv):
                s = retrieval.cosine(qv, v)
                if s > bs:
                    best, bs = r, s
        if best and bs >= 0.97:
            db.x("UPDATE llm_cache SET hits=hits+1 WHERE k=?", (best["k"],))
            return best["answer"]
    except Exception:
        pass
    return None


def put(ws_id, task, system, user, answer, images=None):
    if images or task in NEVER or not enabled() or not (answer or "").strip():
        return
    ensure()
    emb = None
    if (db.get_setting("llm_cache_semantic") or "off") == "on":
        try:
            from . import learn
            v = learn.embed(user[:1500])
            emb = json.dumps(v) if v else None
        except Exception:
            emb = None
    db.x("INSERT INTO llm_cache(k, ws_id, task, answer, emb, ts) VALUES(?,?,?,?,?,?) "
         "ON CONFLICT(k) DO UPDATE SET answer=excluded.answer, emb=excluded.emb, ts=excluded.ts",
         (key(ws_id, task, system, user), ws_id, task, answer, emb, time.time()))
    db.x("DELETE FROM llm_cache WHERE ts < ?", (time.time() - 7 * 86400,))


def stats():
    ensure()
    r = db.q("SELECT COUNT(*) n, COALESCE(SUM(hits),0) h FROM llm_cache", (), one=True)
    return (f"🧠 LLM cache: {r['n']} saved answer, {r['h']} bar abar kaje lageche (ei {r['h']} ta call-er token bachlo). "
            f"Cache {'chalu' if enabled() else 'bondho'} · `cache clear` · `cache off` / `cache on`")


def clear():
    ensure()
    n = db.q("SELECT COUNT(*) n FROM llm_cache", (), one=True)["n"]
    db.x("DELETE FROM llm_cache")
    return f"Cache muchechi ({n} ta)."


def detect(text):
    if re.match(r"^\s*cache(?:\s+stats)?\s*$", text, re.I):
        return ("cache", "stats")
    m = re.match(r"^\s*cache\s+(clear|on|off)\s*$", text, re.I)
    if m:
        return ("cache", m.group(1).lower())
    return None
