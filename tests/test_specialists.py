"""Specialist agents: each is a persona on agentcore; the security agent only ever touches Noman's OWN systems; everything is
draft-only; routing recognises the names; the catalog covers all seven."""
import pytest
from app import specialists as S, agent, agentcore


class Ctx:
    ws_id = 1

    def need(self, *a):
        return True


@pytest.mark.parametrize("text,key,target", [
    ("seo: shopnowbd.net", "seo", ""),
    ("marketing: notun course", "marketing", ""),
    ("social ad: DreamOS app", "social", ""),
    ("social media ad: x", "social", ""),
    ("code: react todo app", "code", ""),
    ("coding: api", "code", ""),
    ("bugfix ~/myapp: login broken", "bugfix", "~/myapp"),
    ("debug ~/app: crash", "bugfix", "~/app"),
    ("security shopnowbd.net: full check", "security", "shopnowbd.net"),
    ("ui/ux: dashboard", "uiux", ""),
    ("uiux: landing page", "uiux", ""),
    ("design: pricing page", "uiux", ""),
])
def test_detect_names(text, key, target):
    k = S.detect(text)
    assert k[0] == "spec" and k[1] == key and k[3] == target


def test_detect_ignores_non_specialist():
    assert S.detect("seo audit kore dao") is None       # no "name:" shape
    assert S.detect("ami kemon achi") is None
    assert agent.detect("specialist") == ("spec_list",)
    assert agent.detect("agents") == ("spec_list",)


def test_all_seven_present_and_ordered():
    assert set(S.AGENTS) == set(S.ORDER) == {"seo", "marketing", "social", "code", "bugfix", "security", "uiux", "wordpress"}
    for k, a in S.AGENTS.items():
        assert a["title"] and a["desc"] and len(a["prompt"]) > 200 and a["mode"] in ("general", "code", "fix")
    lst = S.listing()
    for k in S.ORDER:
        assert f"`{k}:" in lst


def test_prompts_keep_the_rails():
    for k, a in S.AGENTS.items():
        p = a["prompt"].lower()
        assert "publish" in p or "deploy" in p or "draft" in p          # draft-only is stated everywhere
    seo = S.AGENTS["seo"]["prompt"].lower()
    assert "white-hat" in seo and ("pbn" in seo or "black-hat" in seo)  # white-hat only, names what to avoid
    sec = S.AGENTS["security"]["prompt"].lower()
    for must in ("owner's own", "never attack", "never produce", "defensive"):
        assert must in sec, must


def test_security_only_on_owned_systems(monkeypatch):
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)

    from app import siteguard
    monkeypatch.setattr(siteguard, "sites", lambda: [{"name": "shopnow", "host": "shopnowbd.net", "urls": ["https://shopnowbd.net"]}])
    # a stranger's site is refused
    f, site, refuse = S._owned_target("break in", "google.com", 1)
    assert refuse and "nijer site" in refuse and not f and not site
    # no target named is refused (never guesses)
    assert S._owned_target("full check", "", 1)[2]
    # the owner's own registered site is allowed
    f, site, refuse = S._owned_target("full check", "shopnowbd.net", 1)
    assert site and not refuse


def test_security_run_refuses_unowned_without_calling_ai(monkeypatch):
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(agentcore, "run", lambda *a, **k: pytest.fail("AI must not run for an unowned target"))
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)

    from app import siteguard
    monkeypatch.setattr(siteguard, "sites", lambda: [])
    out = S.run(Ctx(), "security", "break into it", "example.com")
    assert "nijer" in out.lower()


def test_run_passes_persona_and_folder(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)

    def fake_run(ctx, goal, folder=None, mode="general", persona=None, **k):
        seen.update(goal=goal, folder=folder, mode=mode, persona=persona)
        return "✅ done"
    monkeypatch.setattr(agentcore, "run", fake_run)
    monkeypatch.setattr(S, "_find_folder", lambda *a: str(tmp_path))
    S.run(Ctx(), "code", "build a thing", "")
    assert seen["persona"].startswith(S.AGENTS["code"]["prompt"]) and seen["mode"] == "code" and seen["folder"] == str(tmp_path)
    assert seen["goal"].startswith("[Coding Agent]")


def test_run_needs_ai(monkeypatch):
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: False)
    assert "AI" in S.run(Ctx(), "seo", "shopnowbd.net", "")


def test_bugfix_needs_a_folder(monkeypatch):
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)
    out = S.run(Ctx(), "bugfix", "login broken", "")
    assert "folder" in out.lower()


def test_ui_templates_tool_reads_library(tmp_path):
    from app import agentcore, agenttools

    class C:
        ws_id = 1
        def need(self, *a): return True
    T = agenttools.registry(agentcore.Job(C(), "x", str(tmp_path)))
    assert "ui_templates" in T
    allt = T["ui_templates"]["fn"]({})
    assert "Tabler" in allt and "Lucide" in allt
    dash = T["ui_templates"]["fn"]({"category": "email"})
    assert "Cerberus" in dash or "MJML" in dash


def test_uiux_prompt_mentions_template_tool():
    assert "ui_templates" in S.AGENTS["uiux"]["prompt"]


@pytest.mark.parametrize("text,stages,target", [
    ("build team: clothing shop site", [], ""),
    ("pipeline ~/app: review it", [], "~/app"),
    ("pipeline(code,security): todo app", ["code", "security"], ""),
    ("super build: dashboard", [], ""),
    ("agent team: landing", [], ""),
])
def test_pipeline_routing(text, stages, target):
    d = S.detect(text)
    assert d[0] == "spec_pipe" and d[1] == stages and d[3] == target


def test_pipeline_default_chains(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(S, "run", lambda ctx, key, goal, tgt, llm=None: calls.append(key) or f"✅ {key} done")
    # fresh build (no folder) → code → uiux → security
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)
    out = S.pipeline(Ctx(), [], "build a shop site", "")
    assert calls == ["code", "uiux", "security"] and "Team pipeline shesh" in out
    # existing folder → security → bugfix
    calls.clear()
    monkeypatch.setattr(S, "_find_folder", lambda *a: str(tmp_path))
    S.pipeline(Ctx(), [], "review", str(tmp_path))
    assert calls == ["security", "bugfix"]
    # explicit stages honoured
    calls.clear()
    S.pipeline(Ctx(), ["code", "security"], "x", "")
    assert calls == ["code", "security"]


def test_pipeline_stops_on_denied(monkeypatch):
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)
    seq = iter(["✅ code done", "DENIED"])
    monkeypatch.setattr(S, "run", lambda *a, **k: next(seq))
    out = S.pipeline(Ctx(), ["code", "uiux", "security"], "x", "")
    assert "thheme gelo" in out                                 # stopped at the denied stage, did not run security


def test_pipeline_needs_ai(monkeypatch):
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: False)
    assert "AI model" in S.pipeline(Ctx(), [], "x", "")


def test_every_agent_has_a_knowledge_pack():
    for k in S.ORDER:
        pack = S.knowledge(k)
        assert len(pack) > 500, k                       # a real pack, not a stub
        assert "checklist" in pack.lower() or "playbook" in pack.lower()
    assert S.knowledge("nope") == "" and S.knowledge("../etc/passwd") == ""   # slug is sanitized


def test_knowledge_packs_keep_the_rails():
    assert "WHITE-HAT" in S.knowledge("seo") and "PBN" in S.knowledge("seo")
    assert "DRAFT ONLY" in S.knowledge("social")
    sec = S.knowledge("security")
    assert "own systems only" in sec.lower() and "never produce working exploits" in sec.lower()
    assert "AA" in S.knowledge("uiux")


def test_run_injects_the_checklist(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(agentcore, "run", lambda ctx, goal, folder=None, mode="general", persona=None, **k: seen.update(persona=persona) or "ok")
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)
    S.run(Ctx(), "seo", "shopnowbd.net", "")
    assert "EXPERT CHECKLIST" in seen["persona"] and "WHITE-HAT" in seen["persona"]


def test_knowledge_tool_available_to_agents(tmp_path):
    from app import agenttools

    class C:
        ws_id = 1
        def need(self, *a): return True
    T = agenttools.registry(agentcore.Job(C(), "x", str(tmp_path)))
    assert "knowledge" in T
    assert "OWASP" in T["knowledge"]["fn"]({"topic": "security"})
    assert "pack nai" in T["knowledge"]["fn"]({"topic": "zzz"})


@pytest.fixture
def mem_db(monkeypatch):
    from app import db
    store = {}
    monkeypatch.setattr(db, "get_setting", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(db, "set_setting", lambda k, v: store.__setitem__(k, v))
    return store


def test_agent_rules_add_list_forget(mem_db):
    assert S.rules(1, "seo") == []
    S.add_rule(1, "seo", "meta te Bangla rakho")
    S.add_rule(1, "seo", "internal link beshi dao")
    S.add_rule(1, "seo", "meta te Bangla rakho")           # dedup
    assert S.rules(1, "seo") == ["internal link beshi dao", "meta te Bangla rakho"] or set(S.rules(1, "seo")) == {"meta te Bangla rakho", "internal link beshi dao"}
    assert len(S.rules(1, "seo")) == 2
    S.forget_rule(1, "seo", 1)
    assert len(S.rules(1, "seo")) == 1
    assert S.rules(1, "marketing") == []                   # per-agent, not shared


def test_rules_and_recall_injected_into_persona(mem_db, monkeypatch):
    seen = {}
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(agentcore, "run", lambda ctx, goal, folder=None, mode="general", persona=None, **k: seen.update(persona=persona) or "✅ did the seo audit")
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)
    S.add_rule(1, "seo", "always include a Bangla meta description")
    S.run(Ctx(), "seo", "shopnowbd.net", "")
    assert "NOMAN'S RULES FOR YOU" in seen["persona"] and "Bangla meta" in seen["persona"]
    # the run was remembered; a second run recalls it
    S.run(Ctx(), "seo", "shopnowbd.net", "")
    assert "WHAT YOU DID BEFORE" in seen["persona"] and "seo audit" in seen["persona"]


def test_rules_cmd(mem_db):
    assert "shekhao ni" in S.rules_cmd(Ctx(), "seo", "list", "")
    assert S.rules_cmd(Ctx(), "seo", "add", "keep titles under 60 chars").startswith("✅")
    assert "keep titles" in S.rules_cmd(Ctx(), "seo", "list", "")
    assert S.rules_cmd(Ctx(), "seo", "forget", "1").startswith("✅")


@pytest.mark.parametrize("text,want", [
    ("seo rules", ("spec_rules", "seo", "list", "")),
    ("seo rule: meta te bangla", ("spec_rules", "seo", "add", "meta te bangla")),
    ("security rule: check CVE always", ("spec_rules", "security", "add", "check CVE always")),
    ("marketing forget rule 3", ("spec_rules", "marketing", "forget", "3")),
])
def test_rule_routing(text, want):
    assert S.detect(text) == want


def test_rule_rx_does_not_eat_normal_commands():
    assert S.detect("security rules are important for us") is None
    assert S.detect("seo: audit my rules page")[0] == "spec"


def test_review_grades_against_checklist(mem_db):
    calls = {}
    def fake_llm(ws, sys_, usr, task="strategy"):
        calls["sys"], calls["usr"] = sys_, usr
        return '{"score": 6, "gaps": ["no internal links", "title too long"]}'
    out = S.review(1, "seo", "optimize shopnowbd.net", "I changed the title.", fake_llm)
    assert "6/10" in out and "internal links" in out and "CHECKLIST" in calls["usr"]
    # solid work → short pass line, no gaps
    assert "thik ache" in S.review(1, "seo", "x", "y", lambda *a, **k: '{"score": 9, "gaps": []}')
    # llm junk → no crash, empty
    assert S.review(1, "seo", "x", "y", lambda *a, **k: "not json") == ""
    assert S.review(1, "seo", "x", "y", None) == ""


def test_selfcheck_appended_to_run(mem_db, monkeypatch):
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(agentcore, "run", lambda *a, **k: "Did the audit.\n[[details]]\nstuff")
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)
    monkeypatch.setattr(S, "review", lambda ws, key, goal, res, llm: "🔎 Self-check: 7/10")
    out = S.run(Ctx(), "seo", "shopnowbd.net", "", llm=lambda *a, **k: "")
    assert "🔎 Self-check: 7/10" in out and out.index("Self-check") < out.index("[[details]]")
    # toggle off → no self-check
    mem_db["agent_selfcheck"] = "off"
    out2 = S.run(Ctx(), "seo", "x", "", llm=lambda *a, **k: "")
    assert "Self-check" not in out2


def test_plan_stages(mem_db):
    out = S.plan_stages("build a saas dashboard and make it secure", lambda *a, **k: 'Sure: ["code", "uiux", "security"]')
    assert out == ["code", "uiux", "security"]
    assert S.plan_stages("x", lambda *a, **k: "no array here") == []     # junk → empty → caller falls back
    assert S.plan_stages("x", None) == []


def test_lead_pipeline_uses_planner(mem_db, monkeypatch):
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)
    ran = []
    monkeypatch.setattr(S, "run", lambda ctx, key, goal, tgt, llm=None: ran.append(key) or f"✅ {key}")
    monkeypatch.setattr(S, "plan_stages", lambda goal, llm, ws_id=0: ["marketing", "uiux"])
    S.pipeline(Ctx(), [], "launch my course", "", llm=lambda *a, **k: "", lead=True)
    assert ran == ["marketing", "uiux"]                         # used the lead's plan, not the default build chain


def test_lead_routing():
    assert S.detect("lead: build and secure a saas")[:2] == ("spec_pipe", [])
    assert S.detect("lead: build and secure a saas")[4] is True
    assert S.detect("build team: x")[4] is False


def test_blueprint_uses_strong_model_when_ready(mem_db, monkeypatch):
    from app import quality
    monkeypatch.setattr(quality, "strong_ready", lambda ws=0: ("claude", "claude-opus-5-5"))
    seen = {}
    monkeypatch.setattr(quality, "ask_strong", lambda ws, sysp, usr, task="strategy": seen.update(usr=usr) or "- step 1\n- step 2")
    bp = S._blueprint(1, "seo", "optimize shopnowbd.net")
    assert "step 1" in bp and "CHECKLIST" in seen["usr"]
    # no strong model → no blueprint, no error
    monkeypatch.setattr(quality, "strong_ready", lambda ws=0: None)
    assert S._blueprint(1, "seo", "x") == ""


def test_blueprint_injected_into_run(mem_db, monkeypatch):
    seen = {}
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(agentcore, "run", lambda ctx, goal, folder=None, mode="general", persona=None, **k: seen.update(persona=persona) or "ok")
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)
    monkeypatch.setattr(S, "_blueprint", lambda ws, key, goal: "- do X first")
    monkeypatch.setattr(S, "review", lambda *a, **k: "")
    S.run(Ctx(), "marketing", "launch course", "", llm=lambda *a, **k: "")
    assert "SENIOR EXPERT'S PLAN" in seen["persona"] and "do X first" in seen["persona"]


def test_review_prefers_strong_model(mem_db, monkeypatch):
    from app import quality
    monkeypatch.setattr(quality, "ask_strong", lambda ws, sysp, usr, task="strategy": '{"score": 9, "gaps": []}')
    # even if the cheap llm would error, the strong grade is used
    out = S.review(1, "seo", "x", "some result", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("cheap down")))
    assert "9/10" in out
