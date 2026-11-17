import random

from app import bandit, bestofn, db, proposal


def _reset():
    bandit.ensure()
    db.x("DELETE FROM bandit")
    db.set_setting("bandit_routing", "on")


# ---------- bandit ----------
def test_detect():
    assert bandit.detect("bandit") == ("bandit", "stats")
    assert bandit.detect("bandit off") == ("bandit", "off")
    assert bandit.detect("bandit reset") == ("bandit", "reset")
    assert bandit.detect("bandits") is None
    assert bestofn.detect("best 3: write ad copy") == ("bestofn", 3, "write ad copy")
    assert bestofn.detect("best: write ad copy") == ("bestofn", 3, "write ad copy")
    assert bestofn.detect("best deal khuje dao") is None


def test_prior_dominates_without_data():
    _reset()
    rng = random.Random(1)
    picks = [bandit.pick("write", ["claude", "gemini", "local"], rng) for _ in range(300)]
    assert picks.count("claude") > picks.count("local")          # preference order is the prior
    assert picks.count("claude") > 100


def test_learns_cheaper_model_that_passes():
    _reset()
    for _ in range(40):
        bandit.record("write", "claude", True, 0.05)
        bandit.record("write", "gemini", True, 0.002)
    rng = random.Random(2)
    picks = [bandit.pick("write", ["claude", "gemini"], rng) for _ in range(300)]
    assert picks.count("gemini") > picks.count("claude") * 2       # same quality, far cheaper -> takes over


def test_does_not_abandon_good_expensive_model_when_cheap_fails():
    _reset()
    for _ in range(40):
        bandit.record("code", "claude", True, 0.05)
        bandit.record("code", "gemini", False, 0.002)
    rng = random.Random(3)
    picks = [bandit.pick("code", ["claude", "gemini"], rng) for _ in range(300)]
    assert picks.count("claude") > 250


def test_action_never_routed_and_off_switch():
    _reset()
    for _ in range(50):
        bandit.record("action", "local", True, 0.0)
    assert bandit.pick("action", ["claude", "local"]) == "claude"
    db.set_setting("bandit_routing", "off")
    assert bandit.pick("write", ["claude", "gemini"]) == "claude"
    db.set_setting("bandit_routing", "on")
    assert bandit.pick("write", []) is None
    assert bandit.pick("write", ["only"]) == "only"


def test_report_and_reset():
    _reset()
    assert "ekhono kichu shikhe ni" in bandit.report()
    bandit.record("write", "claude", True, 0.01)
    bandit.record("write", "claude", False, 0.01)
    r = bandit.report()
    assert "claude" in r and "50%" in r
    bandit.reset()
    assert bandit.stats("write") == {}


def test_router_uses_bandit(monkeypatch):
    from app import router, providers
    _reset()
    db.set_setting("main_provider", "auto")
    monkeypatch.setattr(providers, "available", lambda p, ws=0: p in ("claude", "gemini"))
    monkeypatch.setattr(providers, "healthy_first", lambda c: c)
    monkeypatch.setattr(providers, "is_busy", lambda p: False)
    monkeypatch.setattr(providers, "local_is_slow", lambda: False)
    for _ in range(60):
        bandit.record("write", "claude", True, 0.05)
        bandit.record("write", "gemini", True, 0.001)
    chosen = {router.choose("write", 1)[0] for _ in range(30)}
    assert "gemini" in chosen
    # 'action' is never bandit-routed: same answer with the bandit on or off, whatever it has "learned"
    for _ in range(60):
        bandit.record("action", "gemini", True, 0.0)
        bandit.record("action", "claude", False, 0.05)
    on = router.choose("action", 1)[0]
    db.set_setting("bandit_routing", "off")
    off = router.choose("action", 1)[0]
    db.set_setting("bandit_routing", "on")
    assert on == off


# ---------- best-of-N ----------
class FakeLLM:
    def __init__(self, judge_pick=2):
        self.calls = []
        self.judge_pick = judge_pick

    def __call__(self, ws_id, system, user, task, images=None, fresh=False):
        self.calls.append((task, fresh, system[:30]))
        if task == "judge" or "strict senior editor" in system:
            return '{"best": %d, "reason": "clearest", "steal": ""}' % self.judge_pick
        return f"DRAFT-{len([c for c in self.calls if c[0] != 'judge'])}-" + "x" * 50


def test_best_of_n_generates_n_plus_judge(monkeypatch):
    import app.quality as quality
    monkeypatch.setattr(quality, "ask_strong", lambda *a, **k: None)
    f = FakeLLM(judge_pick=1)
    text, info = bestofn.generate(1, "sys", "task", "write", 3, f, rng=random.Random(0))
    assert info["n"] == 3 and text.startswith("DRAFT-")
    drafts = [c for c in f.calls if c[0] == "write"]
    assert len(drafts) == 3 and all(c[1] for c in drafts)            # all fresh (cache bypass)
    assert any(c[0] == "judge" for c in f.calls)
    assert len({c[2] for c in drafts}) >= 1


def test_best_of_n_judge_pick_is_mapped_back_through_shuffle(monkeypatch):
    import app.quality as quality
    monkeypatch.setattr(quality, "ask_strong", lambda *a, **k: None)
    seen = {}

    def llm(ws_id, system, user, task, images=None, fresh=False):
        if task == "judge":
            seen["user"] = user
            return '{"best": 1, "reason": "r", "steal": ""}'
        llm.n += 1
        return f"UNIQUE{llm.n}" + "y" * 40
    llm.n = 0
    text, info = bestofn.generate(1, "sys", "task", "write", 3, llm, rng=random.Random(5))
    first_shown = seen["user"].split("=== DRAFT 1 ===\n")[1][:7]
    assert text.startswith(first_shown)                               # the draft the judge saw as #1 won


def test_best_of_n_judge_failure_falls_back(monkeypatch):
    import app.quality as quality
    monkeypatch.setattr(quality, "ask_strong", lambda *a, **k: None)

    def llm(ws_id, system, user, task, images=None, fresh=False):
        if task == "judge":
            return "not json"
        llm.n += 1
        return "short" if llm.n == 1 else "a much longer complete draft " * 5
    llm.n = 0
    text, info = bestofn.generate(1, "s", "t", "write", 2, llm)
    assert "longer" in text and "judge uttor dey ni" in info["reason"]


def test_best_of_n_steal_merges(monkeypatch):
    import app.quality as quality
    monkeypatch.setattr(quality, "ask_strong", lambda *a, **k: None)

    def llm(ws_id, system, user, task, images=None, fresh=False):
        if task == "judge":
            return '{"best": 1, "reason": "r", "steal": "add a guarantee line"}'
        if system.startswith("Improve the DRAFT"):
            return "MERGED " + "z" * 80
        return "orig draft " * 10
    text, info = bestofn.generate(1, "s", "t", "write", 2, llm)
    assert text.startswith("MERGED") and "idea jora" in info["reason"]


def test_best_of_one_and_no_ai():
    def llm(ws_id, system, user, task, images=None, fresh=False):
        return "only one"
    t, info = bestofn.generate(1, "s", "t", "write", 1, llm)
    assert t == "only one" and info["n"] == 1
    t2, info2 = bestofn.generate(1, "s", "t", "write", 3, lambda *a, **k: None)
    assert t2 == "" and info2["n"] == 0


def test_proposal_uses_best_of_n(tmp_path, monkeypatch):
    import app.quality as quality
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(quality, "strong_ready", lambda ws_id=0: None)
    monkeypatch.setattr(quality, "ask_strong", lambda *a, **k: None)
    db.set_setting("best_of_n", "2")
    calls = []

    def llm(ws_id, system, user, task, images=None, fresh=False):
        calls.append(task)
        if task == "judge":
            return '{"best": 1, "reason": "ok", "steal": ""}'
        return "# Title\n## Summary\nbody " * 3

    class C:
        ws_id = 71
    out = proposal.generate(C(), "Rahim", "ecommerce site", llm)
    db.set_setting("best_of_n", "1")
    assert "Proposal ready" in out and calls.count("write") == 2 and "judge" in calls
