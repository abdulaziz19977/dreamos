"""Self-learning layer. Everything here is cheap and runs locally when a local model exists:
 1. auto-memory: durable facts/preferences the USER states are saved by themselves (opt-in: auto_learn=1)
 2. semantic recall: memories found by meaning via a local embedding model (falls back to keywords)
 3. learned examples: your 👍 answers for the same kind of task are shown to the model as examples (instant 'training')
 4. training kit: 👍 data + LoRA script + Modelfile -> fine-tune YOUR own model on your GPU, then register it in Ollama."""
import io, json, math, re, subprocess, threading, time, zipfile
import httpx
from . import db
from .log import log

THRESHOLD = 50  # 👍 pairs before a first fine-tune is worthwhile


# ---------- embeddings / recall ----------
_down_until = 0.0


def _jina(text):
    """Optional cloud embeddings (free tier) when there is no local model: set key_jina. Memory text is sent to Jina."""
    k = db.get_setting("key_jina")
    if not k:
        return None
    try:
        r = httpx.post("https://api.jina.ai/v1/embeddings", timeout=20, headers={"Authorization": "Bearer " + k},
                       json={"model": db.get_setting("jina_model", "jina-embeddings-v3"), "input": [text[:2000]]})
        r.raise_for_status()
        return r.json()["data"][0]["embedding"]
    except Exception:
        return None


def embed(text):
    global _down_until
    from . import providers
    if not providers.available("local") or db.get_setting("local_kind", "ollama") != "ollama" or time.time() < _down_until:
        return _jina(text)
    try:
        r = httpx.post(db.get_setting("local_host", "http://127.0.0.1:11434").rstrip("/") + "/api/embeddings", timeout=20,
                       json={"model": db.get_setting("embed_model", "nomic-embed-text"), "prompt": text[:2000]})
        r.raise_for_status()
        v = r.json().get("embedding")
        return v or None
    except Exception:
        _down_until = time.time() + 60  # embedding server not reachable: don't retry on every message
        return None


def _cos(a, b):
    na = math.sqrt(sum(x * x for x in a)); nb = math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def _words(t):
    return {w for w in re.findall(r"\w{3,}", t.lower())}


def recall(ws_id, text, limit=6):
    rows = db.q("SELECT * FROM memories WHERE ws_id=? OR ws_id=0 ORDER BY ts DESC LIMIT 300", (ws_id,))
    qv = embed(text) if rows else None
    if qv:
        scored, filled = [], 0
        for r in rows:
            v = json.loads(r["emb"]) if r.get("emb") else None
            if v is None and filled < 25:
                v = embed(r["text"]); filled += 1
                if v:
                    db.x("UPDATE memories SET emb=? WHERE id=?", (json.dumps(v), r["id"]))
            if v and len(v) == len(qv):
                s = _cos(qv, v) + (0.05 if r["kind"] in ("rule", "style") else 0)
                if s > 0.45:
                    scored.append((s, r))
        if scored:
            scored.sort(key=lambda x: -x[0])
            return [r for _, r in scored[:limit]]
    words = _words(text)
    scored = []
    for r in rows:
        s = len(words & _words(r["text"])) + (1 if r["kind"] in ("rule", "style") else 0)
        if len(words & _words(r["text"])):
            scored.append((s, r))
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:limit]]


# ---------- auto-memory ----------
def _norm(t):
    return re.sub(r"\W+", " ", t.lower()).strip()


def auto_on():
    """Auto-memory is ON by default now (Noman wants DreamOS to remember); turn off with auto_learn=0."""
    return db.get_setting("auto_learn", "1") != "0"


def extract_and_save(ws_id, user_text, llm):
    """Ask a (cheap/local) model for durable facts in the USER's own message. Never learns from web pages/tool output."""
    if not auto_on() or len(user_text) < 25:
        return []
    try:
        from . import privacy
        user_text, _m = privacy.mask(user_text)          # secrets/numbers never reach the model that extracts facts
        out = llm(ws_id, "Extract at most 3 DURABLE facts, preferences or rules the user states about themselves, their business, clients or how they want work done. "
                         "Ignore one-off requests and questions. Reply with a JSON array of short strings, or [] if none. Use the user's own words/language.",
                  user_text[:1500], "simple")
        m = re.search(r"\[.*\]", out or "", re.S)
        facts = [f.strip() for f in json.loads(m.group(0)) if isinstance(f, str) and 8 < len(f.strip()) < 240][:3] if m else []
    except Exception as e:
        log.info("auto-learn skipped: %s", e)
        return []
    have = {_norm(r["text"]) for r in db.q("SELECT text FROM memories WHERE ws_id=? OR ws_id=0", (ws_id,))}
    saved = []
    for f in facts:
        if re.search(r"\[[A-Za-z_]+-\d+\]", f) or _norm(f) in have:
            continue
        v = embed(f)
        db.x("INSERT INTO memories(ws_id,kind,text,ts,emb) VALUES(?,?,?,?,?)", (ws_id, "learned", f, time.time(), json.dumps(v) if v else None))
        saved.append(f)
    if saved:
        log.info("auto-learned %d fact(s) in ws %s", len(saved), ws_id)
    return saved


def learn_async(ws_id, user_text, llm):
    threading.Thread(target=extract_and_save, args=(ws_id, user_text, llm), daemon=True).start()


# ---------- learned examples (few-shot from your 👍) ----------
def pairs(ws_id=None, limit=None):
    sql = ("SELECT m.id, m.ws_id, m.task_type, m.content a FROM messages m JOIN feedback f ON f.msg_id=m.id "
           "WHERE f.score>0 AND m.role='assistant'" + (" AND m.ws_id=?" if ws_id else "") + " ORDER BY m.id DESC" + (f" LIMIT {int(limit)}" if limit else ""))
    out = []
    for r in db.q(sql, (ws_id,) if ws_id else ()):
        u = db.q("SELECT content FROM messages WHERE ws_id=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1", (r["ws_id"], r["id"]), one=True)
        if u:
            out.append({"ws_id": r["ws_id"], "task": r["task_type"], "q": u["content"], "a": __import__("app.chips", fromlist=["strip"]).strip(r["a"])})
    return out


def examples(ws_id, task, text, k=2):
    ps = [p for p in pairs(ws_id, 60) if p["task"] == task and len(p["a"]) < 1800]
    w = _words(text)
    ps.sort(key=lambda p: -len(w & _words(p["q"])))
    ps = [p for p in ps[:k] if w & _words(p["q"])]
    if not ps:
        return ""
    return "Examples of answers the user previously approved (match this quality/style, do not copy):\n" + "\n".join(
        f"Q: {p['q'][:300]}\nA: {p['a'][:1200]}\n" for p in ps)


# ---------- training kit ----------
def status():
    n = len(pairs())
    return {"pairs": n, "threshold": THRESHOLD, "ready": n >= THRESHOLD, "auto_learn": auto_on(),
            "learned": db.q("SELECT COUNT(*) n FROM memories WHERE kind='learned'", one=True)["n"],
            "embed_model": db.get_setting("embed_model", "nomic-embed-text"), "embeddings_on": embed("test") is not None,
            "trained_model": db.get_setting("trained_model", "")}


TRAIN_PY = '''"""LoRA fine-tune of YOUR DreamOS model on your own GPU (Unsloth). Run:  python train_lora.py
Needs: NVIDIA GPU (8GB+ for a 3B-7B model), `pip install unsloth trl datasets`.  Output: ./out (LoRA adapter) + ./out_gguf (GGUF for Ollama)."""
import json
from unsloth import FastLanguageModel
from datasets import Dataset
from trl import SFTTrainer, SFTConfig

BASE = "unsloth/Qwen2.5-7B-Instruct-bnb-4bit"   # smaller GPU? use unsloth/Qwen2.5-3B-Instruct-bnb-4bit
model, tok = FastLanguageModel.from_pretrained(BASE, max_seq_length=2048, load_in_4bit=True)
model = FastLanguageModel.get_peft_model(model, r=16, lora_alpha=16, lora_dropout=0,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
rows = [json.loads(l) for l in open("dataset.jsonl", encoding="utf-8") if l.strip()]
ds = Dataset.from_list([{"text": tok.apply_chat_template(r["messages"], tokenize=False)} for r in rows])
SFTTrainer(model=model, tokenizer=tok, train_dataset=ds, args=SFTConfig(
    per_device_train_batch_size=2, gradient_accumulation_steps=4, num_train_epochs=2, learning_rate=2e-4,
    logging_steps=5, output_dir="out", dataset_text_field="text", max_seq_length=2048)).train()
model.save_pretrained("out"); tok.save_pretrained("out")
model.save_pretrained_gguf("out_gguf", tok, quantization_method="q4_k_m")   # -> out_gguf/*.gguf
print("DONE. Now: ollama create dreamos-me -f Modelfile   (or Control center > Local AI > Register trained model)")
'''
MODELFILE = 'FROM ./out_gguf/unsloth.Q4_K_M.gguf\nPARAMETER temperature 0.6\nSYSTEM "You are DreamOS, the personal AI operations agent of Noman (DreamLance IT). Reply in his language/style (Banglish/Bangla/English). Be practical and ready-to-use."\n'
README = ("DreamOS training kit\n1) pip install unsloth trl datasets   2) python train_lora.py   3) ollama create dreamos-me -f Modelfile\n"
          "4) DreamOS > Control center > Local AI > Register trained model: dreamos-me\n"
          "Data = only answers you rated thumbs-up. More + better ratings = better model. Re-run monthly with new data.\n"
          "Tip: keep the cloud models for hard tasks; the router automatically prefers the local model where your 👍 history shows it is good.\n")


def kit_zip():
    from . import profile
    sysmsg = f"You are DreamOS, the personal AI operations agent of {profile.owner()} (DreamLance IT)."
    rows = [{"q": q, "a": a} for q, a in profile.faq_pairs()] + pairs()      # profile FAQ + your 👍 answers
    ds = "\n".join(json.dumps({"messages": [
        {"role": "system", "content": sysmsg},
        {"role": "user", "content": p["q"]}, {"role": "assistant", "content": p["a"]}]}, ensure_ascii=False) for p in rows)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("dataset.jsonl", ds); z.writestr("train_lora.py", TRAIN_PY); z.writestr("Modelfile", MODELFILE); z.writestr("README.txt", README)
    return b.getvalue()


def register(name, modelfile_path=None):
    """Register a trained model with Ollama (`ollama create`) and make it the local default."""
    if not re.match(r"^[\w.\-:]{2,60}$", name):
        raise ValueError("model name thik na")
    args = ["ollama", "create", name] + (["-f", modelfile_path] if modelfile_path else [])
    r = subprocess.run(args, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout)[-400:])
    db.set_setting("model_local", name); db.set_setting("local_enabled", "1"); db.set_setting("trained_model", name)
    return name
