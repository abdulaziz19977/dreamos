"""Perfection loop: the agent reviews its own finished work, fixes real issues, re-reviews, and only finishes when it's clean."""
import pytest
from app import agentcore as AC, db


class Ctx:
    ws_id = 1
    id = "pl1"
    def need(self, *a): return True
    def event(self, *a, **k): pass
    def log(self, *a, **k): pass


def _page(tmp_path):
    (tmp_path / "index.html").write_text("<html><head><title>x</title><meta name=viewport content=x></head><body><h1>Hi</h1></body></html>")
    return tmp_path


def test_loop_fixes_until_clean(tmp_path, monkeypatch):
    db.set_setting("perfect_mode", "on")
    _page(tmp_path)
    seq = iter([("draft 1", [], 1, 1, None, "m"), ("draft 2", [], 1, 1, None, "m"), ("final", [], 1, 1, None, "m")])
    monkeypatch.setattr(AC, "quality_review", lambda job, final: ["issue A"] if "draft" in final else [])
    out = AC.run(Ctx(), "build the thing", str(tmp_path), mode="fix", stepper=lambda s, m, t: next(seq))
    assert "final" in out            # kept going past the two drafts until review was clean


def test_loop_respects_round_cap(tmp_path, monkeypatch):
    db.set_setting("perfect_mode", "on")
    db.set_setting("perfect_rounds", "2")
    _page(tmp_path)
    gen = (f"draft {i}" for i in range(20))
    monkeypatch.setattr(AC, "quality_review", lambda job, final: ["never happy"])   # always finds issues
    out = AC.run(Ctx(), "x", str(tmp_path), mode="fix", stepper=lambda s, m, t: (next(gen), [], 1, 1, None, "m"))
    assert out                        # terminates (does not loop forever) despite endless issues
    db.set_setting("perfect_rounds", "3")


def test_loop_off_by_setting(tmp_path, monkeypatch):
    db.set_setting("perfect_mode", "off")
    _page(tmp_path)
    called = {"n": 0}
    def rev(job, final):
        called["n"] += 1
        return ["x"]
    monkeypatch.setattr(AC, "quality_review", rev)
    AC.run(Ctx(), "x", str(tmp_path), mode="fix", stepper=lambda s, m, t: ("done", [], 1, 1, None, "m"))
    assert called["n"] == 0            # review never runs when perfect_mode is off
    db.set_setting("perfect_mode", "on")


def test_worth_reviewing_skips_trivial(tmp_path):
    j = AC.Job(Ctx(), "what is 2+2", None)
    assert not AC._worth_reviewing(j)          # a plain answer, nothing built → no deep review
    j2 = AC.Job(Ctx(), "build x", str(tmp_path))
    assert AC._worth_reviewing(j2)             # has a project → reviewed


def test_quality_review_parses_model(tmp_path, monkeypatch):
    from app import quality
    monkeypatch.setattr(quality, "ask_strong", lambda ws, s, u, task="strategy": '{"ok": false, "issues": ["missing tests", "typo in title"]}')
    j = AC.Job(Ctx(), "build x", str(tmp_path))
    assert AC.quality_review(j, "done") == ["missing tests", "typo in title"]
    monkeypatch.setattr(quality, "ask_strong", lambda *a, **k: '{"ok": true, "issues": []}')
    assert AC.quality_review(j, "done") == []
