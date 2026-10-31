import io, json, zipfile
from fastapi.testclient import TestClient
import app.main as m
from app import db, learn, providers

c = TestClient(m.app); H = {"x-token": m.TOKEN}


def _fake_embed(monkeypatch):
    vocab = ["panjabi", "eid", "gulf", "arabic", "price", "delivery"]
    monkeypatch.setattr(learn, "embed", lambda t: [float(t.lower().count(w)) + 0.01 for w in vocab])


def test_semantic_recall(monkeypatch):
    _fake_embed(monkeypatch)
    ws = db.x("INSERT INTO workspaces(name,brand_voice,rules,monthly_budget,created) VALUES('LrnWS','','',5,0)")
    db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(?,?,?,?)", (ws, "fact", "panjabi eid delivery price 999", 1))
    db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(?,?,?,?)", (ws, "fact", "gulf arabic class timing", 2))
    got = learn.recall(ws, "eid panjabi price?")
    assert got and "panjabi" in got[0]["text"]
    assert db.q("SELECT emb FROM memories WHERE ws_id=? AND text LIKE 'panjabi%'", (ws,), one=True)["emb"]  # cached lazily


def test_auto_learn_dedup_and_optin(monkeypatch):
    monkeypatch.setattr(learn, "embed", lambda t: None)
    llm = lambda ws, sys, user, task="simple": '["Client Rahim sells panjabi only in Dhaka", "x"]'
    assert learn.extract_and_save(1, "amar client Rahim panjabi bechhe sudhu Dhaka te, eta mone rakho", llm) == []  # off by default
    db.set_setting("auto_learn", "1")
    t = "amar client Rahim panjabi bechhe sudhu Dhaka te, eta mone rakho"
    assert learn.extract_and_save(1, t, llm) == ["Client Rahim sells panjabi only in Dhaka"]
    assert learn.extract_and_save(1, t, llm) == []  # duplicate ignored
    assert learn.extract_and_save(1, "short", llm) == []


def test_examples_and_kit():
    mid_q = db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(1,'user','eid offer ad copy likho panjabi',1)")
    mid_a = db.x("INSERT INTO messages(ws_id,role,content,model,task_type,ts) VALUES(1,'assistant','EID COPY: Panjabi 999','claude','ads',2)")
    db.x("INSERT INTO feedback(msg_id,task_type,model,score,ts) VALUES(?,?,?,?,?)", (mid_a, "ads", "claude", 1, 3))
    ex = learn.examples(1, "ads", "panjabi eid ad likho")
    assert "EID COPY" in ex and "approved" in ex
    assert learn.examples(1, "code", "panjabi eid ad likho") == ""
    z = zipfile.ZipFile(io.BytesIO(c.get("/api/learn/kit", headers=H).content))
    assert {"dataset.jsonl", "train_lora.py", "Modelfile", "README.txt"} <= set(z.namelist())
    assert json.loads(z.read("dataset.jsonl").splitlines()[0])["messages"][2]["role"] == "assistant"
    st = c.get("/api/learn/status", headers=H).json(); assert st["pairs"] >= 1 and not st["ready"]


def test_openai_compatible_local(monkeypatch):
    seen = {}
    class R:
        def raise_for_status(s): pass
        def json(s): return {"choices": [{"message": {"content": "hi"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}
    monkeypatch.setattr(providers.httpx, "post", lambda url, **k: (seen.setdefault("u", url), R())[1])
    db.set_setting("local_kind", "openai"); db.set_setting("local_host", "http://127.0.0.1:1234")
    assert providers.call("local", "s", [{"role": "user", "content": "x"}]) == ("hi", 3, 2)
    assert seen["u"] == "http://127.0.0.1:1234/v1/chat/completions"
    db.set_setting("local_host", "http://127.0.0.1:11434")


def test_register_validates_name():
    assert c.post("/api/learn/register", headers=H, json={"name": "bad name; rm -rf"}).status_code == 400
