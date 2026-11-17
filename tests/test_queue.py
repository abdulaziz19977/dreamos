"""Autonomous task queue: add/list/run/clear, status tracking, and permission-held steps reported (not done silently)."""
import pytest
from app import queue_work as Q, agent, db


@pytest.fixture(autouse=True)
def clean():
    Q.ensure()
    db.x("DELETE FROM agent_queue WHERE ws_id=777")
    yield
    db.x("DELETE FROM agent_queue WHERE ws_id=777")


class Run:
    ws_id = 777
    unattended = False
    def log(self, *a, **k): pass


def test_add_list_remove():
    assert "khali" in Q.listing(777)
    a = Q.add(777, "do thing one")
    Q.add(777, "do thing two")
    assert len(Q.pending(777)) == 2
    lst = Q.listing(777)
    assert "do thing one" in lst and "do thing two" in lst
    Q.remove(777, a)
    assert len(Q.pending(777)) == 1


def test_run_all_marks_done_and_held(monkeypatch):
    Q.add(777, "task one")
    Q.add(777, "task two")
    def fake_dispatch(run, intent):
        return "✅ did it\n[[details]]\nx" if "one" in intent[1] else "⛔ permission nai (scheduled run e ask kora jay na)"
    monkeypatch.setattr(agent, "dispatch", fake_dispatch)
    out = Q.run_all(Run())
    assert "1 kaj hoyeche" in out and "approval" in out
    rows = {r["task"]: r["status"] for r in db.q("SELECT task,status FROM agent_queue WHERE ws_id=777")}
    assert rows["task one"] == "done" and rows["task two"] == "held"


def test_run_all_empty():
    assert "pending kaj nei" in Q.run_all(Run())


def test_clear():
    Q.add(777, "a")
    db.x("UPDATE agent_queue SET status='done' WHERE ws_id=777")
    Q.add(777, "b")
    Q.clear(777, "done")
    left = [r["task"] for r in db.q("SELECT task FROM agent_queue WHERE ws_id=777")]
    assert left == ["b"]                      # done cleared, pending kept


def test_scheduled_notifies(monkeypatch):
    Q.add(777, "x")
    monkeypatch.setattr(Q, "run_all", lambda run, llm=None: "📋 Queue sesh: 1 kaj hoyeche.")
    sent = []
    import app.agent as A
    monkeypatch.setattr(A, "notify", lambda t, b: sent.append((t, b)))
    r = Run(); r.unattended = True
    Q.scheduled(r)
    assert sent and "raat" in sent[0][0].lower()


@pytest.mark.parametrize("text,want", [
    ("q add: seo koro", ("q_add", "seo koro")),
    ("queue", ("q_list",)),
    ("q run", ("q_run",)),
    ("kaj gula koro", ("q_run",)),
    ("q clear", ("q_clear", "done")),
    ("q del 5", ("q_del", 5)),
])
def test_routing(text, want):
    assert agent.detect(text) == want
