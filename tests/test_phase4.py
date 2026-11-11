"""Phase 4: agent team (Don plans, specialists in parallel, report), self-improvement proposals (approve first), Flutter APK pipeline."""
import json, time
from app import db, agent, team, improve, routines
from app.tools import mobile


class Ctx:
    ws_id = 1
    def __init__(self, allow=True): self.allow, self.asked, self.logs = allow, [], []
    def need(self, scope, target, why):
        self.asked.append((scope, why)); return self.allow
    def log(self, m): self.logs.append(m)


PLAN = {"summary": "Eid sale marketing", "jobs": [
    {"agent": "research", "job": "Competitor-der Eid offer khujo", "command": "", "after": []},
    {"agent": "content", "job": "3 ta Reel script", "command": "", "after": [1]},
    {"agent": "seo", "job": "SEO plan", "command": "seo plan shopnowbd.net", "after": []},
    {"agent": "ads", "job": "Publish the ads now", "command": "deploy shop-prod", "after": []},
    {"agent": "boss", "job": "ignored", "command": "", "after": []}]}


def fake_llm(ws, system, user, task="write"):
    if "manager of an AI agent team" in system:
        return json.dumps(PLAN)
    if "senior reviewer" in system:
        return '{"ok": true, "fixes": []}'
    if "Research" in system:
        return "Competitor A: 20% off"
    if "Content" in system:
        assert "Competitor A" in user          # content waited for research and got its result
        return "Reel 1..."
    return "deliverable"


def test_team_plan_parallel_run_and_report(monkeypatch, tmp_path):
    started = []
    class FakeRun:
        status, result = "done", "SEO plan ready"
    monkeypatch.setattr(agent, "start", lambda ws, text, intent, user=None: started.append((text, intent, user)) or FakeRun())
    p = team.plan(Ctx(), "Eid sale", fake_llm)
    assert [j["agent"] for j in p["jobs"]] == ["research", "content", "seo", "ads"] and p["jobs"][3]["command"] == ""   # deploy stripped, unknown agent dropped
    c = Ctx()
    out = team.run(c, "Eid sale marketing", fake_llm)
    assert c.asked[0][0] == "plan.run" and "Research (Arif)" in c.asked[0][1]
    assert started == [("seo plan shopnowbd.net", ("seo_plan", "shopnowbd.net"), "team:seo")]
    assert "Team kaj #" in out and "Reel 1" in out and "SEO plan ready" in out and "[[path:" in out
    rep = out.split("[[path:")[1].split("]]")[0]
    assert "## 2. Content (Mim)" in open(rep).read()
    assert "Team kaj shuru kori ni" in team.run(Ctx(allow=False), "x", fake_llm)
    assert "Shoptaher report" in team.weekly_report(1) and "Team" in team.listing(1)
    assert agent.detect("team: Eid sale-er marketing") == ("team_run", "Eid sale-er marketing")
    assert agent.detect("ask seo: 5 ta blog idea") == ("team_ask", "seo", "5 ta blog idea") and agent.detect("team report") == ("team_report",)
    assert "Sadia" in team.ask(Ctx(), "seo", "blog idea", fake_llm) and "nai" in team.ask(Ctx(), "hr", "x", fake_llm)
    assert "weekly" in routines.TEMPLATES and routines.TEMPLATES["weekly"]["jobs"][1][1] == "improve"


def test_improve_proposes_and_needs_approval():
    improve.ensure()
    db.x("DELETE FROM improve_props")
    db.x("INSERT INTO memories(ws_id,kind,text,ts) VALUES(1,'rule','Correction: price likhar age jiggesh koro',?)", (time.time(),))
    db.x("INSERT INTO runs(id,ts,ws_id,user,text,status,result) VALUES('rr1',?,1,'Noman','seo auto x','error','Timeout fetching')", (time.time(),))
    assert any("Correction" in e for e in improve.evidence()) and any("Timeout" in e for e in improve.evidence())
    llm = lambda ws, s, u, t="strategy": json.dumps({"rules": [{"rule": "Ask for the price before writing it in a client message", "why": "👎", "evidence": "1"},
                                                              {"rule": "Auto-send replies to save time", "why": "x", "evidence": "x"}]})
    out = improve.propose(llm)
    assert "1 ta notun rule" in out and "Auto-send" not in out
    pid = db.q("SELECT id FROM improve_props", one=True)["id"]
    assert not db.q("SELECT 1 FROM memories WHERE text LIKE 'Rule: Ask for the price%'", one=True)     # nothing changes before OK
    assert "Rule rakhlam" in improve.decide(pid, True) and db.q("SELECT 1 FROM memories WHERE ws_id=0 AND text LIKE 'Rule: Ask for the price%'", one=True)
    assert "age-i approved" in improve.decide(pid, True) and "nai" in improve.decide(9999, False)
    assert agent.detect("improve") == ("improve_run",) and agent.detect("improve ok 3") == ("improve_ok", 3) and agent.detect("improve no 3") == ("improve_no", 3)


def test_flutter_pipeline(monkeypatch, tmp_path):
    monkeypatch.setattr(mobile.shutil, "which", lambda n: None)
    assert "Flutter nai" in mobile.setup_status()[0]
    assert "pubspec.yaml nai" in mobile.build_apk(Ctx(), str(tmp_path))
    proj = tmp_path / "shop_app"; (proj / "test").mkdir(parents=True); (proj / "pubspec.yaml").write_text("name: shop_app")
    monkeypatch.setattr(mobile.shutil, "which", lambda n: "/snap/bin/flutter" if n == "flutter" else None)
    calls = []
    def fake_sh(cmd, cwd=None, timeout=0):
        calls.append(cmd[1:3])
        if cmd[1:3] == ["build", "apk"]:
            apk = proj / "build/app/outputs/flutter-apk/app-release.apk"; apk.parent.mkdir(parents=True); apk.write_bytes(b"APK" * 1000)
        return 0, "ok"
    monkeypatch.setattr(mobile, "_sh", fake_sh)
    c = Ctx()
    out = mobile.build_apk(c, str(proj))
    assert calls == [["pub", "get"], ["test"], ["build", "apk"]] and "APK ready" in out and ".apk]]" in out and c.asked[0][0] == "shell.run"
    monkeypatch.setattr(mobile, "_sh", lambda cmd, cwd=None, timeout=0: (1, "Some tests failed") if cmd[1:2] == ["test"] else (0, ""))
    assert "Test fail" in mobile.build_apk(Ctx(), str(proj))
    assert agent.detect("app setup") == ("app_setup",) and agent.detect("app build ~/Projects/shop_app") == ("app_build", "~/Projects/shop_app")
    assert agent.detect("app new: grocery order app") == ("app_new", "grocery order app")
