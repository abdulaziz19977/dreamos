"""Deploy (staging -> production), Google Ads PAUSED flow, SEO flows, per-task cloud model, ship pipeline."""
import json, subprocess, types
import pytest
from app import db, agent, providers
from app.tools import deploy, gads, seoflow, ship, connect


class Ctx:
    ws_id = 0
    def __init__(self, allow=True):
        self.allow, self.asked, self.logs = allow, [], []
    def need(self, scope, target, why):
        self.asked.append(scope); return self.allow
    def log(self, m): self.logs.append(m)


# ---------------- deploy ----------------
@pytest.fixture
def repo(tmp_path):
    lp = tmp_path / "proj"; lp.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=lp)
    (lp / "a.txt").write_text("1")
    subprocess.run(["git", "add", "-A"], cwd=lp)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"], cwd=lp)
    key = tmp_path / "id_ed25519"; key.write_text("KEY")
    deploy.ensure(); db.x("DELETE FROM deploy_targets"); db.x("DELETE FROM deploys")
    base = dict(host="1.2.3.4", user="deployer", key_path=str(key), remote_path="/srv/app", local_path=str(lp),
                post_cmd="php artisan migrate --force", health_url="https://staging.example.com")
    return lp, base


class FakeRun:
    """Plays git (local, real) + ssh (fake server)."""
    def __init__(self, server_head="a" * 40, fail_cmd=False):
        self.head, self.fail_cmd, self.ssh = server_head, fail_cmd, []
    def __call__(self, cmd, **kw):
        if cmd[0] == "git":
            if "push" in cmd:
                return types.SimpleNamespace(returncode=0, stdout="pushed", stderr="")
            return subprocess.run(cmd, **kw)
        script = cmd[-1]
        self.ssh.append(script)
        if script.endswith("git rev-parse HEAD'") or "rev-parse HEAD" in script and "reset" not in script:
            return types.SimpleNamespace(returncode=0, stdout=self.head + "\n", stderr="")
        return types.SimpleNamespace(returncode=1 if (self.fail_cmd and "fetch" in script) else 0, stdout="done", stderr="")


def test_target_validation_blocks_injection(repo):
    lp, base = repo
    with pytest.raises(ValueError):
        deploy.save_target(0, {**base, "name": "s", "host": "x; rm -rf /"})
    with pytest.raises(ValueError):
        deploy.save_target(0, {**base, "name": "st", "remote_path": "/srv/app; curl evil"})
    with pytest.raises(ValueError):
        deploy.save_target(0, {**base, "name": "prod", "env": "production"})        # production needs a staging pair
    assert deploy.save_target(0, {**base, "name": "app-staging"}) == "app-staging"


def test_staging_then_production_flow(repo, monkeypatch):
    lp, base = repo
    deploy.save_target(0, {**base, "name": "app-staging"})
    deploy.save_target(0, {**base, "name": "app-prod", "env": "production", "pair": "app-staging", "health_url": "https://example.com"})
    fr = FakeRun(); monkeypatch.setattr(deploy, "RUN", fr); monkeypatch.setattr(deploy, "_health", lambda u: (True, "HTTP 200"))
    ctx = Ctx()
    r = deploy.deploy(ctx, "app-prod")
    assert "Production e jabe na" in r and "deploy.production" not in ctx.asked        # staging first
    r = deploy.deploy(ctx, "app-staging")
    assert r.startswith("✅ staging") and ctx.asked[-1] == "deploy.staging"
    assert any("git reset --hard" in s and "php artisan migrate --force" in s for s in fr.ssh)
    r = deploy.deploy(ctx, "app-prod")
    assert r.startswith("✅ production") and ctx.asked[-1] == "deploy.production"
    assert "rollback app-prod" in r


def test_failed_health_rolls_back_and_dirty_tree_refused(repo, monkeypatch):
    lp, base = repo
    deploy.save_target(0, {**base, "name": "app-staging"})
    fr = FakeRun(server_head="b" * 40); monkeypatch.setattr(deploy, "RUN", fr); monkeypatch.setattr(deploy, "_health", lambda u: (False, "HTTP 500"))
    r = deploy.deploy(Ctx(), "app-staging")
    assert r.startswith("❌") and any(f"git reset --hard {'b' * 40}" in s for s in fr.ssh)
    assert db.q("SELECT status FROM deploys ORDER BY id DESC LIMIT 1", one=True)["status"] == "rolled_back"
    (lp / "a.txt").write_text("changed")
    assert "commit na kora change" in deploy.deploy(Ctx(), "app-staging")
    assert deploy.deploy(Ctx(allow=False), "nope").startswith("Deploy target")


def test_rollback_and_denied(repo, monkeypatch):
    lp, base = repo
    deploy.save_target(0, {**base, "name": "app-staging"})
    fr = FakeRun(server_head="c" * 40); monkeypatch.setattr(deploy, "RUN", fr); monkeypatch.setattr(deploy, "_health", lambda u: (True, "ok"))
    assert deploy.deploy(Ctx(allow=False), "app-staging") == "DENIED"
    assert not fr.ssh                                                           # nothing touched the server
    deploy.deploy(Ctx(), "app-staging")
    r = deploy.rollback(Ctx(), "app-staging")
    assert "c" * 8 in r and any(f"git reset --hard {'c' * 40}" in s for s in fr.ssh)


# ---------------- Google Ads ----------------
COPY = {"campaign": "Arabic course", "final_url": "https://almasud.example/course", "daily_budget": 50,
        "keywords": ["learn gulf arabic", "spoken arabic course", "learn gulf arabic"], "negatives": ["free pdf"],
        "headlines": ["Learn Gulf Arabic Fast!", "Spoken Arabic Course Online For Busy People", "Live Classes", "Start Today"],
        "descriptions": ["Real Gulf dialect for work and daily life. Live classes with a native-level teacher.", "Join 100+ students weekly."],
        "plan": "Search, maximize clicks"}


def test_gads_copy_limits_and_all_paused():
    c = gads.clean_copy(json.loads(json.dumps(COPY)))
    assert all(len(h) <= 30 and "!" not in h for h in c["headlines"]) and len(c["keywords"]) == 2
    ops, budget = gads.build_ops("1234567890", c, 20)
    payload = json.dumps({"mutateOperations": ops})
    assert budget == 20 and '"amountMicros": "20000000"' in payload
    assert "ENABLED" not in payload and payload.count('"PAUSED"') >= 4
    assert "DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING" in payload
    import re
    assert re.search(connect.PRESETS["google_ads"]["forbid"], '{"status": "ENABLED"}')      # connector would block a live payload


def test_gads_make_calls_one_mutate(monkeypatch):
    sent = {}
    monkeypatch.setattr(gads, "find_preset", lambda ws, p: {"name": "gads", "base_url": "https://googleads.googleapis.com/v26"})
    def fake_call(ctx, name, method, path, params, body):
        sent.update(method=method, path=path, n=len(body["mutateOperations"])); return "HTTP 200\n{}"
    monkeypatch.setattr(gads.connect, "call", fake_call)
    llm = lambda ws, s, u, t: json.dumps(COPY)
    r = gads.make(Ctx(), "Arabic course ad, customer 123-456-7890, BD + Qatar, https://almasud.example/course", llm)
    assert "✅ PAUSED campaign" in r and sent["path"] == "/customers/1234567890/googleAds:mutate" and sent["method"] == "POST"
    assert "limit 20" in r
    monkeypatch.setattr(gads, "find_preset", lambda ws, p: {"name": "gads", "base_url": "https://googleads.googleapis.com/v17"})
    assert "purono API version" in gads.make(Ctx(), "ad customer 1234567890 https://x.example", llm)
    monkeypatch.setattr(gads, "find_preset", lambda ws, p: None)
    assert "connector nai" in gads.make(Ctx(), "ad https://x.example", llm)


# ---------------- SEO ----------------
def test_seo_post_is_draft_and_sanitized(monkeypatch):
    seen = {}
    monkeypatch.setattr(seoflow.gads, "find_preset", lambda ws, p: {"name": "wp"} if p == "wordpress" else None)
    def fake_call(ctx, name, method, path, params, body):
        seen.update(path=path, body=body); return 'HTTP 201\n{"link": "https://site/?p=5"}'
    monkeypatch.setattr(seoflow.connect, "call", fake_call)
    art = {"title": "Gulf Arabic greetings", "meta": "m" * 140, "slug": "Gulf Arabic Greetings!", "focus_keyword": "gulf arabic",
           "html": "<h2>Hi</h2><p>text</p><script>alert(1)</script>"}
    r = seoflow.post(Ctx(), "gulf arabic greetings", lambda ws, s, u, t: json.dumps(art))
    assert "DRAFT" in r and seen["path"] == "/wp/v2/posts" and seen["body"]["status"] == "draft"
    assert "<script" not in seen["body"]["content"] and seen["body"]["slug"] == "gulf-arabic-greetings"


def test_seo_plan_uses_search_console(monkeypatch):
    calls = []
    monkeypatch.setattr(seoflow.gads, "find_preset", lambda ws, p: {"name": "gsc"} if p == "search_console" else None)
    def fake_call(ctx, name, method, path, params, body):
        calls.append(path)
        return 'HTTP 200\n' + json.dumps({"rows": [{"keys": ["learn arabic"], "clicks": 3, "impressions": 900, "ctr": 0.003, "position": 8.2}]})
    monkeypatch.setattr(seoflow.connect, "call", fake_call)
    monkeypatch.setattr(seoflow.seo, "audit", lambda u: {"issues": ["Meta description nai"], "url": u})
    seen = {}
    r = seoflow.plan(Ctx(), "almasud.example", lambda ws, s, u, t: seen.setdefault("data", u) and "PLAN")
    assert "sc-domain%3Aalmasud.example" in calls[0] and "learn arabic" in r and "PLAN" in r and "Meta description nai" in r
    assert "untrusted" in seoflow.PLAN_SYS


# ---------------- per-task model, intents, ship ----------------
def test_per_task_cloud_model():
    db.set_setting("model_cloud", "kimi-k3"); db.set_setting("model_cloud_code", "glm-5.3")
    try:
        assert providers.model_for("cloud", "code") == "glm-5.3"
        assert providers.model_for("cloud", "ads") == "kimi-k3" and providers.model_for("cloud") == "kimi-k3"
        assert providers.model_for("claude", "code") == providers.model_name("claude")
    finally:
        db.x("DELETE FROM settings WHERE key IN ('model_cloud','model_cloud_code')")


def test_new_intents():
    assert agent.detect("deploy ecom-staging") == ("deploy", "ecom-staging")
    assert agent.detect("rollback ecom-staging") == ("rollback", "ecom-staging")
    assert agent.detect("deploy targets") == ("deploy_list",)
    assert agent.detect("ship ~/p: add cart | test: php artisan test | staging: ecom-staging") == ("ship", "~/p", "add cart", "php artisan test", "ecom-staging")
    assert agent.detect("google ad banao: arabic course") == ("gads", "arabic course")
    assert agent.detect("seo plan almasud.example") == ("seo_plan", "almasud.example")
    assert agent.detect("blog likho: gulf arabic greetings") == ("seo_post", "gulf arabic greetings")


def test_ship_never_goes_to_production(repo, monkeypatch):
    lp, base = repo
    deploy.save_target(0, {**base, "name": "app-staging"})
    deploy.save_target(0, {**base, "name": "app-prod", "env": "production", "pair": "app-staging"})
    monkeypatch.setattr(ship.devloop, "dev_task", lambda *a, **k: "done\n\n✅ test PASS — 1 bar")
    monkeypatch.setattr(ship.deploy, "deploy", lambda ctx, n: f"DEPLOYED {n}")
    assert "STAGING" in ship.ship(Ctx(), str(lp), "x", staging="app-prod")
    assert ship.ship(Ctx(), str(lp), "x", staging="app-staging").endswith("DEPLOYED app-staging")
    monkeypatch.setattr(ship.devloop, "dev_task", lambda *a, **k: "x\n\n❌ test FAIL (last run)")
    assert "commit/deploy korlam na" in ship.ship(Ctx(), str(lp), "x", staging="app-staging")
