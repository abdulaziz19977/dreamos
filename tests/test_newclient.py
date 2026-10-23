import time
from fastapi.testclient import TestClient
import app.main as m
from app import db

c = TestClient(m.app); H = {"x-token": m.TOKEN}
post = lambda p, b=None: c.post(p, json=b or {}, headers=H).json()
get = lambda p: c.get(p, headers=H).json()


def wait(rid, states):
    for _ in range(80):
        st = get(f"/api/run/{rid}")
        if st["status"] in states: return st
        time.sleep(0.1)
    raise AssertionError(f"timeout, status={st['status']}")


def test_newclient_flow_without_meta_token():
    rid = post("/api/chat", {"ws": 1, "text": "notun client ashche tar jonno meta ad banate hobe"})["run_id"]
    for a in ["Rahim Fashion", "Panjabi 999 tk free delivery", "Dhaka 18-35 male", "500 tk", "sales"]:
        wait(rid, ("needs_input",)); post(f"/api/run/{rid}/answer", {"text": a})
    st = wait(rid, ("needs_login",)); assert st["btn_label"] == "Access peyechi"
    post(f"/api/run/{rid}/ready")
    wait(rid, ("needs_input",)); post(f"/api/run/{rid}/answer", {"text": "1234567890"})
    q = wait(rid, ("needs_input",))["pending_input"]["q"]; assert "Page ID" in q
    post(f"/api/run/{rid}/answer", {"text": ""})
    wait(rid, ("needs_input",)); post(f"/api/run/{rid}/answer", {"text": ""})
    st = wait(rid, ("done", "error"))
    assert st["status"] == "done" and "AD PLAN" in st["result"] and "token nai" in st["result"].lower()
    assert any(w["name"] == "Rahim Fashion" for w in get("/api/state")["workspaces"])
    assert len(get("/api/control")["notes"]) >= 1
