"""Chatwoot inbox drafts (masked, never sent), private notes, Cal.com bookings, apps guide, privacy masking."""
import json
import httpx
from app import db, agent, privacy
from app.tools import connect, inbox


class Ctx:
    ws_id = 1
    def __init__(self, allow=True):
        self.allow, self.asked = allow, []
    def need(self, scope, target, why):
        self.asked.append(scope)
        return self.allow
    def log(self, m): pass


class Resp:
    def __init__(self, data, code=200): self._d, self.status_code, self.text = data, code, json.dumps(data)
    def json(self): return self._d


def _setup():
    connect.add(1, "chatwoot", "chatwoot", "https://help.example.com", {"token": "cw-secret-token-123", "account_id": "7"})
    connect.add(1, "cal", "calcom", "https://api.cal.com/v2", {"token": "cal_live_abcdef123456"})


def _cleanup():
    db.x("DELETE FROM connectors WHERE name IN ('chatwoot','cal')")


def test_mask_hides_customer_details_and_restores():
    t = "Ami Rahim. Phone 01712-345678, email rahim@gmail.com, trx 8N7A6D5E4F3G2H1, nid 1234567890123 key sk-abcdef1234567890XYZ"
    m, mp = privacy.mask(t, names=["Rahim"])
    for leak in ("01712", "rahim@gmail.com", "gmail", "1234567890123", "sk-abcdef", "Rahim", "8N7A6D5E4F3G2H1"):
        assert leak not in m, leak
    assert "[CUSTOMER-1]" in m and "[PHONE-1]" in m and "[EMAIL-1]" in m
    assert privacy.unmask(m, mp) == t
    assert privacy.mask("same 01712345678 and 01712345678")[0].count("[PHONE-1]") == 2


def test_inbox_drafts_masked_and_private_note_only(monkeypatch):
    _setup()
    sent, prompts = [], []

    def fake_request(method, url, params=None, json=None, headers=None, **kw):
        if method == "GET" and url.endswith("/conversations"):
            assert headers["api_access_token"] == "cw-secret-token-123" and "/accounts/7/" in url
            return Resp({"data": {"payload": [{"id": 12, "meta": {"sender": {"name": "Rahim Uddin", "phone_number": "+8801712345678"}}},
                                              {"id": 13, "meta": {"sender": {"name": "Karim"}}}]}})
        if method == "GET" and url.endswith("/conversations/12/messages"):
            return Resp({"payload": [{"content": "Ami Rahim Uddin, 01712345678, order kothay?", "message_type": 0, "private": False},
                                     {"content": "internal note", "message_type": 1, "private": True},
                                     {"content": "assigned", "message_type": 2}]})
        if method == "GET" and url.endswith("/conversations/13/messages"):
            return Resp({"payload": [{"content": "Hi", "message_type": 0}, {"content": "Hello, dhonnobad", "message_type": 1}]})
        if method == "POST":
            sent.append((url, json))
            return Resp({"id": 1})
        raise AssertionError((method, url))
    monkeypatch.setattr(httpx, "request", fake_request)

    def llm(ws, system, user, task):
        prompts.append(system + user)
        return "Category: order status\nDraft reply: [CUSTOMER-1] bhai, apnar order check kore bolchi.\nEscalate: no\nMissing info: order number"
    try:
        out = inbox.inbox(Ctx(), llm)
        p = "\n".join(prompts)                                     # draft + self-review calls (saver brain)
        assert prompts and not any("dhonnobad" in x for x in prompts)  # chat 13: team already answered -> no AI call
        for leak in ("01712345678", "Rahim", "Uddin", "cw-secret"):
            assert leak not in p, leak
        assert "internal note" not in p and "[PHONE-1]" in p and "customer-support" in p.lower() or "Skill" in p
        assert "Rahim Uddin bhai" in out and "inbox note 12" in out and "[CUSTOMER-1]" not in out
        assert "team-er reply-i shesh" in out and sent == []          # nothing was sent anywhere
        c = Ctx()
        assert inbox.note(c, 12).startswith("✅") and c.asked == ["api.write"]
        url, body = sent[0]
        assert url.endswith("/accounts/7/conversations/12/messages") and body["private"] is True and "Rahim Uddin bhai" in body["content"]
        assert inbox.note(Ctx(allow=False), 12) == "DENIED" and len(sent) == 1
        assert "draft nai" in inbox.note(Ctx(), 999)
    finally:
        _cleanup(); inbox._DRAFTS.clear()


def test_inbox_needs_connector_and_permission():
    _cleanup()
    assert "Chatwoot connector nai" in inbox.inbox(Ctx(), None)
    _setup()
    try:
        assert inbox.inbox(Ctx(allow=False), None) == "DENIED"
    finally:
        _cleanup()


def test_cal_bookings(monkeypatch):
    _setup()
    def fake_request(method, url, params=None, json=None, headers=None, **kw):
        assert url == "https://api.cal.com/v2/bookings" and headers["cal-api-version"] == "2024-08-13" and headers["Authorization"].startswith("Bearer cal_live")
        return Resp({"status": "success", "data": [{"title": "Arabic demo", "start": "2026-11-10T14:00:00.000Z", "status": "accepted",
                                                    "attendees": [{"name": "Sara", "email": "s@x.com"}], "meetingUrl": "https://meet.example/abc"}]})
    monkeypatch.setattr(httpx, "request", fake_request)
    try:
        out = inbox.bookings(Ctx())
        assert "Arabic demo" in out and "Sara" in out and "08:00 PM" in out and "Tue 10 Nov" in out      # 14:00 UTC = 20:00 Bangladesh
        monkeypatch.setattr(httpx, "request", lambda *a, **k: Resp({"status": "success", "data": []}))
        assert "booking nai" in inbox.bookings(Ctx())
        monkeypatch.setattr(httpx, "request", lambda *a, **k: Resp({"error": "bad"}, 401))
        assert "❌ Cal.com: HTTP 401" in inbox.bookings(Ctx())
    finally:
        _cleanup()


def test_commands_and_apps_guide():
    assert agent.detect("inbox") == ("inbox",) and agent.detect("inbox note #12") == ("inbox_note", "12")
    assert agent.detect("bookings") == ("bookings",) and agent.detect("apps") == ("apps", "") and agent.detect("apps chatwoot") == ("apps", "chatwoot")
    assert agent.detect("app banao shop er") is None
    assert "curl" in agent.flow_apps("pibolt") and "NA" in agent.flow_apps("pibolt")
    assert "MIT" in agent.flow_apps("chatwoot") and "AGPL" in agent.flow_apps("calcom") and "nai" in agent.flow_apps("xx")
    allapps = agent.flow_apps("")
    for n in ("chatwoot", "calcom", "openwhispr", "cap", "openproject", "appflowy"):
        assert n in allapps
    from app.tools import connect as c
    assert c.PRESETS["chatwoot"]["header"] == "api_access_token" and c.PRESETS["calcom"]["extra_headers"]["cal-api-version"]
