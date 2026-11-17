"""Cost dashboard + per-scope approval policy (auto/ask), with irreversible scopes locked to always-ask."""
import time
import pytest
from app import cost, perms, agent, db


def test_cost_summary(monkeypatch):
    now = time.time()
    rows = [{"model": "groq", "in_tok": 1000, "out_tok": 500, "cost": 0.01, "ts": now - 100},
            {"model": "groq", "in_tok": 2000, "out_tok": 1000, "cost": 0.02, "ts": now - 200},
            {"model": "claude", "in_tok": 500, "out_tok": 500, "cost": 0.05, "ts": now - 3 * 86400}]
    real_q = db.q
    monkeypatch.setattr(db, "q", lambda sql, args=(), one=False: rows if "FROM usage" in sql else real_q(sql, args, one))
    d = cost.summary()
    assert d["total"]["calls"] == 3 and abs(d["total"]["cost"] - 0.08) < 1e-6
    assert d["today"]["calls"] == 2                        # the 3-day-old one excluded from 'today'
    assert d["by_model"][0][0] == "claude"                # highest cost first
    assert "Khoroch" in cost.text()


def test_policy_auto_and_ask():
    perms.set_policy("files.write", "ask")
    assert perms.check("files.write", "/x") is None        # ask → not auto-granted
    assert perms.set_policy("files.write", "auto").startswith("✅")
    assert perms.check("files.write", "/x") is not None     # auto → granted
    perms.set_policy("files.write", "ask")
    assert perms.check("files.write", "/x") is None


def test_dangerous_scopes_never_auto():
    for sc in ("deploy.production", "message.send", "wp.publish", "site.clean"):
        out = perms.set_policy(sc, "auto")
        assert "kokhono auto" in out
        assert perms.check(sc, "x") is None                # still asks even if someone tried


def test_policy_list():
    out = perms.policy_list()
    assert "files.write" in out and "always ask" in out


@pytest.mark.parametrize("text,want", [
    ("cost", ("cost",)),
    ("khoroch", ("cost",)),
    ("policy", ("policy_list",)),
    ("policy files.write auto", ("policy_set", "files.write", "auto")),
    ("policy agent.code ask", ("policy_set", "agent.code", "ask")),
])
def test_routing(text, want):
    assert agent.detect(text) == want
