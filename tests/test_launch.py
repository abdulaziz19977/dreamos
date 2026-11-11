"""Launch marketing pack: files written, Google limits enforced, [CONFIRM] collected, secrets not sent, nothing published."""
import json
from app import agent, brain
from app.tools import launch


class Ctx:
    ws_id = 1
    def __init__(self, allow=True): self.allow, self.asked = allow, []
    def need(self, scope, target, why):
        self.asked.append(scope); return self.allow
    def log(self, m): pass


def _fake(prompts):
    def llm(ws, system, user, task="write"):
        prompts.append(user)
        if "ONE JSON" in system:
            return json.dumps({"headlines": ["Shop Software", "x" * 31, "Easy POS for BD", "Track Stock Fast", "Shop Software"],
                               "descriptions": ["Manage sales and stock from one place.", "d" * 91, "Try it free today."],
                               "keywords": ["shop software bd", "pos software"], "negative_keywords": ["free download"]})
        return "Draft text. Price: [CONFIRM: monthly price] and [CONFIRM: demo link]"
    return llm


def test_launch_pack_files_limits_confirm_and_no_secret(tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "ROOT", tmp_path / "out")
    proj = tmp_path / "shopapp"
    proj.mkdir()
    (proj / "README.md").write_text("# ShopApp\nPOS and stock for BD shops. key sk-abcdef1234567890XYZ0 inside\n", encoding="utf-8")
    (proj / ".env").write_text("SECRET=topsecretvalue", encoding="utf-8")
    prompts, c = [], Ctx()
    res = launch.make(c, str(proj), "kapor-er dokan er jonno", _fake(prompts))
    out = next((tmp_path / "out").iterdir())
    names = sorted(p.name for p in out.glob("*.md"))
    assert names == ["00-positioning.md", "01-landing-page.md", "02-meta-ads.md", "03-google-ads.md", "04-social-reels.md",
                     "05-emails.md", "06-promo-video-brief.md", "README.md"]
    g = (out / "03-google-ads.md").read_text(encoding="utf-8")
    lines = [l for l in g.splitlines() if l.startswith("- ")]
    assert not any(("x" * 31) in l or ("d" * 91) in l for l in lines) and g.count("- Shop Software") == 1      # too long / duplicate dropped
    assert "boro (31>30)" in g and "boro (91>90)" in g
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert "monthly price" in readme and "demo link" in readme and "tumi" in readme.lower()
    all_prompts = "\n".join(prompts)
    assert "topsecretvalue" not in all_prompts and "sk-abcdef" not in all_prompts and "ShopApp" in all_prompts
    assert c.asked == ["files.read"] and "DRAFT" in res and "[CONFIRM]" in res


def test_launch_denied_and_needs_brief(tmp_path):
    proj = tmp_path / "p"
    proj.mkdir()
    (proj / "README.md").write_text("hello", encoding="utf-8")
    assert launch.make(Ctx(allow=False), str(proj), "", _fake([])) == "DENIED"
    assert "launch nopeproj-xyz:" in launch.make(Ctx(), "nopeproj-xyz", "", _fake([]))
    assert "launch pack nai" in launch.listing().lower() or "launch pack" in launch.listing().lower()


def test_launch_ai_down_and_detect(tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "ROOT", tmp_path / "o")
    r = launch.make(Ctx(), "newshop", "software for shops", lambda *a, **k: None)
    assert r.startswith("❌")
    assert agent.detect("launch ~/Projects/dreamschool") == ("launch", "~/Projects/dreamschool", "")
    assert agent.detect("launch shopapp: POS for clothing shops") == ("launch", "shopapp", "POS for clothing shops")
    assert agent.detect("launches") == ("launches",)
    assert agent.detect("launch korbo kobe?") is None
    assert brain.to_intent("launch", {"target": "shopapp", "brief": "x"}) == ("launch", "shopapp", "x")
    assert brain.to_intent("launch", {"target": "two words"}) is None
