"""'fix koro' after a build runs a real fix on that project and checks the page; chat never claims a fix; Site Kit never prints objects."""
import json
from pathlib import Path
from app import followup, design, sitebuilder, agent, db
from app.tools import sitecheck

SPEC = {"brand": "Noman", "lang": "bn", "pages": [{"slug": "index", "sections": [
    {"type": "hero", "title": "Ami Noman", "text": "Web developer", "cta": {"label": "Kaj dekhun", "href": "#features"},
     "badges": [{"icon": "check", "text": "5 bochor"}, {"icon": "star", "text": "100+ project"}]},
    {"type": "features", "title": "Seba", "items": ["Website", {"icon": "code", "title": "SaaS", "text": "Laravel"}]}]}]}


class Ctx:
    ws_id = 7
    def __init__(self): self.logs = []
    def log(self, m): self.logs.append(m)
    def need(self, *a): return True


def test_site_kit_never_prints_objects(tmp_path):
    design.render_site(json.loads(json.dumps(SPEC)), tmp_path)
    h = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "5 bochor" in h and "100+ project" in h and "SaaS" in h and "&#x27;icon" not in h and "{'" not in h
    assert sitecheck.static_check(str(tmp_path))[0] == []
    (tmp_path / "bad.html").write_text("<html><head><title>x</title><meta name=viewport></head><body><h1>a</h1>{&#x27;icon&#x27;: &#x27;check&#x27;}</body></html>")
    assert any("code / object" in i for i in sitecheck.static_check(str(tmp_path))[0])


def test_detect_only_about_the_last_project(tmp_path):
    db.set_setting("last_project_7", "")
    assert followup.detect("fix koro button er niche code", 7) is None          # nothing built yet
    followup.remember(7, tmp_path, "website", "portfolio")
    assert followup.detect("akono thik hoi nai", 7) == ("fix_last", str(tmp_path), "akono thik hoi nai")
    assert followup.detect("ei pic dekho code dekha jasse button er niche", 7, has_image=True)[0] == "fix_last"
    assert followup.detect("ami thik achi", 7) is None and followup.detect("kemon acho?", 7) is None
    assert followup.detect("build: notun site", 7) is None
    assert followup.detect("bangladesh er rajdhani ki?", 7) is None
    assert agent.detect is not None
    r = followup.chat_rule(7)
    assert "can NOT edit files" in r and "Never say you fixed" in r and str(tmp_path) in r and "`build:`" in r


def test_fix_rerenders_old_buggy_site_and_checks_it(tmp_path, monkeypatch):
    spec = json.loads(json.dumps(SPEC))
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "site.json").write_text(json.dumps(spec))
    (tmp_path / "index.html").write_text("<html><head><title>x</title><meta name=viewport></head><body><h1>a</h1>"
                                         "<span>{&#x27;icon&#x27;: &#x27;check&#x27;, &#x27;text&#x27;: &#x27;5 bochor&#x27;}</span></body></html>")
    monkeypatch.setattr(sitebuilder, "screenshots", lambda t: [])
    seen = []
    def llm(ws, system, user, task="research", images=None):
        seen.append((task, user))
        if task == "vision":
            return "Under the hero buttons raw objects like {'icon': 'check'} are shown."
        return json.dumps(spec)
    out = followup.fix(Ctx(), str(tmp_path), "button er niche code dekha jacche", llm, imgs=[{"mime": "image/png", "b64": "AA=="}])
    assert out.startswith("✅ Thik korechi") and "[[open:" in out and "[[details]]" in out
    assert any("raw objects" in u for t, u in seen if t == "strategy")                       # the screenshot description reached the fix
    assert any("code / object" in u for t, u in seen if t == "strategy")                     # so did the automatic page check
    assert "{&#x27;icon" not in (tmp_path / "index.html").read_text(encoding="utf-8")
    assert json.loads(db.get_setting("last_project_7"))["path"] == str(tmp_path)


def test_fix_reports_honestly_when_still_broken(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html><head><title>x</title><meta name=viewport></head><body><h1>a</h1>[object Object]</body></html>")
    from app.tools import ship
    monkeypatch.setattr(ship, "ship", lambda ctx, folder, instr, *a, **k: "code agent ran\n✅ test PASS")
    monkeypatch.setattr(sitebuilder, "screenshots", lambda t: [])
    out = followup.fix(Ctx(), str(tmp_path), "fix koro", lambda *a, **k: "")
    assert out.startswith("❌ Ekhono thik hoy ni") and "object" in out


def test_finds_project_built_before_tracking_and_uses_earlier_complaints(tmp_path, monkeypatch):
    import time as _t
    db.set_setting("last_project_8", "")
    site = tmp_path / "tmi-amake-1-page-1ta"
    site.mkdir()
    (site / "index.html").write_text("<html><head><title>x</title><meta name=viewport></head><body><h1>a</h1>ok</body></html>")
    db.x("INSERT INTO runs(id,ts,ws_id,user,text,status,result) VALUES(?,?,?,?,?,?,?)",
         ("r8", _t.time() - 3600, 8, "Noman", "build: portfolio", "done", f"🏗 website project: {site}\n📄 3 ta file:"))
    assert followup.detect("fix koro", 8) == ("fix_last", str(site), "fix koro")
    assert followup.detect("jeita tmi baniyeso", 8)[0] == "fix_last"
    assert followup.detect("website jeita baniyeso oitar j problem ami bolechi oita fix koro", 8)[0] == "fix_last"
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(8,'user','button er niche code dekha jacche',?)", (_t.time(),))
    seen = []
    from app.tools import ship
    def fake_ship(ctx, folder, instr, *a, **k):
        seen.append(instr); return "✅ test PASS"
    monkeypatch.setattr(ship, "ship", fake_ship)
    monkeypatch.setattr(sitebuilder, "screenshots", lambda t: [])
    class C8(Ctx):
        ws_id = 8
    followup.fix(C8(), str(site), "fix koro", lambda *a, **k: "")
    assert "button er niche code dekha jacche" in seen[0]


def test_fix_never_says_done_when_the_agent_failed(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html><head><title>x</title><meta name=viewport></head><body><h1>a</h1>ok</body></html>")
    from app import agentcore
    monkeypatch.setattr(agentcore, "native_ready", lambda ws=0: True)
    monkeypatch.setattr(agentcore, "run", lambda *a, **k: "❌ Kaj shesh hoy ni: AI uttor dicchhe na (Gemini HTTP 400).\n[[details]]\nlong log")
    monkeypatch.setattr(sitebuilder, "screenshots", lambda t: [])
    out = followup.fix(Ctx(), str(tmp_path), "fix koro", lambda *a, **k: "")
    assert out.startswith("❌ Kaj shesh hoy ni") and "Thik korechi" not in out.split("[[details]]")[0]
