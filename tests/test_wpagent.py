"""WordPress agent: credential storage, auth header, read/draft/publish via REST (mocked), and approval gating."""
import base64
import json
import pytest
from app import wpagent as W, agent, db


class Ctx:
    def __init__(self, allow=True): self.allow, self.asked = allow, []
    def need(self, scope, target, why): self.asked.append(scope); return self.allow


@pytest.fixture(autouse=True)
def clean():
    db.set_setting("wp_sites", "[]")
    db.x("DELETE FROM settings WHERE key LIKE 'wp_pw_%'")
    yield
    db.set_setting("wp_sites", "[]")


def test_add_stores_site_and_secret():
    out = W.add("shopnow", "https://shopnowbd.net/", "admin", "abcd efgh ijkl mnop")
    assert "add korlam" in out
    s = W.get_site("shopnow")
    assert s["url"] == "https://shopnowbd.net" and s["user"] == "admin"
    assert db.get_setting("wp_pw_shopnow") == "abcdefghijklmnop"       # spaces stripped
    # auth header built from user:password
    s2, headers = W._auth("shopnow")
    assert headers["Authorization"] == "Basic " + base64.b64encode(b"admin:abcdefghijklmnop").decode()
    assert "https://" in W.add("x", "notaurl", "u", "p")               # bad url rejected


def test_remove():
    W.add("shopnow", "https://x.com", "a", "p")
    W.remove("shopnow")
    assert W.get_site("shopnow") is None and db.get_setting("wp_pw_shopnow") == ""


def test_read_requires_permission_and_calls_rest(monkeypatch):
    W.add("shopnow", "https://x.com", "admin", "pw")
    import httpx
    calls = {}
    def fake(method, url, headers=None, timeout=None, **kw):
        calls["url"] = url
        return type("R", (), {"status_code": 200, "json": lambda s: [{"id": 1, "status": "publish", "title": {"rendered": "Hello"}}]})()
    monkeypatch.setattr(httpx, "request", fake)
    ctx = Ctx()
    out = W.posts(ctx, "shopnow")
    assert "Hello" in out and "wp/v2/posts" in calls["url"] and ctx.asked == ["wp.read"]
    assert W.posts(Ctx(allow=False), "shopnow") == "DENIED"


def test_draft_is_draft_not_publish(monkeypatch):
    W.add("shopnow", "https://x.com", "admin", "pw")
    import httpx
    sent = {}
    def fake(method, url, headers=None, timeout=None, json=None, **kw):
        sent["json"] = json
        return type("R", (), {"status_code": 201, "json": lambda s: {"id": 7}})()
    monkeypatch.setattr(httpx, "request", fake)
    ctx = Ctx()
    out = W.draft_post(ctx, "shopnow", "My Title", "<p>hi</p>")
    assert "#7" in out and sent["json"]["status"] == "draft" and ctx.asked == ["wp.write"]


def test_publish_is_gated_high(monkeypatch):
    W.add("shopnow", "https://x.com", "admin", "pw")
    import httpx
    monkeypatch.setattr(httpx, "request", lambda *a, **k: type("R", (), {"status_code": 200, "json": lambda s: {"id": 7, "link": "https://x.com/p"}})())
    ctx = Ctx()
    out = W.publish_post(ctx, "shopnow", 7)
    assert "LIVE publish" in out and ctx.asked == ["wp.publish"]
    assert W.publish_post(Ctx(allow=False), "shopnow", 7) == "DENIED"


def test_bad_auth_reported(monkeypatch):
    W.add("shopnow", "https://x.com", "admin", "pw")
    import httpx
    monkeypatch.setattr(httpx, "request", lambda *a, **k: type("R", (), {"status_code": 401, "text": "nope"})())
    assert "401" in W.posts(Ctx(), "shopnow")


def test_no_site_or_no_pw():
    assert "nei" in W.posts(Ctx(), "ghost")
    db.set_setting("wp_sites", json.dumps([{"name": "nopw", "url": "https://x.com", "user": "a"}]))
    assert "application password nei" in W.posts(Ctx(), "nopw")


@pytest.mark.parametrize("text,want0", [
    ("wp add shopnow https://x.com admin a b c", "wp_add"),
    ("wp list", "wp_list"),
    ("wp shopnow info", "wp_cmd"),
    ("wp shopnow publish 5", "wp_publish"),
    ("wp del shopnow", "wp_del"),
])
def test_routing(text, want0):
    assert agent.detect(text)[0] == want0


def test_wordpress_specialist_exists():
    from app import specialists as S
    assert "wordpress" in S.AGENTS and "wordpress" in S.ORDER
    assert S.detect("wordpress: optimize my blog")[1] == "wordpress"
