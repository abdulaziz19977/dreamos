import json
import time

import pytest

from app import db

WS = 1021


@pytest.fixture(autouse=True)
def _reset():
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (WS, "t102", time.time()))
    db.x("DELETE FROM messages WHERE ws_id=?", (WS,))
    for k in ("auto_think", "calc_check"):
        db.x("DELETE FROM settings WHERE key=?", (k,))
    yield
    db.x("DELETE FROM settings WHERE key='auto_think'")


class Ctx:
    ws_id, unattended, user = WS, False, "Noman"

    def need(self, *a):
        return True

    def log(self, m):
        pass


# ------------------------------------------------------------------ exact maths
def test_calc_evaluates_human_sums_exactly():
    from app import calc as c
    cases = {"1250 * 1.15": 1437.5, "3 lakh er 12%": 36000, "15% of 1250": 187.5, "(4500 - 800) / 12": 308.3333333, "১২৫০ × ২": 2500, "1,25,000 + 50 hajar": 175000,
             "2^10": 1024, "sqrt(144)": 12, "50k x 12": 600000, "1250 er 15% + 100": 287.5, "৳ 4500 - 800 taka": 3700, "2 crore / 4": 5000000}
    for expr, want in cases.items():
        assert abs(c.evaluate(expr) - want) < 1e-4, expr
    assert c.fmt(1437.5) == "1,437.5" and c.fmt(36000.0) == "36,000"
    assert "1,437.5" in c.run("1250 * 1.15") and "Example" in c.run("kemon acho")


def test_calc_never_executes_code():
    from app import calc as c
    for evil in ["__import__('os').system('id')", "open('/etc/passwd').read()", "().__class__", "9**9**9", "1/0", "a+b", "exec('1')", "[1,2]*99999999", "lambda: 1", "1 if 1 else 2", "'a'*5"]:
        with pytest.raises(ValueError):
            c.evaluate(evil)


def test_calc_finds_sums_but_not_dates_phones_versions_ranges():
    from app import calc as c
    f = dict(c.find("amar product 1250 er 15% discount dile koto, ar 45000/12 koto? date 2026-11-20, phone 01712-345678, version 1.0.99, 10-12 din lagbe, 3 lakh + 50 hajar"))
    assert f == {"1250 er 15%": 187.5, "45000/12": 3750.0, "3 lakh + 50 hajar": 350000}
    assert c.find("kal 3 ta meeting ache, 5 jon ashbe") == [] and c.prompt_block("hello") == ""
    b = c.prompt_block("1250 er 15% koto")
    assert "187.5" in b and "do not recompute" in b


def test_answer_arithmetic_is_checked():
    from app import calc as c
    bad = c.check_answer("Mot dam 1250 × 12 = 15,000 taka. Discount 15000 * 0.15 = 2,350. Baki 15000 - 2250 = 12750. ar 3 lakh / 12 = 25,000. 100/3 = 33.33. Version 1.0.99 = stable.")
    assert bad == [("15000 * 0.15", "2,350", "2,250")]                                  # only the wrong one; rounding (33.33) is fine
    note = c.correction_note("Profit 4500 - 800 = 3600 taka")
    assert "3,700" in note and "3,600" in note and "Hishab check" in note
    assert c.correction_note("Profit 4500 - 800 = 3700 taka") == "" and c.correction_note("kono shongkhya nai") == ""
    db.set_setting("calc_check", "0")
    assert c.correction_note("4500 - 800 = 3600") == ""


def test_chat_finish_appends_correction(monkeypatch):
    from app import main, providers
    c = {"why": "x", "provider": "p", "system": "", "msgs": [], "ws_id": WS, "task": "write", "ck": "k", "nocache": True, "text": "q", "imgs": [], "temp": True}
    monkeypatch.setattr(providers, "est_cost", lambda *a: 0)
    out = main._finish(c, "Mot 1200 * 3 = 3500 taka", "p", 10, 10)
    assert "3,600" in out["reply"] and "Hishab check" in out["reply"]


# ------------------------------------------------------------------ auto deep-think
def test_should_think_only_for_hard_and_high_stakes():
    from app import expert as e
    yes = ["EcomSuite-er monthly price koto rakha uchit, ar keno? compare koro competitor-er shathe",
           "production database migrate korar plan dao, risk ki ki, step by step bolo",
           "client-er shathe contract-e ki ki thaka uchit? explain koro keno, ar kon risk gulo ache"]
    no = ["hello", "ajker weather kemon", "price koto?", "abar koro", "ekta joke bolo jeta developer-der niye", "keno akash nil hoy? bujhao bistarito bhabe ektu"]
    for t in yes:
        assert e.should_think(t), t
    for t in no:
        assert not e.should_think(t), t
    db.set_setting("auto_think", "off")
    assert not e.should_think(yes[0])
    db.set_setting("auto_think", "always")
    assert e.should_think(no[-1]) and not e.should_think("hello")
    assert "off" in e.run(Ctx(), "auto", "off") and e.mode() == "off"
    assert "stakes" in e.run(Ctx(), "auto", "on") and e.mode() == "stakes"


def test_think_gets_context_and_calculator_backs_the_reviewer():
    from app import smartchat as s, expert as e
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (WS, "user", "amader hosting cost mashe 4500 taka", time.time()))
    db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (WS, "assistant", "Thik ache, mone rakhlam.", time.time()))
    q = "tahole 12 mash-er budget koto dhorbo, 4500 * 12 hishebe? risk ki, decision ki howa uchit"
    ctx = e.context_for(WS, q)
    assert "hosting cost mashe 4500" in ctx and "54,000" in ctx
    calls = []

    def llm(ws, system, user, kind, fresh=False):
        calls.append((system, user))
        if "strict reviewer" in system:
            return "OK"                                                    # a lazy reviewer that misses the maths
        if "Rewrite the DRAFT" in system:
            return "Budget 4500 * 12 = 54,000 taka dhoro."
        return "Budget 4500 * 12 = 55,000 taka dhoro."
    ans, info = s.think(WS, q, llm, ctx)
    assert "hosting cost mashe 4500" in calls[0][0]                         # the draft pass saw the conversation
    assert "ARITHMETIC ERRORS" in calls[1][1] and "54,000" in calls[1][1]   # the reviewer was handed the calculator's finding
    assert info["passes"] == 3 and "54,000" in ans                          # and the final was rewritten although the reviewer said OK

    class Run(Ctx):
        pass
    out = s.run_think(Run(), q, llm, auto=True)
    assert "auto think off" in out and "Deep mode" in out


def test_auto_think_is_wired_into_chat_and_skips_incognito():
    src = open("app/main.py", encoding="utf-8").read()
    i = src.index("_xp.should_think(text)")
    seg = src[i - 400:i + 200]
    assert "not temp" in seg and '("think", text, "auto")' in seg and "not imgs" in seg
    assert "_calc.prompt_block(text)" in src and "correction_note(reply)" in src


# ------------------------------------------------------------------ expert panel
def test_panel_picks_relevant_experts_runs_them_and_chairs():
    from app import expert as e
    assert e.pick_experts("login page-e sql injection ar password hash security kemon")[0] == "security"
    assert "marketing" in e.pick_experts("meta ads campaign-er audience ar content plan")
    assert len(e.pick_experts("xyz")) == 3
    seen = []

    def llm(system, user):
        seen.append(system)
        if "chair a panel" in system:
            assert user.count("###") >= 2
            return "**Shobai ekmot**: age backup. **Recommendation**: staging-e test koro. Khoroch 1200 * 3 = 3500."
        return "Amar mot: age backup nao. Risk: data loss."
    out = e.panel(WS, "production database migrate korbo, security ar cost niye ki bolo", llm)
    assert "Expert panel" in out and "Recommendation" in out and "Proti expert-er puro uttor" in out
    assert sum("chair a panel" in s for s in seen) == 1 and len(seen) == 4
    assert "3,600" in out                                                   # even the chair's maths is checked
    assert "pai ni" in e.panel(WS, "x" * 20, lambda s, u: "")
    assert e.detect("panel: EcomSuite-er pricing koto rakha uchit")[1] == "panel" and e.detect("panel") is None


# ------------------------------------------------------------------ rule A/B test
def test_improve_test_compares_without_and_with_rule(monkeypatch):
    from app import expert as e, evals, improve
    improve.ensure(); evals.ensure()
    db.x("DELETE FROM evals"); db.x("DELETE FROM improve_props")
    db.x("INSERT INTO evals(kind,prompt,rubric,checks,created) VALUES('mine','Client-ke late delivery message','polite, notun tarikh','{}',?)", (time.time(),))
    pid = db.x("INSERT INTO improve_props(rule,why,evidence,status,ts) VALUES(?,?,?,?,?)", ("Shob shomoy notun tarikh dao", "x", "y", "pending", time.time()))
    monkeypatch.setattr(evals, "_judge_fn", lambda ws, llm: (None, "fake judge"))
    monkeypatch.setattr(evals, "_judge", lambda ws, case, ans, judge: {"score": 9 if "TARIKH" in ans else 5})

    def llm(ws, system, user, kind, fresh=False):
        return "Dukkhito. TARIKH: 25 Nov" if "Working rule you must follow" in system else "Dukkhito."
    out = e.test_rule(Ctx(), pid, llm)
    assert "5.0/10" in out and "9.0/10" in out and f"improve ok {pid}" in out and "Kichu bodlano hoy ni" in out
    assert db.q("SELECT status FROM improve_props WHERE id=?", (pid,), one=True)["status"] == "pending"
    monkeypatch.setattr(evals, "_judge", lambda ws, case, ans, judge: {"score": 3 if "TARIKH" in ans else 8})
    assert f"improve no {pid}" in e.test_rule(Ctx(), pid, llm)
    assert "nai" in e.test_rule(Ctx(), 99999, llm)


def test_brain_status_gives_honest_advice():
    from app import expert as e
    out = e.run(Ctx(), "brain", "")
    assert "buddhi" in out and "Auto deep-think" in out and "hishab" in out and "aro gyani na" in out
    assert e.detect("brain status") == ("expert", "brain", "") and e.detect("improve test 4") == ("expert", "test", "4")


def test_routes():
    from app import agent
    for t, k in [("calc: 2+2", "calc"), ("hishab: 3 lakh er 12%", "calc"), ("panel: amar pricing niye bolo", "expert"), ("auto think off", "expert"), ("brain status", "expert"), ("improve test 2", "expert"), ("think: eta bhabo to", "think")]:
        assert agent.detect(t)[0] == k, t
    assert agent.detect("improve list")[0] != "expert"


def test_every_app_file_compiles_on_python_311():
    """Regression: an f-string with a backslash inside {} slipped in at 1.0.89 and broke DreamOS on Python 3.10/3.11 (the old check did not catch it).
    Real interpreter when it is installed, otherwise a tokenizer check of the same rule."""
    import glob, shutil, subprocess, sys, tokenize, io
    files = sorted(glob.glob("app/*.py") + glob.glob("app/tools/*.py") + ["run.py"])
    py = shutil.which("python3.11") or shutil.which("python3.10")
    if py:
        code = "import sys\nfor f in sys.argv[1:]:\n    compile(open(f, encoding='utf-8').read(), f, 'exec')\n"
        r = subprocess.run([py, "-c", code] + files, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-400:]
    if sys.version_info >= (3, 12):
        for f in files:
            depth = 0
            for t in tokenize.generate_tokens(io.StringIO(open(f, encoding="utf-8").read()).readline):
                if t.type == tokenize.FSTRING_START:
                    depth += 1
                elif t.type == tokenize.FSTRING_END:
                    depth -= 1
                elif depth > 0 and t.type != tokenize.FSTRING_MIDDLE:
                    assert "\\" not in t.string, f"{f}:{t.start[0]} backslash inside an f-string expression"
