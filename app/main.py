"""DreamOS — personal multi-model AI operations system (Phase 1)."""
import re, secrets, time
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db, providers, router, agent, perms

BASE = Path(__file__).resolve().parent
db.init()
TOKEN_FILE = db.DATA / ".token"
if not TOKEN_FILE.exists():
    TOKEN_FILE.write_text(secrets.token_urlsafe(18))
TOKEN = TOKEN_FILE.read_text().strip()

app = FastAPI(title="DreamOS")


@app.on_event("startup")
def _boot():
    agent.start_scheduler()

app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")


FAILS = {}  # ip -> [count, window_start]


@app.middleware("http")
async def auth(request: Request, call_next):
    p = request.url.path
    if p.startswith("/api/"):
        ip = request.client.host if request.client else "?"
        f = FAILS.get(ip)
        if f and time.time() - f[1] > 600:
            FAILS.pop(ip, None); f = None
        if f and f[0] >= 10:
            return JSONResponse({"error": "too many wrong tokens, 10 minute por abar try koro"}, status_code=429)
        if not secrets.compare_digest(request.headers.get("x-token", ""), TOKEN):
            FAILS.setdefault(ip, [0, time.time()])[0] += 1
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        FAILS.pop(ip, None)
    return await call_next(request)


def stop_words(t):
    return {w for w in re.findall(r"\w{3,}", t.lower())}


def relevant_memories(ws_id, text, limit=6):
    words = stop_words(text)
    rows = db.q("SELECT * FROM memories WHERE ws_id=? OR ws_id=0 ORDER BY ts DESC LIMIT 300", (ws_id,))
    scored = []
    for r in rows:
        s = len(words & stop_words(r["text"]))
        if r["kind"] in ("rule", "style"):
            s += 1
        if s:
            scored.append((s, r))
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:limit]]


@app.get("/api/state")
def state(ws: int = 1):
    wss = db.q("SELECT * FROM workspaces ORDER BY id")
    for w in wss:
        w["spent"] = round(db.month_spend(w["id"]), 4)
    return {
        "workspaces": wss,
        "providers": {p: {"label": c["label"], "connected": providers.available(p), "model": providers.model_name(p)}
                      for p, c in providers.PROVIDERS.items()},
        "pending": db.q("SELECT * FROM approvals WHERE status='pending' ORDER BY id DESC"),
        "memories": db.q("SELECT * FROM memories WHERE ws_id=? OR ws_id=0 ORDER BY id DESC LIMIT 100", (ws,)),
        "history": db.q("SELECT * FROM messages WHERE ws_id=? ORDER BY id DESC LIMIT 40", (ws,))[::-1],
        "stats": db.q("SELECT model, COUNT(*) n, ROUND(SUM(cost),4) cost FROM usage GROUP BY model"),
    }


@app.post("/api/workspace")
async def add_workspace(req: Request):
    d = await req.json()
    name = d.get("name", "").strip()
    if not name:
        raise HTTPException(400, "name required")
    try:
        i = db.x("INSERT INTO workspaces(name,brand_voice,rules,monthly_budget,created) VALUES(?,?,?,?,?)",
                 (name, d.get("brand_voice", ""), d.get("rules", ""), float(d.get("monthly_budget", 15)), time.time()))
    except Exception:
        raise HTTPException(400, "workspace already exists")
    return {"id": i}


@app.post("/api/workspace/{ws_id}")
async def update_workspace(ws_id: int, req: Request):
    d = await req.json()
    db.x("UPDATE workspaces SET brand_voice=?, rules=?, monthly_budget=? WHERE id=?",
         (d.get("brand_voice", ""), d.get("rules", ""), float(d.get("monthly_budget", 15)), ws_id))
    return {"ok": True}


@app.post("/api/chat")
async def chat(req: Request):
    d = await req.json()
    ws_id, text = int(d["ws"]), d["text"].strip()
    if not text:
        raise HTTPException(400, "empty")
    ws = db.q("SELECT * FROM workspaces WHERE id=?", (ws_id,), one=True)
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (ws_id, "user", text, time.time()))

    # explicit memory command
    m = re.match(r"^\s*(mone rakho|mone rakh|remember|মনে রাখো)\s*[:\-]?\s*(.+)$", text, re.I | re.S)
    if m:
        db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(?,?,?,?)", (ws_id, "fact", m.group(2).strip(), time.time()))
        reply = "✅ Mone rekhe dilam (" + ws["name"] + " workspace e)."
        mid = db.x("INSERT INTO messages(ws_id,role,content,model,task_type,ts) VALUES(?,?,?,?,?,?)",
                   (ws_id, "assistant", reply, "system", "memory", time.time()))
        return {"id": mid, "reply": reply, "model": "system", "task_type": "memory", "why": "memory command", "cost": 0}

    # repeated-command detector -> suggest turning it into a workflow
    nrm = perms.norm(text)[:120]
    db.x("INSERT INTO cmdcount(norm,ws_id,n) VALUES(?,?,1) ON CONFLICT(norm,ws_id) DO UPDATE SET n=n+1", (nrm, ws_id))
    cnt = db.q("SELECT n FROM cmdcount WHERE norm=? AND ws_id=?", (nrm, ws_id), one=True)["n"]

    intent = agent.detect(text)
    if intent and not (intent[0] == "plan" and router.choose("research", ws_id)[0] is None):
        run = agent.start(ws_id, text, intent)
        return {"run_id": run.id, "reply": "Kaj shuru korlam…", "model": "agent", "task_type": "run", "why": intent[0], "cost": 0,
                "suggest_workflow": cnt >= 3}

    task = router.classify(text)

    # risky actions never run silently
    if task == "action":
        aid = db.x("INSERT INTO approvals(ws_id,action,detail,ts) VALUES(?,?,?,?)", (ws_id, "risky_action", text, time.time()))
        reply = f"⚠️ Eta ekta sensitive kaj (publish/delete/deploy type). Approval queue te rakha holo (#{aid}). Tumi approve korle tobei egobo."
        mid = db.x("INSERT INTO messages(ws_id,role,content,model,task_type,ts) VALUES(?,?,?,?,?,?)",
                   (ws_id, "assistant", reply, "system", task, time.time()))
        return {"id": mid, "reply": reply, "model": "system", "task_type": task, "why": "approval required", "cost": 0,
                "approval": aid}

    # cache
    ck = db.cache_key(ws_id, text, task)
    hit = db.q("SELECT * FROM cache WHERE hash=?", (ck,), one=True)
    if hit:
        mid = db.x("INSERT INTO messages(ws_id,role,content,model,task_type,cost,ts) VALUES(?,?,?,?,?,?,?)",
                   (ws_id, "assistant", hit["response"], hit["model"], task, 0, time.time()))
        return {"id": mid, "reply": hit["response"], "model": hit["model"], "task_type": task,
                "why": "cache hit — AI call lage nai (0 cost)", "cost": 0}

    provider, why = router.choose(task, ws_id)
    mems = relevant_memories(ws_id, text)
    system = (f"You are DreamOS, the personal AI operations agent of Masud. Active workspace: {ws['name']}.\n"
              f"Brand voice: {ws['brand_voice']}\nRules: {ws['rules']}\n"
              "Reply in the same language/style the user writes (Bangla/Banglish/English). Be practical and ready-to-use.\n")
    if mems:
        system += "Relevant memory:\n" + "\n".join("- " + r["text"] for r in mems)

    hist = db.q("SELECT role, content FROM messages WHERE ws_id=? AND role IN ('user','assistant') ORDER BY id DESC LIMIT 11", (ws_id,))[::-1]
    msgs = [{"role": h["role"], "content": h["content"]} for h in hist][-10:]

    if provider is None:
        reply = (f"🧪 DEMO MODE — kono API/model connect kora nai, tai asol AI uttor dite parchhi na.\n\n"
                 f"Ami ja bujhlam:\n• Workspace: {ws['name']}\n• Task type: {task}\n"
                 f"• Router er decision: {why}\n• Relevant memory paoa gese: {len(mems)} ta\n\n"
                 "Settings theke ekta API key (ba local Ollama) add korle ei ekoi command asol kaj korbe.")
        mid = db.x("INSERT INTO messages(ws_id,role,content,model,task_type,ts) VALUES(?,?,?,?,?,?)",
                   (ws_id, "assistant", reply, "demo", task, time.time()))
        return {"id": mid, "reply": reply, "model": "demo", "task_type": task, "why": why, "cost": 0}

    try:
        reply, it, ot = providers.call(provider, system, msgs)
    except Exception as e:
        err = f"❌ {providers.PROVIDERS[provider]['label']} call fail: {e}"
        mid = db.x("INSERT INTO messages(ws_id,role,content,model,task_type,ts) VALUES(?,?,?,?,?,?)",
                   (ws_id, "assistant", err, provider, task, time.time()))
        return {"id": mid, "reply": err, "model": provider, "task_type": task, "why": why, "cost": 0}

    cost = providers.est_cost(provider, it, ot)
    db.x("INSERT INTO usage(ts,ws_id,model,in_tok,out_tok,cost) VALUES(?,?,?,?,?,?)", (time.time(), ws_id, provider, it, ot, cost))
    if task in ("report", "simple"):
        db.x("INSERT OR REPLACE INTO cache(hash,response,model,ts) VALUES(?,?,?,?)", (ck, reply, provider, time.time()))
    mid = db.x("INSERT INTO messages(ws_id,role,content,model,task_type,cost,ts) VALUES(?,?,?,?,?,?,?)",
               (ws_id, "assistant", reply, provider, task, cost, time.time()))
    return {"id": mid, "reply": reply, "model": provider, "task_type": task, "why": why, "cost": round(cost, 5)}


@app.post("/api/feedback")
async def feedback(req: Request):
    d = await req.json()
    msg = db.q("SELECT * FROM messages WHERE id=?", (int(d["msg_id"]),), one=True)
    if not msg:
        raise HTTPException(404)
    score = 1 if int(d["score"]) > 0 else -1
    db.x("INSERT INTO feedback(msg_id,task_type,model,score,ts) VALUES(?,?,?,?,?)", (msg["id"], msg["task_type"], msg["model"], score, time.time()))
    if score < 0 and d.get("note"):
        db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(?,?,?,?)", (msg["ws_id"], "rule", "Correction: " + d["note"], time.time()))
    return {"ok": True}


@app.post("/api/approval/{aid}")
async def approval(aid: int, req: Request):
    d = await req.json()
    st = "approved" if d.get("approve") else "rejected"
    db.x("UPDATE approvals SET status=? WHERE id=?", (st, aid))
    return {"ok": True, "status": st, "note": "Phase 1: action executor ekhono nai — Phase 2 te tool gulo jora hobe."}


@app.post("/api/memory")
async def add_memory(req: Request):
    d = await req.json()
    db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(?,?,?,?)", (int(d.get("ws", 0)), d.get("kind", "fact"), d["text"], time.time()))
    return {"ok": True}


@app.delete("/api/memory/{mid}")
def del_memory(mid: int):
    db.x("DELETE FROM memories WHERE id=?", (mid,))
    return {"ok": True}


@app.post("/api/settings")
async def settings(req: Request):
    d = await req.json()
    allowed = {"woo_url", "woo_key", "woo_secret", "meta_token", "meta_api_version", "ntfy_topic", "transcribe",
               "browser_headless", "whisper_model", "backup_dir", "model_image_openai", "model_image_gemini", "key_anthropic", "key_openai", "key_gemini", "model_claude", "model_openai", "model_gemini",
               "model_local", "local_enabled", "local_host"}
    for k, v in d.items():
        if k in allowed and v is not None and v != "":
            db.set_setting(k, str(v))
    return {"ok": True}


@app.get("/api/run/{rid}")
def run_status(rid: str):
    r = agent.RUNS.get(rid)
    if not r:
        raise HTTPException(404)
    return r.public()


@app.post("/api/run/{rid}/decide")
async def run_decide(rid: str, req: Request):
    d = await req.json()
    r = agent.RUNS.get(rid)
    if not r:
        raise HTTPException(404)
    ok, why = r.decide(bool(d.get("allow")), d.get("level", "once"), d.get("via", "tap"), d.get("transcript", ""))
    return {"ok": ok, "error": why}


@app.post("/api/run/{rid}/answer")
async def run_answer(rid: str, req: Request):
    d = await req.json()
    r = agent.RUNS.get(rid)
    if not r:
        raise HTTPException(404)
    return {"ok": r.give_answer(d.get("text", ""))}


@app.post("/api/run/{rid}/ready")
def run_ready(rid: str):
    r = agent.RUNS.get(rid)
    if not r:
        raise HTTPException(404)
    r.ready()
    return {"ok": True}


@app.get("/api/control")
def control():
    now = time.time()
    g = db.q("SELECT * FROM grants WHERE level='always' OR (level='session' AND expires>?) OR (level='once' AND used=0) ORDER BY id DESC", (now,))
    for x_ in g:
        x_["label"] = perms.SCOPES[x_["scope"]]["label"] if x_["scope"] in perms.SCOPES else x_["scope"]
    return {"grants": g, "audit": db.q("SELECT * FROM audit ORDER BY id DESC LIMIT 40"),
            "workflows": db.q("SELECT * FROM workflows ORDER BY id DESC"),
            "notes": db.q("SELECT * FROM notes ORDER BY id DESC LIMIT 30"),
            "unread": db.q("SELECT COUNT(*) n FROM notes WHERE read=0", one=True)["n"],
            "phrase_set": bool(db.get_setting("voice_phrase_hash")),
            "scopes": {k: v for k, v in perms.SCOPES.items()},
            "integrations": {k: bool(db.get_setting(k)) for k in ("woo_url", "woo_key", "meta_token", "ntfy_topic")}}


@app.delete("/api/grants/{gid}")
def revoke(gid: int):
    perms.revoke(gid)
    return {"ok": True}


@app.post("/api/notes/read")
def notes_read():
    db.x("UPDATE notes SET read=1")
    return {"ok": True}


@app.post("/api/workflows")
async def add_workflow(req: Request):
    d = await req.json()
    i = db.x("INSERT INTO workflows(ws_id,name,command,schedule) VALUES(?,?,?,?)",
             (int(d["ws"]), d.get("name") or d["command"][:40], d["command"], d["schedule"]))
    return {"id": i}


@app.delete("/api/workflows/{wid}")
def del_workflow(wid: int):
    db.x("DELETE FROM workflows WHERE id=?", (wid,))
    return {"ok": True}


@app.post("/api/workflows/{wid}/run")
def run_workflow(wid: int):
    w = db.q("SELECT * FROM workflows WHERE id=?", (wid,), one=True)
    if not w:
        raise HTTPException(404)
    run = agent.start(w["ws_id"], w["command"], agent.detect(w["command"]) or ("plan",))
    return {"run_id": run.id}


@app.get("/api/image/{name}")
def get_image(name: str):
    f = (db.DATA / "images" / Path(name).name)
    if not f.is_file():
        raise HTTPException(404)
    return FileResponse(f)


@app.get("/api/export/finetune")
def export_finetune():
    """Prompt/response pairs you rated 👍 -> JSONL. This is the clean dataset for fine-tuning your own local model later."""
    import json as _j
    from fastapi.responses import PlainTextResponse
    rows = db.q("SELECT m.id, m.ws_id, m.content a FROM messages m JOIN feedback f ON f.msg_id=m.id WHERE f.score>0 AND m.role='assistant'")
    out = []
    for r in rows:
        u = db.q("SELECT content FROM messages WHERE ws_id=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1", (r["ws_id"], r["id"]), one=True)
        w = db.q("SELECT name, brand_voice FROM workspaces WHERE id=?", (r["ws_id"],), one=True)
        if u:
            out.append(_j.dumps({"messages": [{"role": "system", "content": f"Workspace: {w['name']}. Voice: {w['brand_voice']}"},
                                              {"role": "user", "content": u["content"]}, {"role": "assistant", "content": r["a"]}]}, ensure_ascii=False))
    return PlainTextResponse("\n".join(out), headers={"Content-Disposition": "attachment; filename=dreamos-finetune.jsonl"})


@app.post("/api/backup")
def backup_now():
    return {"files": agent.backup_db()}


@app.post("/api/passphrase")
async def passphrase(req: Request):
    d = await req.json()
    p = d.get("phrase", "")
    if len(perms.norm(p).split()) < 3:
        raise HTTPException(400, "kom pokkhe 3 ta shobder phrase dao")
    db.set_setting("voice_phrase_hash", perms.phrase_hash(p))
    return {"ok": True}


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(BASE / "static" / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def sw():
    return FileResponse(BASE / "static" / "sw.js", media_type="application/javascript")


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")
