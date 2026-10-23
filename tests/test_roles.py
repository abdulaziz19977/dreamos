import os
from fastapi.testclient import TestClient
from app.main import app
import app.main as m

c = TestClient(app)
A = {"x-token": m.TOKEN}


def test_admin_and_operator():
    assert c.get("/api/state").status_code == 401
    r = c.get("/api/me", headers=A).json(); assert r["role"] == "admin"
    t = c.post("/api/users", json={"name": "Noman", "workspaces": "1"}, headers=A).json()["token"]
    N = {"x-token": t}
    assert c.get("/api/me", headers=N).json()["name"] == "Noman"
    assert c.get("/api/state?ws=1", headers=N).json()["me"]["role"] == "operator"
    assert c.get("/api/state?ws=2", headers=N).status_code == 403
    for path in ("/api/control", "/api/logs", "/api/users", "/api/export/finetune"):
        assert c.get(path, headers=N).status_code == 403, path
    assert c.post("/api/settings", json={}, headers=N).status_code == 403
    assert c.post("/api/chat", json={"ws": 2, "text": "hi"}, headers=N).status_code == 403
    assert c.post("/api/chat", json={"ws": 1, "text": "hello"}, headers=N).status_code == 200
    assert c.get("/api/logs", headers=A).status_code == 200
    # tokens are stored hashed
    from app import db
    assert t not in str(db.q("SELECT * FROM users"))
    # deleting user locks them out
    uid = next(u["id"] for u in c.get("/api/users", headers=A).json() if u["name"] == "Noman")
    c.delete(f"/api/users/{uid}", headers=A)
    assert c.get("/api/me", headers=N).status_code == 401
