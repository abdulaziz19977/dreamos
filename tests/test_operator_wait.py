import threading, time
from fastapi.testclient import TestClient
import app.main as m
from app import agent, db

c = TestClient(m.app)
A = {"x-token": m.TOKEN}


def test_operator_permission_goes_to_admin(monkeypatch):
    pushed = []
    monkeypatch.setattr(agent, "notify", lambda t, b="": pushed.append(t))
    tok = c.post("/api/users", json={"name": "Noman2", "workspaces": "1"}, headers=A).json()["token"]
    N = {"x-token": tok}
    run = agent.Run(1, "kaj", user="Noman2")
    res = {}
    t = threading.Thread(target=lambda: res.setdefault("ok", run.need("files.read", "/tmp/zz_wait", "dekhbo")))
    t.start(); time.sleep(0.4)
    assert pushed and "Noman2" in pushed[0]
    # operator cannot approve own request
    assert c.post(f"/api/run/{run.id}/decide", json={"allow": True, "level": "once"}, headers=N).status_code == 403
    w = c.get("/api/runs/waiting", headers=A).json()
    assert w and w[0]["user"] == "Noman2" and w[0]["pending"]["scope"] == "files.read"
    assert c.get("/api/runs/waiting", headers=N).status_code == 403
    assert c.post(f"/api/run/{run.id}/decide", json={"allow": True, "level": "once", "via": "tap"}, headers=A).json()["ok"]
    t.join(3); assert res["ok"] is True
    # another operator cannot read this run
    t2 = c.post("/api/users", json={"name": "Other", "workspaces": "1"}, headers=A).json()["token"]
    assert c.get(f"/api/run/{run.id}", headers={"x-token": t2}).status_code == 403
    assert c.get(f"/api/run/{run.id}", headers=N).status_code == 200
