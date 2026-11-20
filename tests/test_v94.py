import json
import threading
import time
from pathlib import Path

import pytest

from app import db


class Ctx:
    """Test stand-in for a Run: records what was asked."""

    def __init__(self, ws_id=991, answer="", unattended=False, user="Noman", can_ask=True):
        self.ws_id, self.unattended, self.user, self.logs, self.asked, self._answer = ws_id, unattended, user, [], [], answer
        self.questions = None
        if can_ask:
            self.ask_choices = self._ask_choices

    def _ask_choices(self, qs, text):
        self.questions, self.text = qs, text
        return self._answer

    def need(self, scope, target, why=""):
        self.asked.append((scope, target))
        return True

    def log(self, m):
        self.logs.append(m)

    def event(self, *a, **k):
        pass


QJSON = json.dumps({"questions": [
    {"q": "Website ta kon bhashay hobe?", "multi": False, "options": [{"label": "Bangla", "note": "BD customer-er jonno"}, {"label": "English"}, {"label": "Dui bhashay"}]},
    {"q": "Kon feature lagbe?", "multi": True, "options": [{"label": "WhatsApp order button"}, {"label": "bKash payment"}, {"label": "Blog"}]},
    {"q": "Style kemon?", "options": [{"label": "Simple, clean"}, {"label": "Colorful"}]}]})


@pytest.fixture(autouse=True)
def _reset():
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (991, "t94", time.time()))
    yield
    db.set_setting("ask_first", "")


def _qs():
    from app import askfirst
    return askfirst.clean(json.loads(QJSON))


# ================================================================ cleaning what the AI returns
def test_clean_keeps_good_questions_and_drops_junk():
    from app import askfirst
    raw = {"questions": [
        {"q": "  Bhasha   kon?  ", "options": [{"label": "Bangla", "note": "x" * 300}, {"label": "bangla"}, {"label": "English"}, "Dui", "Aro", "Beshi"]},
        {"q": "Bhasha kon?", "options": [{"label": "A"}, {"label": "B"}]},                      # duplicate question
        {"q": "Ekta-i option", "options": [{"label": "Only"}]},                                  # < 2 options
        {"q": "x", "options": [{"label": "A"}, {"label": "B"}]},                                 # too short
        "not a dict",
        {"q": "Q3 kemon?", "multi": 1, "options": ["A", "B"]},
        {"q": "Q4 kemon?", "options": ["A", "B"]}, {"q": "Q5 kemon?", "options": ["A", "B"]}, {"q": "Q6 kemon?", "options": ["A", "B"]}]}
    got = askfirst.clean(raw)
    assert [q["q"] for q in got] == ["Bhasha kon?", "Q3 kemon?", "Q4 kemon?", "Q5 kemon?"]       # max 4
    assert [o["label"] for o in got[0]["options"]] == ["Bangla", "English", "Dui", "Aro"]        # dup label dropped, max 4
    assert len(got[0]["options"][0]["note"]) <= 120 and got[1]["multi"] is True
    assert askfirst.clean(None) == [] and askfirst.clean({"questions": "x"}) == [] and askfirst.clean({"questions": []}) == []


def test_make_questions_survives_bad_ai_output():
    from app import askfirst
    assert askfirst.make_questions(1, "t", lambda *a, **k: "Sure! " + QJSON + " done") and len(askfirst.make_questions(1, "t", lambda *a, **k: QJSON)) == 3
    assert askfirst.make_questions(1, "t", lambda *a, **k: "no json here") == []
    assert askfirst.make_questions(1, "t", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down"))) == []
    assert askfirst.make_questions(1, "t", lambda *a, **k: '{"questions":[]}') == []


# ================================================================ when to ask
def test_which_requests_get_questions():
    from app import askfirst as a
    assert a.is_build_task("build: kapor-er dokan", explicit=True)
    assert a.is_build_task("ekta school-er website banao Bangla te")
    assert a.is_build_task("make a landing page for my plugin")
    assert a.is_build_task("amake ekta CRM software baniye dao")
    assert not a.is_build_task("amar site er seo fix koro")                                # a fix, not a build
    assert not a.is_build_task("website ta improve koro")
    assert not a.is_build_task("backup now")
    assert not a.is_build_task("ekta website banao, prosno korba na")                      # skip phrase
    assert not a.is_build_task("make a landing page, just build")
    assert not a.is_build_task("build a website\n\n" + a.MARK + "\n- x → y")                # already answered
    assert not a.is_build_task("build: ", explicit=True) and not a.is_build_task("short")


def test_commands_on_off_status_owner_only_default_on():
    from app import agent, askfirst
    assert askfirst.enabled()
    assert agent.detect("ask first off") == ("askfirst_off", "") and agent.detect("prosno on") == ("askfirst_on", "")
    assert agent.detect("ask first status") == ("askfirst_status", "")
    assert agent.detect("ask first now please") is None
    assert "⛔" in askfirst.run_cmd(Ctx(user="stranger"), ("askfirst_off", "")) and askfirst.enabled()
    assert "OFF" in askfirst.run_cmd(Ctx(), ("askfirst_off", "")) and not askfirst.enabled()
    assert "OFF" in askfirst.run_cmd(Ctx(), ("askfirst_status", ""))
    assert "ON" in askfirst.run_cmd(Ctx(), ("askfirst_on", "")) and askfirst.enabled()


# ================================================================ reading the answer
def test_resolve_ui_json_single_multi_other_and_invalid():
    from app import askfirst
    qs = _qs()
    ans = json.dumps({"a": [{"pick": ["English"], "other": ""}, {"pick": ["WhatsApp order button", "Blog"], "other": "Facebook pixel-o"}, {"pick": [], "other": ""}],
                      "extra": "logo ta sobuj hobe"})
    pairs, extra, auto = askfirst.resolve(qs, ans)
    assert pairs[0][:2] == (qs[0]["q"], "English") and pairs[0][2] is False
    assert pairs[1][1] == "WhatsApp order button, Blog, Facebook pixel-o"
    assert pairs[2][1] == "Simple, clean" and pairs[2][2] is True                      # unanswered -> recommended (first)
    assert extra == "logo ta sobuj hobe" and auto is False
    # a made-up option label is not trusted; single choice keeps only the first valid one
    pairs, _, _ = askfirst.resolve(qs, json.dumps({"a": [{"pick": ["Hack"], "other": "Arabic"}, {"pick": ["Blog", "nope"]}, {"pick": ["Colorful", "Simple, clean"]}]}))
    assert pairs[0][1] == "Arabic" and pairs[1][1] == "Blog" and pairs[2][1] == "Colorful"
    pairs, _, auto = askfirst.resolve(qs, json.dumps({"auto": True}))
    assert auto and all(p[2] for p in pairs) and pairs[0][1] == "Bangla"
    askfirst.resolve(qs, '{"a": "garbage", "extra": 5}')                                # never raises


def test_resolve_plain_text_replies_for_telegram_style_chats():
    from app import askfirst
    qs = _qs()
    p, e, a = askfirst.resolve(qs, "1b 2a,c 3b")
    assert [x[1] for x in p] == ["English", "WhatsApp order button, Blog", "Colorful"] and not a and e == ""
    p, _, _ = askfirst.resolve(qs, "1) b  2) b")
    assert p[0][1] == "English" and p[1][1] == "bKash payment" and p[2][2] is True
    p, _, _ = askfirst.resolve(qs, "b a b")                                              # one letter per question, in order
    assert [x[1] for x in p][:1] == ["English"] and p[2][1] == "Colorful"
    for ok in ("ok", "", "  ", "Tumi thik koro", "default"):
        p, e, a = askfirst.resolve(qs, ok)
        assert a and e == "" and all(x[2] for x in p), ok
    p, e, a = askfirst.resolve(qs, "amar dokan kapor-er, 5 ta page lagbe")                # free text = extra requirement, options default
    assert e.startswith("amar dokan") and all(x[2] for x in p) and not a
    p, e, _ = askfirst.resolve(qs, "1a ar logo ta lal hobe, footer-e map dao")
    assert p[0][1] == "Bangla" and p[0][2] is False and "logo ta lal" in e
    askfirst.resolve(qs, "9z 0a 5b")                                                      # out-of-range never raises


def test_refine_adds_a_marker_choices_and_notes_what_was_defaulted():
    from app import askfirst
    qs = _qs()
    pairs, extra, _ = askfirst.resolve(qs, json.dumps({"a": [{"pick": ["English"]}], "extra": "dark mode"}))
    out = askfirst.refine("build: dokan", pairs, extra)
    assert out.startswith("build: dokan") and askfirst.MARK in out
    assert "Website ta kon bhashay hobe? → English" in out and "recommended dhora holo" in out and "dark mode" in out
    assert not askfirst.is_build_task(out)                                                # never asks twice for the same task


def test_text_form_has_letters_stars_and_the_reply_hint():
    from app import askfirst
    t = askfirst.text_form(_qs())
    assert "1) Website ta kon bhashay hobe?" in t and "a) Bangla ⭐ recommended" in t and "b) English" in t and "ekadhik" in t and "`ok`" in t


# ================================================================ asking
LLMN = []


def _llm(raw=QJSON):
    LLMN.clear()

    def f(ws, system, user, task="research", **k):
        LLMN.append((system, user, task))
        return raw
    return f


def test_ask_puts_questions_and_adds_the_answers_to_the_brief():
    from app import askfirst
    c = Ctx(answer=json.dumps({"a": [{"pick": ["Dui bhashay"]}, {"pick": ["bKash payment"]}, {"pick": ["Colorful"]}]}))
    out = askfirst.ask(c, "build: kapor-er dokan", _llm(), explicit=True)
    assert len(c.questions) == 3 and "1) Website ta kon bhashay hobe?" in c.text and len(LLMN) == 1
    assert "→ Dui bhashay" in out and "→ bKash payment" in out and "→ Colorful" in out and out.startswith("build: kapor-er dokan")
    assert "DATA" in LLMN[0][0] and "kapor-er dokan" in LLMN[0][1]
    assert any("3 ta prosno" in l for l in c.logs) and any("Choice peyechi" in l for l in c.logs)


def test_ask_does_nothing_when_the_brief_is_clear_or_ai_fails():
    from app import askfirst
    c = Ctx()
    assert askfirst.ask(c, "build: x" * 5, _llm('{"questions":[]}'), explicit=True) == "build: x" * 5 and c.questions is None and any("sposhto" in l for l in c.logs)
    assert askfirst.ask(Ctx(), "build: abcdef", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()), explicit=True) == "build: abcdef"
    boom = Ctx()
    boom.ask_choices = lambda *a: (_ for _ in ()).throw(RuntimeError("ui gone"))
    assert askfirst.ask(boom, "build: abcdef", _llm(), explicit=True) == "build: abcdef" and any("sorasori" in l for l in boom.logs)


def test_ask_never_calls_the_ai_when_it_must_not_ask():
    from app import askfirst
    t = "build: kapor-er dokan"
    assert askfirst.ask(Ctx(unattended=True), t, _llm(), True) == t and not LLMN                     # scheduled run: nobody to ask
    assert askfirst.ask(Ctx(can_ask=False), t, _llm(), True) == t and not LLMN                       # chat cannot ask
    db.set_setting("ask_first", "0")
    assert askfirst.ask(Ctx(), t, _llm(), True) == t and not LLMN                                    # switched off
    db.set_setting("ask_first", "")
    assert askfirst.ask(Ctx(), t + ", prosno korba na", _llm(), True).endswith("korba na") and not LLMN
    assert askfirst.ask(Ctx(), "amar site fix koro", _llm()) == "amar site fix koro" and not LLMN    # not a build
    assert askfirst.ask(Ctx(), t, None, True) == t


# ================================================================ a real run pauses, shows options, continues
def test_a_real_run_pauses_for_the_options_and_continues_with_the_answer():
    from app import agent, askfirst
    run = agent.Run(991, "build: kapor-er dokan", False, "Noman")
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("task", askfirst.ask(run, "build: kapor-er dokan", _llm(), True)), daemon=True)
    th.start()
    for _ in range(100):
        if run.status == "needs_input":
            break
        time.sleep(0.05)
    assert run.status == "needs_input"
    pub = json.loads(json.dumps(run.public()))                                                         # what the browser gets
    pi = pub["pending_input"]
    assert len(pi["choices"]) == 3 and pi["choices"][0]["options"][0]["label"] == "Bangla" and "1) " in pi["q"] and pi["title"]
    assert run.give_answer(json.dumps({"a": [{"pick": ["English"]}]}))
    th.join(5)
    assert "→ English" in out["task"] and run.status == "running" and run.pending_input is None
    # a scheduled / unattended run never waits
    un = agent.Run(991, "build: x", True, "Noman")
    assert askfirst.ask(un, "build: kapor-er dokan", _llm(), True) == "build: kapor-er dokan"


def test_build_uses_the_answers_in_the_brief_it_builds(tmp_path, monkeypatch):
    from app import projects, sitebuilder
    got = []
    monkeypatch.setattr(projects, "_pick_root", lambda ctx, ws: tmp_path)
    monkeypatch.setattr(sitebuilder, "build_website", lambda ctx, target, brief, llm, ws: got.append(brief) or "kit built")
    c = Ctx(answer=json.dumps({"a": [{"pick": ["English"]}]}))
    out = projects.build(c, "kapor-er dokaner website, 5 page", _llm())
    assert got and "→ English" in got[0] and got[0].startswith("kapor-er dokaner website")
    brief_md = next(tmp_path.rglob("brief.md")).read_text(encoding="utf-8")
    assert "→ English" in brief_md and "recommended dhora holo" in brief_md                              # answers are kept with the project
    assert "kit built" in out
    # asked questions BEFORE any folder or file work
    assert c.questions and len(LLMN) == 1


def test_agent_build_jobs_ask_but_fixes_and_questions_do_not(monkeypatch):
    from app import agent, agentcore
    seen = []
    monkeypatch.setattr(agentcore, "run", lambda run, goal, folder, mode="general": seen.append((goal, mode)) or "done")
    monkeypatch.setattr(agent, "llm", lambda *a, **k: QJSON)
    c = Ctx(answer="ok")
    c.id = "t"
    agent.run_agent(c, "ekta school management system banao") if False else None
    # run_agent needs the real Run (pcopen/followup use it); use one
    run = agent.Run(991, "x", False, "Noman")
    run.ask_choices = lambda qs, text: "ok"
    agent.run_agent(run, "ekta school-er website banao")
    assert seen[-1][0].count("Noman-er dewa choice") == 1
    agent.run_agent(run, "amar website er speed fix koro")
    assert "Noman-er dewa choice" not in seen[-1][0]


# ================================================================ the browser card
def _ui_server():
    import os, socket, subprocess, sys, tempfile
    import httpx
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {**os.environ, "DREAMOS_DATA": tempfile.mkdtemp(prefix="dreamos_ui94_"), "DREAMOS_SUPERVISE": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                            cwd=str(Path(__file__).parent.parent), env=env)
    for _ in range(60):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    return proc, f"http://127.0.0.1:{port}"


def test_ui_option_card_pick_other_submit_and_auto():
    pw = pytest.importorskip("playwright.sync_api")
    proc, url = _ui_server()
    errors = []
    try:
        with pw.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1100, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url + "/", wait_until="networkidle")
            page.wait_for_timeout(500)
            page.evaluate("""window.__api=[];api=async(u,b)=>{window.__api.push([u,b]);return {ok:true}};
              const h=document.createElement('div');h.id='tHost';h.style.cssText='position:fixed;top:10px;left:300px;width:700px;max-height:850px;overflow:auto;z-index:99999;background:#111';document.body.appendChild(h);
              h.innerHTML=qCard({title:'T',choices:%s},'RUN1');0""" % json.dumps(json.loads(QJSON)["questions"]))
            assert page.locator("#tHost .qq").count() == 3 and page.locator("#tHost .qopt").count() == 8
            assert page.locator("#tHost .qq >> nth=0").inner_text().count("⭐") == 1                       # the recommended (first) option is starred
            assert "BD customer-er jonno" in page.inner_text("#tHost")                                    # notes shown
            # single choice: picking another option replaces the first one; multi: toggles
            page.click("#tHost .qq >> nth=0 >> .qopt >> nth=0")
            page.click("#tHost .qq >> nth=0 >> .qopt >> nth=1")
            assert page.locator("#tHost .qq >> nth=0 >> .qopt.on").count() == 1
            page.click("#tHost .qq >> nth=1 >> .qopt >> nth=0")
            page.click("#tHost .qq >> nth=1 >> .qopt >> nth=2")
            assert page.locator("#tHost .qq >> nth=1 >> .qopt.on").count() == 2
            page.fill("#tHost .qq >> nth=2 >> .qother", "Dark theme")
            page.fill("#qextra", "logo sobuj")
            page.click("text=Submit")
            call = page.evaluate("window.__api")[0]
            assert call[0] == "/api/run/RUN1/answer"
            body = json.loads(call[1]["text"])
            assert body["a"][0] == {"pick": ["English"], "other": ""}
            assert body["a"][1]["pick"] == ["WhatsApp order button", "Blog"] and body["a"][2] == {"pick": [], "other": "Dark theme"} and body["extra"] == "logo sobuj"
            assert page.locator("#tHost .qc").count() == 0                                                # card closes after submit
            # the same JSON is understood by the backend
            from app import askfirst
            pairs, extra, _ = askfirst.resolve(askfirst.clean(json.loads(QJSON)), call[1]["text"])
            assert pairs[0][1] == "English" and pairs[2][1] == "Dark theme" and extra == "logo sobuj"
            # "Tumi-i thik koro"
            page.evaluate("document.getElementById('tHost').innerHTML=qCard({title:'T',choices:%s},'RUN2');0" % json.dumps(json.loads(QJSON)["questions"]))
            page.click("text=Tumi-i thik koro")
            assert json.loads(page.evaluate("window.__api")[1][1]["text"]) == {"auto": True}
            # option text is escaped (no HTML injection from the AI's words)
            evil = json.dumps({"title": "<img src=x onerror=window.__x=1>", "choices": [{"q": "<b>q</b>?????", "multi": False, "options": [{"label": "<i>a</i>", "note": "<u>n</u>"}, {"label": "b", "note": ""}]}]})
            page.evaluate("document.getElementById('tHost').innerHTML=qCard(%s,'R3');0" % evil)
            assert page.locator("#tHost img, #tHost i, #tHost u, #tHost b >> text=q").count() == 0 and page.evaluate("window.__x") is None
            b.close()
        assert not errors, errors
    finally:
        proc.terminate()


# ================================================================ help + version
def test_help_and_version_cover_ask_first():
    root = Path(__file__).parent.parent
    t = (root / "app" / "data" / "help.md").read_text(encoding="utf-8")
    for k in ("ask first", "prosno korba na", "option"):
        assert k in t, k
    a, b = (root / "app" / "VERSION").read_text().strip(), (root / "packaging" / "VERSION").read_text().strip()
    assert a == b and tuple(int(x) for x in a.split(".")) >= (1, 0, 94)


def test_ui_live_run_shows_the_card_and_the_answer_reaches_the_build():
    """Same process: a real server thread + a real Run that is waiting for the options; the browser shows the card, click, the run continues."""
    pw = pytest.importorskip("playwright.sync_api")
    import socket
    import uvicorn
    from app import agent, askfirst
    from app.main import app
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    import httpx
    for _ in range(80):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    run = agent.Run(991, "build: kapor-er dokan", False, "Noman")
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("task", askfirst.ask(run, "build: kapor-er dokan", _llm(), True)), daemon=True)
    th.start()
    for _ in range(100):
        if run.status == "needs_input":
            break
        time.sleep(0.05)
    errors = []
    try:
        with pw.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1280, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.wait_for_timeout(500)
            page.evaluate(f"trackRun('{run.id}',false,'build: kapor-er dokan');0")
            page.wait_for_selector("#runAct .qc .qopt", timeout=8000)
            assert page.locator("#runAct .qq").count() == 3
            page.click("#runAct .qq >> nth=0 >> .qopt >> nth=1")            # English
            page.click("#runAct .qq >> nth=2 >> .qopt >> nth=1")            # Colorful
            page.click("#runAct >> text=Submit")
            th.join(8)
            assert not th.is_alive() and "→ English" in out["task"] and "→ Colorful" in out["task"] and "→ Simple" not in out["task"]
            assert "recommended dhora holo" in out["task"]                  # the middle (multi) question was left -> recommended
            b.close()
        assert not errors, errors
    finally:
        srv.should_exit = True
        run.give_answer("ok")
