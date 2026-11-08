"""Brain: understand -> plan -> approve -> do -> re-plan; goals become schedules; daily brief."""
import json, datetime as dt
import pytest
from app import db, agent, brain


def test_understand_routes_plain_language():
    llm = lambda s, u: '{"action":"seo_auto","args":{"site":"shopnowbd.net"},"question":""}'
    assert brain.understand(0, "shopnowbd.net er SEO ta kore dao", llm)["intent"] == ("seo_auto", "shopnowbd.net")
    q = brain.understand(0, "amar project e login page banao", lambda s, u: '{"action":"dev","args":{"task":"login page"},"question":"Kon folder e project ta?"}')
    assert q["intent"] is None and "folder" in q["question"]
    d = brain.understand(0, "live e pathiye dao", lambda s, u: '{"action":"deploy","args":{"target":"prod"}}')
    assert d["intent"] is None and "deploy" in d["question"]                  # never deploys on its own
    assert brain.understand(0, "SEO ki?", lambda s, u: '{"action":"chat","args":{}}')["intent"] is None
    assert brain.to_intent("dev", {"folder": "~/p", "task": "fix cart"}) == ("dev", "~/p", "fix cart", None)
    assert brain.looks_like_task("amar site er seo kore dao") and not brain.looks_like_task("hi")


PLAN = {"goal": "fix cart", "steps": [{"step": "read code", "command": ""}, {"step": "fix + test", "command": "dev ~/p: fix cart"}],
        "you_do": ["final deploy"], "risks": ["db"], "done_when": "tests pass"}


@pytest.fixture
def gate(monkeypatch):
    calls = {"dispatch": [], "need": []}
    monkeypatch.setattr(agent.router, "choose", lambda *a, **k: ("cloud", "test"))
    monkeypatch.setattr(agent.brain, "make_plan", lambda ws, intent, text, llm=None: json.loads(json.dumps(PLAN)))
    def fake_dispatch(run, intent):
        calls["dispatch"].append(intent); return "DONE " + intent[0]
    monkeypatch.setattr(agent, "dispatch", fake_dispatch)
    db.x("DELETE FROM settings WHERE key='plan_mode'")
    return calls


def _run(text, allow, calls):
    r = agent.Run(1, text)
    def need(scope, target, why):
        calls["need"].append((scope, why)); return allow
    r.need = need
    return r


def test_plan_first_then_work_with_plan_in_task(gate):
    r = _run("cart fix koro", True, gate)
    agent._execute(r, ("dev", "~/p", "fix cart", None))
    assert gate["need"][0][0] == "plan.run" and "🧭 PLAN" in gate["need"][0][1] and "Tomake korte hobe" in gate["need"][0][1]
    intent = gate["dispatch"][0]
    assert intent[0] == "dev" and "Approved plan" in intent[2] and r.result == "DONE dev"


def test_plan_rejected_nothing_runs(gate):
    r = _run("cart fix koro", False, gate)
    agent._execute(r, ("dev", "~/p", "fix cart", None))
    assert not gate["dispatch"] and "Plan approve hoyni" in r.result


def test_small_jobs_skip_plan_and_mode_off(gate):
    r = _run("lessons", True, gate)
    agent._execute(r, ("lessons",))
    assert not gate["need"] and gate["dispatch"] == [("lessons",)]
    db.set_setting("plan_mode", "off")
    try:
        agent._execute(_run("x", True, gate), ("dev", "~/p", "t", None))
        assert len(gate["need"]) == 0
    finally:
        db.x("DELETE FROM settings WHERE key='plan_mode'")


def test_goal_steps_execute_and_replan_on_failure():
    plan = {"goal": "g", "steps": [{"step": "seo", "command": "seo auto shop.example"}, {"step": "ship it", "command": "deploy app-prod"},
                                   {"step": "blog", "command": "blog likho: saree guide"}]}
    done = []
    def dispatch(run, intent):
        done.append(intent)
        return "Error: wordpress connector nai" if intent[0] == "seo_post" else "ok"
    llm = lambda s, u: json.dumps({"goal": "fix", "steps": [{"step": "add WordPress connector", "command": "", "needs_you": True}]})
    r = agent.Run(1, "x")
    out = brain.run_goal_steps(r, brain.make_plan.__globals__["json"].loads(json.dumps(plan)), dispatch, agent.detect, llm)
    assert done == [("seo_auto", "shop.example"), ("seo_post", "saree guide")]       # deploy was never executed
    assert "eta tumi nije chalao" in out and "add WordPress connector" in out and "❌" in out


def test_make_plan_strips_forbidden_commands():
    p = brain.make_plan(0, ("plan",), "launch", lambda s, u: json.dumps({"goal": "g", "steps": [{"step": "go live", "command": "deploy prod"}, {"step": "x", "command": "seo apply all"}]}))
    assert all(s["command"] == "" and s["needs_you"] for s in p["steps"])


def test_goal_becomes_schedule_after_approval():
    db.x("DELETE FROM workflows")
    jobs = {"summary": "SEO protimash", "jobs": [
        {"name": "weekly seo", "command": "seo auto shop.example", "schedule": "weekly mon 10:00"},
        {"name": "bad sched", "command": "seo plan shop.example", "schedule": "whenever"},
        {"name": "evil", "command": "deploy app-prod", "schedule": "daily 09:00"},
        {"name": "blog", "command": "blog likho: saree care", "schedule": "every 72 h"}]}
    r = agent.Run(1, "goal")
    asked = []
    r.need = lambda s, t, w: asked.append(w) or True
    out = brain.goal(r, "shop er SEO protimash thik rakho", lambda s, u: json.dumps(jobs))
    rows = db.q("SELECT command, schedule FROM workflows ORDER BY id")
    assert [x["command"] for x in rows] == ["seo auto shop.example", "blog likho: saree care"] and "✅" in out and asked
    assert agent.detect("goal: shop er SEO thik rakho") == ("goal", "shop er SEO thik rakho")


def test_weekly_schedule_and_brief():
    now = dt.datetime(2026, 11, 9, 10, 5)            # a Monday
    assert agent._due({"schedule": "weekly mon 10:00", "last_run": 0}, now)
    assert not agent._due({"schedule": "weekly tue 10:00", "last_run": 0}, now)
    from app.tools import seoauto
    seoauto.ensure(); db.x("DELETE FROM seo_changes")
    seoauto.queue(0, "s", "meta", "pages/1", "wp", "/wp/v2/pages/1", {"a": 1}, "x")
    b = brain.brief(0)
    assert "1 ta SEO change" in b and "AI khoroch" in b
    assert agent.detect("aj ki korbo?") == ("brief",)


def test_chat_understands_and_asks(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as m
    c = TestClient(m.app); A = {"x-token": m.TOKEN}
    monkeypatch.setattr(m.router, "choose", lambda *a, **k: ("cloud", "t"))
    monkeypatch.setattr(m.brain, "understand", lambda ws, text, llm=None: {"intent": None, "question": "Kon site er SEO?"})
    r = c.post("/api/chat", json={"ws": 1, "text": "amar site er seo kore dao"}, headers=A).json()
    assert r["reply"] == "Kon site er SEO?" and r["task_type"] == "clarify"
    started = {}
    monkeypatch.setattr(m.brain, "understand", lambda ws, text, llm=None: {"intent": ("seo_auto", "shop.example"), "question": ""})
    monkeypatch.setattr(m.agent, "start", lambda ws, text, intent, user="": started.setdefault("i", intent) and type("R", (), {"id": "r1"})())
    r = c.post("/api/chat", json={"ws": 1, "text": "shop.example er seo kore dao"}, headers=A).json()
    assert started["i"] == ("seo_auto", "shop.example") and r["run_id"] == "r1"
