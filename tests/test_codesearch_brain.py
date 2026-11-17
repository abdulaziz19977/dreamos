"""Ask-my-codebase search + project brain (cross-session memory injected into agent runs)."""
import pytest
from app import codesearch as CS, projectbrain as PB, agent, agentcore, db


def test_code_search_ranks_definitions_first(tmp_path):
    (tmp_path / "auth.py").write_text("def login_user(u):\n    return 1\n")
    (tmp_path / "use.py").write_text("x = login_user(y)\n")
    (tmp_path / "node_modules").mkdir(); (tmp_path / "node_modules" / "j.js").write_text("login_user")
    hits, err = CS.search(str(tmp_path), "login_user")
    assert not err and hits
    assert "def login_user" in hits[0][2]                    # definition ranked first
    assert not any("node_modules" in h[0] for h in hits)     # skipped
    assert "2 jaygay" in CS.render(str(tmp_path), "login_user") or "jaygay" in CS.render(str(tmp_path), "login_user")


def test_code_search_variants(tmp_path):
    (tmp_path / "a.ts").write_text("function getUserName() {}\n")
    hits, _ = CS.search(str(tmp_path), "get user name")      # spaced query matches camelCase
    assert any("getUserName" in h[2] for h in hits)


def test_code_search_empty(tmp_path):
    assert "pelam na" in CS.render(str(tmp_path), "nonexistent_xyz")
    assert CS.search(str(tmp_path / "ghost"), "x")[1]


def test_project_brain_accumulates_and_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    f = str(tmp_path / "proj")
    import os; os.makedirs(f)
    PB.add(f, "using Stripe", "note")
    PB.remember_outcome(f, "build checkout", "✅ done the checkout")
    t = PB.text(f)
    assert "using Stripe" in t and "checkout" in t
    blk = PB.block(f)
    assert "PROJECT BRAIN" in blk and "Stripe" in blk
    assert "khali" not in PB.show(f)


def test_project_brain_injected_into_agent_run(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    proj = tmp_path / "p"; proj.mkdir()
    PB.add(str(proj), "IMPORTANT: use pnpm not npm", "note")
    job = agentcore.Job(type("C", (), {"ws_id": 1, "need": lambda *a: True})(), "x", str(proj))
    sp = agentcore.system_prompt(job)
    assert "PROJECT BRAIN" in sp and "pnpm" in sp


@pytest.mark.parametrize("text,want0", [
    ("codebase: where is X", "code_search"),
    ("khoj ~/app: checkout", "code_search"),
    ("brain ~/app", "brain_show"),
    ("brain ~/app: decided Stripe", "brain_add"),
])
def test_routing(text, want0):
    assert agent.detect(text)[0] == want0
