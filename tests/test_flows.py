import pytest
from app import db, perms, agent, providers
from app.tools import browser, video


@pytest.fixture
def env(monkeypatch):
    for sc in ("browser.read", "browser.interact"):
        perms.grant(sc, "always")
    db.set_setting("key_gemini", "K")
    seen = {}
    def fake_call(p, system, messages, ws_id=0, task=None):
        seen["p"], seen["imgs"] = p, sum(len(m.get("images", [])) for m in messages)
        seen["sys"] = system
        return "REPORT", 10, 5
    monkeypatch.setattr(providers, "call", fake_call)
    monkeypatch.setattr(browser, "open_url", lambda c, u: seen.setdefault("url", u))
    monkeypatch.setattr(browser, "needs_login", lambda c: False)
    monkeypatch.setattr(browser, "read_page", lambda c, scroll=0: {"url": "u", "title": "T", "text": "ad text"})
    monkeypatch.setattr(browser, "video_frames", lambda c, n=4: [{"t": 1, "mime": "image/jpeg", "b64": "AAA"}] * 3)
    monkeypatch.setattr(browser, "scroll_shots", lambda c, n=3, step=900: [{"mime": "image/jpeg", "b64": "BBB"}] * 2)
    monkeypatch.setattr(video, "collect", lambda c, u: {"url": u, "title": "V", "notes": []})
    return seen


def test_detect_competitor():
    assert agent.detect("competitor research koro panjabi")[0] == "competitor"
    assert agent.detect("notun client ashche, meta ad banabo")[0] == "newclient"


def test_competitor_flow_uses_screenshots(env):
    run = agent.Run(1, "x")
    out = agent.flow_competitor(run, "panjabi")
    assert out == "REPORT" and "ads/library" in env["url"] and "panjabi" in env["url"]
    assert env["imgs"] == 2 and env["p"] == "gemini"


def test_video_frames_reach_model(env):
    run = agent.Run(1, "x")
    assert agent.flow_video(run, "https://youtu.be/x") == "REPORT"
    assert env["imgs"] == 3 and "VISUALLY" in env["sys"]


def test_chat_image_goes_to_vision_provider(env):
    from fastapi.testclient import TestClient
    import app.main as m
    c = TestClient(m.app)
    r = c.post("/api/chat", headers={"x-token": m.TOKEN}, json={"ws": 1, "text": "ki ei ta?", "images": [{"mime": "image/png", "b64": "ZZZ"}]}).json()
    assert r["reply"] == "REPORT" and env["imgs"] == 1


def test_export_pdf_and_docx():
    from fastapi.testclient import TestClient
    import app.main as m
    c = TestClient(m.app); H = {"x-token": m.TOKEN}
    txt = "# Summary\n- **Sales** ৳5,000\n- Orders 12\n\nDhonnobad"
    for fmt, magic in (("docx", b"PK"), ("pdf", b"%PDF")):
        r = c.post("/api/export", headers=H, json={"ws": 1, "title": "Aj ka report", "text": txt, "format": fmt})
        assert r.status_code == 200, r.text
        f = c.get("/api/export/file/" + r.json()["file"], headers=H)
        assert f.content.startswith(magic) and len(f.content) > 500
    assert c.get("/api/export/file/..%2f..%2f.token", headers=H).status_code in (404, 400)
