"""Parallel subagents (pmap), parallel queue run, and the monitor's app-error detection."""
import time
import pytest
from app import parallel, monitor, queue_work as Q, agent, db


def test_pmap_runs_in_parallel_and_captures_errors():
    def slow(x):
        time.sleep(0.15); return x * 10
    t = time.time()
    out = parallel.pmap(slow, [1, 2, 3, 4], workers=4)
    assert time.time() - t < 0.4                          # parallel, not 0.6s sequential
    assert [v for _, v in out] == [10, 20, 30, 40]        # input order preserved
    err = parallel.pmap(lambda x: 1 / x, [2, 0])
    assert err[0][1] == 0.5 and isinstance(err[1][1], ZeroDivisionError)
    assert parallel.pmap(slow, []) == []


def test_monitor_flags_app_error(monkeypatch):
    import httpx
    class R:
        status_code = 200
        text = "<html>Fatal error: Uncaught Error: Call to a member function on null</html>"
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R())
    monkeypatch.setattr(monitor, "ssl_days", lambda h: 90)
    ok, st, ms, sd = monitor.check({"url": "https://x.com", "keyword": ""})
    assert not ok and "ERROR" in st                       # 200 but page shows a PHP fatal error → not ok

    class R5(R):
        status_code = 500; text = "oops"
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R5())
    ok, st, ms, sd = monitor.check({"url": "https://x.com", "keyword": ""})
    assert not ok and "server error" in st


def test_queue_parallel_run(monkeypatch):
    Q.ensure()
    db.x("DELETE FROM agent_queue WHERE ws_id=555")
    Q.add(555, "task a")
    Q.add(555, "task b")
    Q.add(555, "task c")
    monkeypatch.setattr(agent, "dispatch", lambda run, intent: f"✅ done {intent[1]}")

    class Run:
        ws_id = 555
        unattended = False
        def log(self, *a, **k): pass
    out = Q.run_all(Run(), parallel=True)
    assert "3 kaj hoyeche" in out
    assert all(r["status"] == "done" for r in db.q("SELECT status FROM agent_queue WHERE ws_id=555"))
    db.x("DELETE FROM agent_queue WHERE ws_id=555")


def test_routing():
    assert agent.detect("q run parallel") == ("q_run_par",)
