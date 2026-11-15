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
    assert set(S.AGENTS) == set(S.ORDER) == {"seo", "marketing", "social", "code", "bugfix", "security", "uiux"}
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
    assert seen["persona"] == S.AGENTS["code"]["prompt"] and seen["mode"] == "code" and seen["folder"] == str(tmp_path)
    assert seen["goal"].startswith("[Coding Agent]")


def test_run_needs_ai(monkeypatch):
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: False)
    assert "AI" in S.run(Ctx(), "seo", "shopnowbd.net", "")


def test_bugfix_needs_a_folder(monkeypatch):
    monkeypatch.setattr(agentcore, "native_ready", lambda *a: True)
    monkeypatch.setattr(S, "_find_folder", lambda *a: None)
    out = S.run(Ctx(), "bugfix", "login broken", "")
    assert "folder" in out.lower()
