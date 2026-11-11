"""Apps: one-click Google/Canva OAuth (PKCE, state, encrypted tokens, per-project accounts), Gmail drafts (never send, masked),
Drive upload, Calendar, Canva create/export, new connector presets."""
import base64, json, time
from urllib.parse import urlparse, parse_qs
import httpx
from fastapi.testclient import TestClient
from app import db, oauth, agent
from app.tools import gworkspace as gw, canva, connect
import app.main as m

c = TestClient(m.app)
A = {"x-token": m.TOKEN}


class Ctx:
    ws_id = 1
    def __init__(self, allow=True): self.allow, self.asked = allow, []
    def need(self, scope, target, why):
        self.asked.append(scope); return self.allow
    def log(self, m): pass


class R:
    def __init__(self, data=None, code=200, headers=None, content=None):
        self._d, self.status_code, self.headers = data, code, headers or {}
        self.text = json.dumps(data) if data is not None else ""
        self.content = content if content is not None else self.text.encode()
    def json(self): return self._d


def _idtok(email):
    b = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).decode().rstrip("=")
    return f"x.{b}.y"


def _connect_google(monkeypatch, scopes=("gmail", "drive", "calendar", "search_console", "youtube"), ws=0):
    oauth.set_client("google", "client-1234567890.apps", "secret-abcdefgh")
    url = oauth.start("google", ws or 1, "http://127.0.0.1:8000/oauth/callback", list(scopes), per_project=bool(ws))
    q = parse_qs(urlparse(url).query)
    posted = {}
    def fake_post(u, data=None, headers=None, timeout=None):
        posted.update(data or {})
        return R({"access_token": "acc-1", "expires_in": 3600, "refresh_token": "ref-1", "id_token": _idtok("noman@example.com")})
    monkeypatch.setattr(httpx, "post", fake_post)
    ok, msg = oauth.finish(q["state"][0], "code-xyz")
    return q, posted, ok, msg


def test_google_oauth_pkce_state_encrypted_and_connectors(monkeypatch):
    db.x("DELETE FROM settings WHERE key LIKE '%key_oauth%'")
    q, posted, ok, msg = _connect_google(monkeypatch)
    assert q["code_challenge_method"] == ["S256"] and q["access_type"] == ["offline"] and q["prompt"] == ["consent"]
    assert "gmail.compose" in q["scope"][0] and "webmasters.readonly" in q["scope"][0] and q["redirect_uri"] == ["http://127.0.0.1:8000/oauth/callback"]
    assert ok and "noman@example.com" in msg and posted["code_verifier"] and posted["code"] == "code-xyz"
    raw = db.q("SELECT value FROM settings WHERE key='key_oauth_google'", one=True)["value"]
    assert "ref-1" not in raw                                             # stored encrypted
    assert oauth.connected("google", 1, "gmail") and not oauth.connected("google", 1, "ads")
    assert connect.find(0, "search_console")                              # seo plan gets the same login
    assert oauth.finish("bad-state", "x")[0] is False


def test_callback_needs_no_token_and_status_redirect(monkeypatch):
    r = c.get("/oauth/callback?state=nope&code=1")
    assert r.status_code == 200 and "meyad shesh" in r.text
    st = c.get("/api/oauth/status?ws=1", headers=A).json()
    assert st["redirect"].startswith("http://127.0.0.1:") and st["redirect"].endswith("/oauth/callback") and "gmail" in st["status"]["google"]["scope_list"]
    assert c.post("/api/oauth/start", json={"provider": "x"}, headers=A).status_code == 400


def test_canva_basic_auth_and_single_use_refresh(monkeypatch):
    oauth.set_client("canva", "canva-client-123", "canva-secret-456")
    url = oauth.start("canva", 1, "http://127.0.0.1:8000/oauth/callback")
    q = parse_qs(urlparse(url).query)
    seen = []
    def fake_post(u, data=None, headers=None, timeout=None):
        seen.append((u, data, headers))
        n = len(seen)
        return R({"access_token": f"acc-{n}", "expires_in": 1, "refresh_token": f"ref-{n}"})
    monkeypatch.setattr(httpx, "post", fake_post)
    assert oauth.finish(q["state"][0], "code")[0]
    assert seen[0][2]["Authorization"].startswith("Basic ") and "client_secret" not in seen[0][1] and "design:content:write" in q["scope"][0]
    oauth._access.clear()
    assert oauth.token("canva", 1) == "acc-2"
    assert json.loads(db.get_setting("key_oauth_canva"))["refresh_token"] == "ref-2"     # rotated token saved


def test_per_project_account_overrides_global(monkeypatch):
    _connect_google(monkeypatch, ws=0)
    q, posted, ok, msg = _connect_google(monkeypatch, scopes=("gmail",), ws=7)
    assert oauth.conn("google", 7)[1] == 7 and oauth.conn("google", 1)[1] == 0
    oauth.disconnect("google", 7)
    assert oauth.conn("google", 7)[1] == 0


def test_gmail_masks_and_only_drafts(monkeypatch):
    _connect_google(monkeypatch)
    calls = []
    def fake_api(p, ws, method, url, **kw):
        calls.append((method, url, kw))
        if url.endswith("/messages"):
            return R({"messages": [{"id": "m1"}]})
        if "/messages/m1" in url:
            return R({"id": "m1", "threadId": "t1", "snippet": "Call me at 01712345678, rahim@gmail.com, price koto?",
                      "payload": {"headers": [{"name": "From", "value": "Rahim <rahim@gmail.com>"}, {"name": "Subject", "value": "Website price"},
                                              {"name": "Message-ID", "value": "<abc@mail>"}]}})
        if url.endswith("/drafts"):
            return R({"id": "d1"})
        raise AssertionError(url)
    monkeypatch.setattr(oauth, "api", fake_api)
    prompts = []
    def llm(ws, system, user, task="write"):
        prompts.append(user)
        return "[1] Priority: high — price jante chay\nReply draft: Assalamu alaikum, price [CONFIRM: package] … [EMAIL-1]"
    out = gw.gmail(Ctx(), llm)
    assert "01712345678" not in "".join(prompts) and "rahim@gmail.com" not in "".join(prompts)
    assert "gmail draft 1" in out and not any(cl[1].endswith("/send") for cl in calls)
    cx = Ctx()
    assert gw.gmail_draft(cx, 1).startswith("✅") and cx.asked == ["api.write"]
    body = calls[-1][2]["json"]["message"]
    raw = base64.urlsafe_b64decode(body["raw"]).decode()
    assert body["threadId"] == "t1" and "In-Reply-To: <abc@mail>" in raw and "Re: Website price" in raw and "rahim@gmail.com" in raw
    assert gw.gmail_draft(Ctx(allow=False), 1) == "DENIED" and "nai" in gw.gmail_draft(Ctx(), 9)


def test_drive_upload_calendar_and_scope_check(monkeypatch, tmp_path):
    _connect_google(monkeypatch, scopes=("gmail",))
    assert "permission nai" in gw.drive_list(Ctx()) and "permission nai" in gw.calendar(Ctx())
    _connect_google(monkeypatch)
    def fake_api(p, ws, method, url, **kw):
        if url.endswith("/files") and method == "GET":
            return R({"files": [{"id": "fold1", "name": "x"}]})
        if "upload/drive" in url:
            assert kw["json"]["parents"] == ["fold1"]
            return R({}, headers={"location": "https://upload.example/session"})
        if "calendar" in url and method == "POST":
            assert kw["json"]["start"]["timeZone"] == "Asia/Dhaka"
            return R({"htmlLink": "https://cal/e1"})
        raise AssertionError(url)
    monkeypatch.setattr(oauth, "api", fake_api)
    monkeypatch.setattr(httpx, "put", lambda u, content=None, headers=None, timeout=None: R({"name": "site.zip", "webViewLink": "https://drive/x"}))
    site = tmp_path / "site"; site.mkdir(); (site / "index.html").write_text("x"); (site / ".env").write_text("S=1")
    out = gw.drive_upload(Ctx(), str(site))
    assert out.startswith("✅") and "https://drive/x" in out
    env = tmp_path / ".env"; env.write_text("x")
    assert "Secret" in gw.drive_upload(Ctx(), str(env))
    llm = lambda ws, s, u, t="simple": '{"summary":"Rahim meeting","start":"2026-11-12T16:00","end":"2026-11-12T17:00","description":""}'
    cx = Ctx()
    assert "Rahim meeting" in gw.calendar_add(cx, "kal 4tay Rahim meeting", llm) and cx.asked == ["api.write"]


def test_canva_create_and_export(monkeypatch, tmp_path):
    db.set_setting("key_oauth_canva", json.dumps({"refresh_token": "r", "scopes": oauth.CANVA_SCOPES}))
    calls = []
    def fake_api(p, ws, method, url, **kw):
        calls.append((method, url, kw))
        if url.endswith("/designs") and method == "POST":
            return R({"design": {"id": "DAF123abc", "urls": {"edit_url": "https://canva.com/edit/x"}}})
        if url.endswith("/exports") and method == "POST":
            return R({"job": {"id": "job1", "status": "in_progress"}})
        if url.endswith("/exports/job1"):
            return R({"job": {"id": "job1", "status": "success", "urls": ["https://export.canva/1.png"]}})
        raise AssertionError(url)
    monkeypatch.setattr(oauth, "api", fake_api)
    monkeypatch.setattr(canva.time, "sleep", lambda s: None)
    monkeypatch.setattr(httpx, "get", lambda u, timeout=None: R(None, content=b"PNGDATA"))
    llm = lambda ws, s, u, t="ads": "Title: Eid Offer Post\nHeadline: ..."
    out = canva.create(Ctx(), "eid offer instagram story for kapor shop", llm)
    body = calls[0][2]["json"]
    assert body["design_type"] == {"type": "custom", "width": 1080, "height": 1920} and body["title"] == "Eid Offer Post"
    assert "https://canva.com/edit/x" in out and "canva export DAF123abc" in out
    ex = canva.export(Ctx(), "DAF123abc", "png")
    assert "[[path:" in ex and (db.DATA / "exports" / "canva-DAF123abc-1.png").read_bytes() == b"PNGDATA"
    assert "ID thik na" in canva.export(Ctx(), "../etc", "png")


def test_detect_and_presets():
    assert agent.detect("gmail") == ("gmail",) and agent.detect("gmail draft 2") == ("gmail_draft", 2)
    assert agent.detect("drive upload ~/Projects/site") == ("drive_upload", "~/Projects/site") and agent.detect("calendar") == ("calendar",)
    assert agent.detect("calendar add: kal 4tay meeting") == ("calendar_add", "kal 4tay meeting")
    assert agent.detect("canva: eid post") == ("canva", "eid post") and agent.detect("canva export DAF1x pdf") == ("canva_export", "DAF1x", "pdf")
    assert agent.detect("canva list") == ("canva_list",) and agent.detect("inbox") == ("inbox",)
    for p in ("notion", "brevo", "cloudflare"):
        assert p in connect.PRESETS
