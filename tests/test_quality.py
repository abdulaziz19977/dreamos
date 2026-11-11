"""Saver brain: strong model only plans + reviews (with its own budget), cheap model writes; router keeps bulk work off the strong model;
Claude prompt caching; strong teacher; ship via Claude Code CLI."""
from app import db, providers, quality, router, agent
from app.tools import devloop, ship, code


class Ctx:
    ws_id = 1
    def __init__(self): self.asked = []
    def need(self, scope, target, why):
        self.asked.append(scope); return True
    def log(self, m): pass


def _keys():
    db.set_setting("key_anthropic", "sk-ant-test"); db.set_setting("key_gemini", "g-test")
    db.set_setting("quality_mode", "auto"); db.set_setting("strong_budget", "5"); db.set_setting("strong_model", "")
    db.x("DELETE FROM usage WHERE model LIKE 'strong:%'")


def test_router_keeps_everyday_work_off_strong_model():
    db.set_setting("key_anthropic", "sk-ant-test")
    assert not quality.saver_on(1)                       # only one model -> it does everything
    _keys()
    assert quality.saver_on(1) and quality.strong_provider(1) == "claude"
    assert router.choose("code", 1)[0] != "claude" and router.choose("write", 1)[0] != "claude"
    db.set_setting("quality_mode", "off")
    assert router.choose("code", 1)[0] == "claude"
    db.set_setting("quality_mode", "auto")


def test_smart_plan_review_fix_and_budget(monkeypatch):
    _keys()
    calls = []
    def fake_call(p, system, messages, ws_id=0, task=None, model=None):
        calls.append((p, model, system[:30]))
        if "BLUEPRINT" in system:
            return "- open with the pain\n- 3 benefits", 2000, 150
        return '{"ok": false, "fixes": ["add a clear CTA at the end"]}', 3000, 60
    monkeypatch.setattr(providers, "call", fake_call)
    seen = []
    def cheap(ws, system, user, task="write"):
        seen.append(system)
        if "Apply EVERY fix" in system:
            return "Fixed draft with CTA: Order now"
        return "First draft without call to action"
    text, info = quality.smart(1, "Write an ad.", "Product: ShopApp", "ads", llm=cheap)
    assert text.startswith("Fixed draft") and info == {"plan": True, "review": "strong", "fixes": 1, "strong": True}
    assert "open with the pain" in seen[0]                         # cheap writer followed the strong blueprint
    assert all(c[0] == "claude" and c[1] == "claude-opus-5-5" for c in calls) and len(calls) == 2
    assert 0 < quality.strong_spend() < 0.2
    db.set_setting("strong_budget", "0")                           # budget over -> no strong calls, self-review instead
    calls.clear()
    text, info = quality.smart(1, "Write an ad.", "Product", "ads", llm=lambda *a, **k: '{"ok": true, "fixes": []}' if "senior reviewer" in a[1] else "Good draft")
    assert calls == [] and info["review"] == "self" and text == "Good draft"
    assert "budget shesh" in quality.status(1)
    db.set_setting("strong_budget", "5")


def test_claude_prompt_cache_and_token_cost():
    assert providers.claude_system("short") == "short"
    blk = providers.claude_system("x" * 5000)
    assert blk[0]["cache_control"] == {"type": "ephemeral"} and blk[0]["text"] == "x" * 5000
    assert providers.claude_in_tokens({"input_tokens": 100, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 10000}) == 100 + 1250 + 1000


def test_strong_teacher_and_commands(monkeypatch):
    _keys()
    monkeypatch.setattr(quality, "ask_strong", lambda ws, s, u, task="x": "teacher answer")
    t = devloop._default_teacher(1)
    assert t("s", "u") == "teacher answer"
    assert agent.detect("saver") == ("saver", "") and agent.detect("saver budget 10") == ("saver", "budget 10")
    assert agent.detect("deep: amar pricing ki hobe?") == ("deep", "amar pricing ki hobe?")
    assert agent.detect("savers are good") is None or agent.detect("savers are good")[0] != "saver"
    assert "$10" in quality.command("budget 10") and "claude-fable-5-1" in quality.command("model claude-fable-5-1")
    db.set_setting("strong_model", ""); db.set_setting("strong_budget", "5")


def test_ship_uses_claude_code_and_runs_tests_itself(tmp_path, monkeypatch):
    db.set_setting("ship_engine", "auto")
    monkeypatch.setattr(ship.code, "code_task", lambda ctx, f, i: "edited files")
    monkeypatch.setattr(devloop, "dev_task", lambda *a, **k: "DEV LOOP USED")
    import shutil
    monkeypatch.setattr(shutil, "which", lambda n: "/usr/bin/claude" if n == "claude" else None)
    c = Ctx()
    assert "✅ test PASS — Claude Code" in ship._claude_build(c, str(tmp_path), "add x", "true")
    assert "❌ test FAIL" in ship._claude_build(c, str(tmp_path), "add x", "false")
    assert ship._claude_build(c, str(tmp_path), "add x", None) is None        # no tests found -> dev loop
    db.set_setting("ship_engine", "dreamos")
    assert ship._claude_build(c, str(tmp_path), "add x", "true") is None


def test_claude_code_login_expired_falls_back_to_dreamos(tmp_path, monkeypatch):
    db.set_setting("ship_engine", "auto")
    import shutil
    monkeypatch.setattr(shutil, "which", lambda n: "/usr/bin/claude" if n == "claude" else None)
    monkeypatch.setattr(ship.code, "code_task", lambda ctx, f, i: "Failed to authenticate: OAuth session expired and could not be refreshed\n\n--- Changed files ---\n(kono file bodlayni)")
    monkeypatch.setattr(devloop, "dev_task", lambda *a, **k: "built\n\n✅ test PASS — 1 bar")
    c = Ctx()
    assert ship._claude_build(c, str(tmp_path), "x", "true") is None and "/login" in c.claude_note
    out = ship.ship(c, str(tmp_path), "x", "true")
    assert "DreamOS-er nijer AI diye" in out and "✅ test PASS" in out
    db.set_setting("ship_engine", "dreamos")
    from app.projects import folder_name
    assert folder_name("amar jonno akta 1 page er website banao bangla portfolio") == "1-page-website-bangla-portfolio"
