import json, threading, time
import pytest
from fastapi.testclient import TestClient
import app.main as m
from app import agent, db, perms
from app.tools import connect, seo

c = TestClient(m.app); H = {"x-token": m.TOKEN}


class Ctx:
    ws_id = 1
    def __init__(s, ok=True): s.ok = ok; s.asked = []
    def need(s, scope, target, why): s.asked.append((scope, target)); return s.ok


class Resp:
    def __init__(s, text="{}", code=200, js=None): s.text, s.status_code, s._js = text, code, js
    def json(s): return s._js


@pytest.fixture
def http(monkeypatch):
    calls = []
    monkeypatch.setattr(connect.httpx, "request", lambda method, url, **k: (calls.append((method, url, k)), Resp('{"ok":1, "echo":"SECRETTOKEN123"}'))[1])
    monkeypatch.setattr(connect.httpx, "post", lambda url, **k: Resp(js={"access_token": "ACC", "expires_in": 3600}))
    db.x("DELETE FROM connectors")
    return calls


def test_add_masks_secrets_and_api(http):
    r = c.post("/api/connectors", headers=H, json={"ws": 1, "name": "WP", "preset": "wordpress", "base_url": "https://x.com/wp-json", "secrets": {"username": "u", "password": "SECRETTOKEN123"}})
    assert r.status_code == 200
    items = c.get("/api/connectors", headers=H).json()["items"]
    assert items[0]["name"] == "wp" and "SECRETTOKEN123" not in json.dumps(items) and "password" in items[0]["fields_set"]
    assert c.post("/api/connectors", headers=H, json={"name": "a", "preset": "wordpress", "base_url": "https://YOURSITE/wp-json"}).status_code == 400
    n = c.post("/api/users", headers=H, json={"name": "ConnOp"}).json()["token"]
    assert c.get("/api/connectors", headers={"x-token": n}).status_code == 403


def test_read_write_permissions_and_redaction(http):
    connect.add(1, "wp", "wordpress", "https://x.com/wp-json", {"username": "u", "password": "SECRETTOKEN123"})
    ctx = Ctx()
    out = connect.call(ctx, "wp", "GET", "/wp/v2/posts")
    assert out.startswith("HTTP 200") and "SECRETTOKEN123" not in out and ctx.asked[-1][0] == "api.call"
    assert http[-1][1] == "https://x.com/wp-json/wp/v2/posts" and http[-1][2]["headers"]["Authorization"].startswith("Basic ")
    connect.call(ctx, "wp", "POST", "/wp/v2/posts", body={"title": "t", "status": "draft"})
    assert ctx.asked[-1][0] == "api.write"
    n = len(http)
    assert connect.call(Ctx(False), "wp", "POST", "/wp/v2/posts", body={"title": "t"}) == "DENIED" and len(http) == n


def test_never_go_live_and_host_lock(http):
    connect.add(1, "wp", "wordpress", "https://x.com/wp-json", {"username": "u", "password": "p"})
    connect.add(1, "gads", "google_ads", "", {"client_id": "a", "client_secret": "b", "refresh_token": "c", "developer_token": "d"})
    n = len(http)
    assert "BLOCKED" in connect.call(Ctx(), "wp", "POST", "/wp/v2/posts", body={"status": "publish"})
    assert "BLOCKED" in connect.call(Ctx(), "gads", "POST", "/customers/1/campaigns:mutate", body={"operations": [{"create": {"status": "ENABLED"}}]})
    assert "path" in connect.call(Ctx(), "wp", "GET", "https://evil.com/x") and "path" in connect.call(Ctx(), "wp", "GET", "/../etc")
    assert len(http) == n
    ctx = Ctx()  # paused creation allowed (needs write approval); report POST is read-only
    connect.call(ctx, "gads", "POST", "/customers/1/campaigns:mutate", body={"operations": [{"create": {"status": "PAUSED"}}]})
    assert ctx.asked[-1][0] == "api.write"
    ctx2 = Ctx(); connect.call(ctx2, "gads", "POST", "/customers/1/googleAds:searchStream", body={"query": "SELECT 1"})
    assert ctx2.asked[-1][0] == "api.call"
    h = http[-1][2]["headers"]; assert h["Authorization"] == "Bearer ACC" and h["developer-token"] == "d"


def test_unknown_connector(http):
    assert "nai" in connect.call(Ctx(), "nope", "GET", "/x")


HTML = """<html lang="en"><head><title>Hi</title><meta name="description" content="short"><script type="application/ld+json">{}</script></head>
<body><h1>A</h1><h1>B</h1><img src=a.png><img src=b.png alt="ok"><a href="/x">in</a><a href="https://other.com">out</a><p>few words</p></body></html>"""


def test_seo_audit(monkeypatch):
    class R:
        status_code = 200; text = HTML; content = HTML.encode(); url = "https://site.com/"
        class elapsed:
            @staticmethod
            def total_seconds(): return 0.4
    def get(url, **k):
        if url.endswith("robots.txt") or url.endswith("sitemap.xml"):
            x = R(); x.status_code = 404; x.text = ""; return x
        return R()
    monkeypatch.setattr(seo.httpx, "get", get)
    d = seo.audit("site.com")
    iss = " ".join(d["issues"])
    assert d["title"] == "Hi" and d["images_no_alt"] == 1 and d["links_internal"] == 1 and d["links_external"] == 1 and d["schema_blocks"] == 1
    for k in ("Title length", "Meta description length", "H1 count 2", "1/2 image", "Canonical", "robots.txt", "sitemap", "Content kom"):
        assert k in iss, k


def test_seo_intent_and_planner_api_tool(monkeypatch, http):
    assert agent.detect("shopnowbd.net er seo audit koro https://shopnowbd.net")[0] == "seo"
    connect.add(1, "gh", "github", "", {"token": "ghp_secret_value"})
    perms.grant("api.call", "always")
    script = ['{"tool":"api","connector":"gh","method":"GET","path":"/user"}', '{"final":"done"}']
    seen = []
    monkeypatch.setattr(agent, "llm", lambda ws, sys, hist, task="research", images=None: (seen.append(hist), script.pop(0))[1])
    out = agent.flow_plan(agent.Run(1, "github check"))
    assert out == "done" and "ghp_secret_value" not in " ".join(seen) and "HTTP 200" in seen[-1]
