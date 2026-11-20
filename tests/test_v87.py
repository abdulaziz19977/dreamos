import datetime as dt
import json

import pytest

from app import arabic, db, domains, smartchat, talk, trackers


class Ctx:
    def __init__(self, ws_id=0, allow=True, unattended=False):
        self.ws_id, self.unattended, self.allow, self.asked = ws_id, unattended, allow, []

    def need(self, scope, target, why=""):
        self.asked.append((scope, target))
        return self.allow

    def log(self, m):
        pass


@pytest.fixture(autouse=True)
def _reset():
    db.set_setting("talk_mode", "on")
    db.set_setting("chat_depth", "")
    db.set_setting("reply_style", "short")
    yield
    db.set_setting("talk_mode", "on")


# ---------------------------------------------------------------- talk control
def test_talk_detect_modes():
    assert talk.detect("kotha bolo na") == ("talk", "text")
    assert talk.detect("Don, voice off") == ("talk", "text")
    assert talk.detect("mute") == ("talk", "text")
    assert talk.detect("ami chai na tumi kotha bolo") == ("talk", "text")
    assert talk.detect("chup thako") == ("talk", "quiet")
    assert talk.detect("quiet mode") == ("talk", "quiet")
    assert talk.detect("disturb korba na") == ("talk", "quiet")
    assert talk.detect("kotha bolo") == ("talk", "on")
    assert talk.detect("voice on") == ("talk", "on")
    assert talk.detect("unmute") == ("talk", "on")
    assert talk.detect("talk status") == ("talk", "status")


def test_talk_detect_ignores_normal_sentences():
    assert talk.detect("amar client kotha bolo na keno?") is None
    assert talk.detect("kotha bola on") is None                 # hands-free conversation command keeps its own meaning
    assert talk.detect("voice bangla shadhin") is None
    assert talk.detect("explain how voice recognition works in detail please now") is None
    assert talk.detect("") is None


def test_talk_modes_control_speak_and_proactive():
    assert talk.mode() == "on" and talk.voice_allowed() and talk.proactive_allowed()
    talk.handle("text")
    assert talk.mode() == "text" and not talk.voice_allowed() and talk.proactive_allowed()
    talk.handle("quiet")
    assert talk.mode() == "quiet" and not talk.proactive_allowed()
    assert talk.strip_speak({"speak": "hello", "x": 1}) == {"speak": None, "x": 1}
    reply, sp = talk.handle("on")
    assert sp and talk.strip_speak({"speak": "hello"})["speak"] == "hello"
    assert "Ekhon" in talk.handle("status")[0]


def test_talk_via_chat_api_and_say_strips_speech():
    from fastapi.testclient import TestClient
    from app import main
    c = TestClient(main.app)
    h = {"x-token": main.TOKEN}
    r = c.post("/api/chat", json={"ws": 1, "text": "chup thako"}, headers=h).json()
    assert r["task_type"] == "talk" and r["talk"] == "quiet" and r["speak"] is None
    assert db.get_setting("talk_mode") == "quiet"
    assert c.get("/api/state?ws=1", headers=h).json()["talk"] == "quiet"
    # hello is silent in quiet mode
    assert c.get("/api/don/hello?ws=1", headers=h).json() == {}
    # "ok Don" is user-initiated: still answers, but never with a voice text
    r = c.post("/api/chat", json={"ws": 1, "text": "ok Don"}, headers=h).json()
    assert r["task_type"] == "persona" and r["speak"] is None
    r = c.post("/api/chat", json={"ws": 1, "text": "kotha bolo"}, headers=h).json()
    assert r["talk"] == "on" and r["speak"]
    r = c.post("/api/chat", json={"ws": 1, "text": "ok Don"}, headers=h).json()
    assert r["speak"]
    # settings API (admin) can set it too
    c.post("/api/settings", json={"talk_mode": "text"}, headers=h)
    assert talk.mode() == "text"


def test_announce_is_silent_unless_talk_on():
    from fastapi.testclient import TestClient
    from app import main, tasks as tk
    import time
    c = TestClient(main.app)
    h = {"x-token": main.TOKEN}
    tk.ANNOUNCE.append((time.time(), 1, "⏰ test", "ঠিক আছে"))
    talk.set_mode("text")
    items = c.get("/api/tasks/announce?ws=1&since=0", headers=h).json()["items"]
    assert items and all(i["speak"] is None for i in items) and items[-1]["text"] == "⏰ test"
    talk.set_mode("on")
    items = c.get("/api/tasks/announce?ws=1&since=0", headers=h).json()["items"]
    assert items[-1]["speak"]


def test_ui_has_three_mode_toggle():
    from pathlib import Path
    html = (Path(__file__).parent.parent / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'id="talkSeg"' in html and "talkApply('quiet',true)" in html and "S.talk" in html and "talk_mode" in html


# ---------------------------------------------------------------- smart chat
def test_depth_classifier():
    assert smartchat.depth("hi") == "simple"
    assert smartchat.depth("dollar rate ki") in ("simple", "medium")
    assert smartchat.depth("why does my WordPress site get slow after plugin update? explain step by step and compare caching options") == "deep"
    assert smartchat.depth("কেন আমার সাইট স্লো হচ্ছে? বুঝিয়ে বলো") == "deep"
    assert smartchat.depth("Traceback (most recent call last):\n  File x line 3\nValueError") == "deep"
    assert smartchat.depth("shopnowbd er jonno ekta plan likho " + "word " * 12) in ("medium", "deep")
    assert smartchat.depth("x" * 700) == "deep"


def test_system_block_modes():
    db.set_setting("chat_depth", "smart")
    b = smartchat.system_block("why is my site slow? explain and compare options step by step")
    assert "Today is" in b and "THINK FIRST" in b and "nishchit na" in b and "hard or high-stakes" in b
    assert "1-3 short sentences" in smartchat.system_block("hi")
    assert "FRESHNESS" in smartchat.system_block("bitcoin er latest price koto")
    assert "FRESHNESS" not in smartchat.system_block("hello")
    assert "CONTEXT" in smartchat.system_block("oita abar bolo")
    assert "hard or high-stakes" not in smartchat.system_block("why is my site slow? explain and compare options step by step", voice=True)
    db.set_setting("chat_depth", "short")
    assert smartchat.system_block("why explain compare plan").startswith("LENGTH:")
    db.set_setting("chat_depth", "full")
    assert smartchat.system_block("anything") == ""
    db.set_setting("chat_depth", "")
    db.set_setting("reply_style", "full")                      # older installs
    assert smartchat.chat_depth() == "full"
    db.set_setting("reply_style", "short")
    assert smartchat.chat_depth() == "smart"


def test_repeat_target():
    ws = 871
    for t in ("seo audit https://a.com", "abar koro"):
        db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (ws, "user", t, 1.0))
    assert smartchat.repeat_target(ws, "abar koro") == "seo audit https://a.com"
    assert smartchat.repeat_target(ws, "again") == "seo audit https://a.com"
    assert smartchat.repeat_target(ws, "ager ta abar") == "seo audit https://a.com"
    assert smartchat.repeat_target(ws, "abar bolbo na ami kichu") is None
    assert smartchat.repeat_target(872, "abar koro") is None


def test_repeat_flows_through_chat(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    c = TestClient(main.app)
    h = {"x-token": main.TOKEN}
    c.post("/api/chat", json={"ws": 1, "text": "lead add Rahim: demo chay"}, headers=h)
    r = c.post("/api/chat", json={"ws": 1, "text": "abar koro"}, headers=h).json()
    assert r.get("run_id") and r["why"] == "lead_add"


def _msgs(ws, n):
    for i in range(n):
        db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (ws, "user" if i % 2 == 0 else "assistant", f"message {i} price 500 taka", float(i)))


def test_rolling_summary():
    ws = 873
    _msgs(ws, 12)
    assert not smartchat.need_summary(ws)
    assert smartchat.summarize(ws, lambda *a, **k: "should not run") == ""
    _msgs(ws, 20)                                               # 32 total -> 22 older than KEEP
    assert smartchat.need_summary(ws)
    seen = {}

    def fake(ws_id, system, user, task, fresh=False):
        seen["user"] = user
        return "- Decision: price 500 taka\n- Open: demo date"
    out = smartchat.summarize(ws, fake)
    assert "Decision" in out and "message" in seen["user"] and "(none)" in seen["user"]
    assert "Earlier in this chat" in smartchat.summary_block(ws) and "price 500" in smartchat.summary_block(ws)
    assert not smartchat.need_summary(ws)                       # only the last KEEP are unsummarised now
    _msgs(ws, 20)
    smartchat.summarize(ws, fake)
    assert "Decision: price 500" in seen["user"]                # previous summary is carried forward


def test_summary_masks_secrets():
    ws = 874
    for i in range(30):
        db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (ws, "user", "my key is AIzaSyA1234567890abcdefghijklmnopqrstuv12 ok", float(i)))
    seen = {}
    smartchat.summarize(ws, lambda ws_id, s, u, t, fresh=False: seen.setdefault("u", u) and "- ok")
    assert "AIzaSyA1234567890abcdefghijklmnopqrstuv12" not in seen["u"]


def test_think_three_passes_and_fallbacks():
    calls = []

    def llm(ws, system, user, task, fresh=False):
        calls.append(system[:20])
        if "strict reviewer" in system:
            return "- price is invented\n- no risks listed"
        if "Rewrite the DRAFT" in system:
            return "FINAL answer"
        return "DRAFT answer"
    ans, info = smartchat.think(1, "should I raise prices?", llm)
    assert ans == "FINAL answer" and info == {"passes": 3, "fixed": 2} and len(calls) == 3
    ans, info = smartchat.think(1, "q", lambda ws, s, u, t, fresh=False: "OK" if "strict reviewer" in s else "DRAFT")
    assert ans == "DRAFT" and info["passes"] == 2
    assert smartchat.think(1, "q", None) == ("", {"passes": 0})
    assert smartchat.think(1, "q", lambda *a, **k: "")[0] == ""
    out = smartchat.run_think(Ctx(1), "q?", llm)
    assert out.startswith("FINAL answer") and "Deep mode" in out and "2 ta shodhon" in out
    assert "AI connect nai" in smartchat.run_think(Ctx(1), "q?", None)


def test_think_detect_and_agent_route():
    from app import agent
    assert smartchat.detect("think: kon plan better, A na B?") == ("think", "kon plan better, A na B?")
    assert smartchat.detect("bhebe bolo: price koto howa uchit") == ("think", "price koto howa uchit")
    assert smartchat.detect("I think so") is None
    assert agent.detect("think: should we hire a freelancer for Meta ads?")[0] == "think"


def test_smart_prompt_reaches_chat(monkeypatch):
    from app import main
    db.set_setting("chat_depth", "smart")
    monkeypatch.setattr(main.router, "choose", lambda *a, **k: ("gemini", "test"))
    monkeypatch.setattr(main.router, "classify_smart", lambda *a, **k: "strategy")
    c = main._prepare({"ws": 1, "text": "why is a content marketing funnel leaking leads? explain the reasons and compare options"}, "Noman")
    assert "system" in c and "Today is" in c["system"] and "hard or high-stakes" in c["system"]
    assert "LENGTH: default 1-3" not in c["system"]


# ---------------------------------------------------------------- domains / fleet watch
def test_domain_parse_helpers():
    assert domains.norm_domain("https://www.Example.com/x") == "example.com"
    assert domains.norm_domain("nodot") == ""
    assert domains.parse_date("2027-03-01") == "2027-03-01"
    assert domains.parse_date("01-03-2027") == "2027-03-01"
    assert domains.parse_date("1 Mar 2027") == "2027-03-01"
    assert domains.parse_date("nonsense") == ""
    assert domains.days_left("2027-03-11", dt.date(2027, 3, 1)) == 10


def test_domain_add_manual_rdap_and_missing():
    ws = 881
    exp = (dt.date.today() + dt.timedelta(days=100)).isoformat()
    assert "100 din" in domains.add(ws, "a.com", exp)
    rd = lambda d: {"events": [{"eventAction": "registration", "eventDate": "2020-01-01T00:00:00Z"}, {"eventAction": "expiration", "eventDate": "2030-05-06T00:00:00Z"}]}
    out = domains.add(ws, "b.com", "", rdap=rd)
    assert "2030-05-06" in out and "[auto]" in out

    def boom(d):
        raise RuntimeError("no rdap")
    out = domains.add(ws, "c.com.bd", "", rdap=boom)
    assert "date pai ni" in out
    assert "tarikh" in domains.add(ws, "d.com", "zzz").lower()
    assert "thik na" in domains.add(ws, "bad", "")
    lst = domains.listing(ws)
    assert "a.com" in lst and "b.com" in lst and "c.com.bd" in lst and "expiry jana nai" in lst
    assert "track bondho" in domains.remove(ws, "a.com") and "a.com" not in domains.listing(ws)
    assert "track kora chhilo na" in domains.remove(ws, "zzz.com")


def test_domain_warning_fires_once_per_threshold():
    ws = 882
    today = dt.date(2027, 1, 1)
    domains.add(ws, "soon.com", "2027-01-20")                  # 19 days -> 30-day bucket
    lines, alerts = domains.check(ws, today=today)
    assert len(alerts) == 1 and "19 din" in alerts[0]
    lines, alerts = domains.check(ws, today=today + dt.timedelta(days=1))
    assert alerts == []                                        # same bucket: no repeat
    lines, alerts = domains.check(ws, today=dt.date(2027, 1, 8))        # 12 days -> 14 bucket: new alert
    assert len(alerts) == 1
    lines, alerts = domains.check(ws, today=dt.date(2027, 1, 21))       # expired
    assert alerts and "EXPIRE" in alerts[0]
    domains.add(ws, "far.com", "2028-01-01")
    lines, alerts = domains.check(ws, today=today)
    assert any("far.com" in ln for ln in lines) and not any("far.com" in a for a in alerts)


def test_domain_rdap_refresh_updates_date_and_resets_warning():
    ws = 883
    rd1 = lambda d: {"events": [{"eventAction": "expiration", "eventDate": "2027-01-10T00:00:00Z"}]}
    domains.add(ws, "auto.com", "", rdap=rd1)
    _, a = domains.check(ws, rdap=rd1, today=dt.date(2027, 1, 5))
    assert len(a) == 1
    rd2 = lambda d: {"events": [{"eventAction": "expiration", "eventDate": "2028-01-10T00:00:00Z"}]}       # renewed
    lines, a = domains.check(ws, rdap=rd2, today=dt.date(2027, 1, 6))
    assert a == [] and "2028-01-10" in lines[0]


def test_domain_run_check_notifies_only_when_unattended(monkeypatch):
    ws = 884
    soon = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    domains.add(ws, "x.com", soon)
    sent = []
    import app.agent as ag
    monkeypatch.setattr(ag, "notify", lambda t, b: sent.append((t, b)))
    out = domains.run_check(Ctx(ws, unattended=True))
    assert "x.com" in out and "Notun warning" in out and sent and "x.com" in sent[0][1]
    sent.clear()
    out = domains.run_check(Ctx(ws, unattended=True))
    assert sent == [] and "Notun warning" not in out


def test_fleet_watch_combines_sites_and_domains(monkeypatch):
    from app import wpbulk
    monkeypatch.setattr(wpbulk, "all_sites", lambda: [{"name": "shop", "url": "https://shop.example.com", "ssh": None}])
    fetch = lambda url: (200, 120, "<html>ok</html>")
    out = domains.watch(Ctx(885), fetch=fetch, ssl_fn=lambda h: 60)
    assert "Fleet health" in out and "shop" in out and "domain add shop.example.com" in out
    domains.add(885, "shop.example.com", (dt.date.today() + dt.timedelta(days=200)).isoformat())
    out = domains.watch(Ctx(885), fetch=fetch, ssl_fn=lambda h: 60)
    assert "Domain check" in out and "domain add" not in out


def test_domain_detect_and_routes():
    from app import agent, routines
    assert domains.detect("domain add example.com 2027-03-01") == ("domain_add", "example.com", "2027-03-01")
    assert domains.detect("domain add example.com") == ("domain_add", "example.com", "")
    assert domains.detect("domains") == ("domain_list",)
    assert domains.detect("domain check") == ("domain_check",)
    assert domains.detect("domain remove example.com") == ("domain_rm", "example.com")
    assert domains.detect("fleet watch") == ("fleet_watch",)
    assert domains.detect("fleet health") is None
    assert agent.detect("fleet watch")[0] == "fleet_watch"
    assert agent.detect("fleet health")[0] == "fleet_health"
    assert agent.detect("domain add a.com 2027-01-01")[0] == "domain_add"
    assert "fleetwatch" in routines.TEMPLATES and "leadfollow" in routines.TEMPLATES
    assert routines.TEMPLATES["fleetwatch"]["jobs"][0][1] == "fleet watch"
    assert routines.detect("routine on fleetwatch") == ("routine_on", "fleetwatch", "")


# ---------------------------------------------------------------- arabic reel pack
def test_reel_pack_content_and_no_repeat():
    ws = 891
    ctx = Ctx(ws)
    out = arabic.run_reel(ctx, "food", 5, None, False)
    assert "Reel pack" in out and "HOOK" in out and "SCENES" in out and "VOICE-OVER" in out and "CAPTION" in out and "#gulfarabic" in out and "#food" in out
    assert out.count("🎬 Scene") >= 6                          # hook scene + 5 words (+ last)
    assert db.q("SELECT COUNT(*) n FROM arabic_seen WHERE ws_id=?", (ws,), one=True)["n"] == 5
    out2 = arabic.run_reel(ctx, "food", 5, None, False)
    words1 = set(w for w in arabic.seen_text(ws).split("\n"))
    assert db.q("SELECT COUNT(*) n FROM arabic_seen WHERE ws_id=?", (ws,), one=True)["n"] == 10        # new words, no repeats
    assert "[[path:" in out2


def test_reel_detect():
    assert arabic.detect("arabic reel food") == ("arabic_reel", "food", 5, True)
    assert arabic.detect("arabic reel travel 7") == ("arabic_reel", "travel", 7, True)
    assert arabic.detect("arabic reel") == ("arabic_reel", "", 5, True)
    assert arabic.detect("arabic reel " + "very long topic sentence " * 3) is None
    assert arabic.detect("arabic food 10") == ("arabic", "food", 10, True)         # old command unchanged


# ---------------------------------------------------------------- lead follow-up
def test_parse_when():
    t = dt.date(2026, 11, 20)
    assert trackers._parse_when("aj", t) == "2026-11-20"
    assert trackers._parse_when("kal", t) == "2026-11-21"
    assert trackers._parse_when("porshu", t) == "2026-11-22"
    assert trackers._parse_when("3d", t) == "2026-11-23"
    assert trackers._parse_when("2 din", t) == "2026-11-22"
    assert trackers._parse_when("2026-12-01", t) == "2026-12-01"
    assert trackers._parse_when("01-12-2026", t) == "2026-12-01"
    assert trackers._parse_when("whenever", t) == ""


def test_lead_due_flow():
    ws = 892
    t = dt.date(2026, 11, 20)
    trackers.lead_add(ws, "Rahim", "demo chay")
    trackers.lead_add(ws, "Karim", "price jiggesh korse")
    trackers.lead_add(ws, "Salma")
    ids = [r["id"] for r in trackers._list(ws, "lead")][::-1]
    assert "follow-up 2026-11-18" in trackers.lead_due(ws, ids[0], "2026-11-18", t)
    trackers.lead_due(ws, ids[1], "aj", t)
    trackers.lead_due(ws, ids[2], "2026-12-30", t)
    assert "Tarikh bujhi ni" in trackers.lead_due(ws, ids[0], "someday", t)
    assert trackers.lead_due(ws, 99999, "kal", t) == "Lead #99999 nei."
    text, n = trackers.leads_due(ws, t)
    assert n == 2 and "Deri hoye geche" in text and "Rahim" in text and "Aj" in text and "Karim" in text and "Salma" not in text
    trackers.lead_stage(ws, ids[0], "won")                    # closed leads drop off the list
    text, n = trackers.leads_due(ws, t)
    assert n == 1 and "Rahim" not in text
    assert "follow-up 2026-11-18" in trackers.lead_show(ws, ids[0])
    assert trackers.leads_due(893, t)[1] == 0


def test_lead_due_detect():
    from app import agent
    assert trackers.detect("lead due 3 kal") == ("lead_due", 3, "kal")
    assert trackers.detect("lead due 12 2026-12-01") == ("lead_due", 12, "2026-12-01")
    assert trackers.detect("leads due") == ("leads_due",)
    assert trackers.detect("follow-ups") == ("leads_due",)
    assert trackers.detect("lead 3") == ("lead_show", 3)
    assert agent.detect("leads due")[0] == "leads_due"


def test_help_mentions_new_features():
    from pathlib import Path
    h = (Path(__file__).parent.parent / "app" / "data" / "help.md").read_text(encoding="utf-8")
    for k in ("kotha bolo na", "chup thako", "think:", "abar koro", "fleet watch", "domain add", "arabic reel", "lead due"):
        assert k in h, k
