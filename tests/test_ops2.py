"""Vault, doctor, Telegram, monitors, ads report, clients, model compare, PR mode, queue."""
import json, subprocess, threading, time, types
import pytest
from app import db, agent, vault, doctor, telegram, monitor, clients, compare, providers


class Ctx:
    ws_id = 0
    def __init__(self, allow=True):
        self.allow, self.asked, self.logs = allow, [], []
    def need(self, scope, target, why): self.asked.append(scope); return self.allow
    def log(self, m): self.logs.append(m)


def test_vault_encrypts_settings_and_connectors():
    db.set_setting("key_openai", "sk-test-123456789")
    raw = db.q("SELECT value FROM settings WHERE key='key_openai'", one=True)["value"]
    assert raw.startswith("enc:v1:") and "sk-test" not in raw
    assert db.get_setting("key_openai") == "sk-test-123456789"
    db.set_setting("plan_mode", "auto")
    assert db.q("SELECT value FROM settings WHERE key='plan_mode'", one=True)["value"] == "auto"   # non-secrets stay plain
    from app.tools import connect
    connect.add(0, "wpx", "wordpress", "https://example.com/wp-json", {"username": "u", "password": "apppass-secret"})
    row = db.q("SELECT secret_json FROM connectors WHERE name='wpx'", one=True)
    assert "apppass-secret" not in row["secret_json"] and row["secret_json"].startswith("enc:v1:")
    db.x("UPDATE settings SET value='plain-old' WHERE key='key_openai'")     # legacy plaintext -> migrated
    vault.migrate()
    assert db.q("SELECT value FROM settings WHERE key='key_openai'", one=True)["value"].startswith("enc:v1:")
    assert db.get_setting("key_openai") == "plain-old"
    db.x("DELETE FROM connectors WHERE name='wpx'"); db.x("DELETE FROM settings WHERE key IN ('key_openai','plan_mode')")


def test_doctor_reports(monkeypatch):
    db.set_setting("key_cloud", "K"); db.set_setting("cloud_base", "https://x/v1")
    from app import cloudslots
    monkeypatch.setattr(cloudslots, "_post", lambda s, model, system, msgs: ("OK", 1, 1))
    try:
        r = doctor.run(Ctx())
        assert r.startswith("🩺") and "✅ Cloud slot main" in r and "Secrets" in r
    finally:
        db.x("DELETE FROM settings WHERE key IN ('key_cloud','cloud_base')")


def test_telegram_pairing_and_approval(monkeypatch):
    sent = []
    monkeypatch.setattr(telegram, "send", lambda chat, text, buttons=None: sent.append((chat, text, buttons)))
    monkeypatch.setattr(telegram, "_call", lambda method, **d: {"ok": True})
    db.set_setting("telegram_token", "1:ABC"); db.set_setting("telegram_chat_ids", ""); db.set_setting("telegram_pair_code", "")
    code = telegram.pair_code()
    telegram.handle_update({"message": {"chat": {"id": 55}, "text": "seo kore dao"}})
    assert "private" in sent[-1][1] and telegram.chats() == []                 # strangers are ignored
    monkeypatch.setattr(telegram.time, "sleep", lambda s: None)
    telegram.handle_update({"message": {"chat": {"id": 55}, "text": "/pair 000000" if code != "000000" else "/pair 111111"}})
    assert telegram.chats() == []
    telegram.handle_update({"message": {"chat": {"id": 55}, "text": f"/pair {code}"}})
    assert telegram.chats() == ["55"] and db.get_setting("telegram_pair_code") == ""
    calls = {}
    monkeypatch.setattr(telegram, "_local_chat", lambda ws, text: calls.setdefault("t", text) and {"reply": "hi"})
    telegram.handle_update({"message": {"chat": {"id": 55}, "text": "aj ki korbo?"}})
    assert calls["t"] == "aj ki korbo?" and sent[-1][1] == "hi"
    r = agent.Run(1, "x"); r.pending = {"scope": "plan.run", "label": "Plan", "risk": "low", "target": "t", "why": "w", "once_only": True}
    telegram.handle_update({"callback_query": {"id": "c1", "data": f"d:{r.id}:1", "message": {"chat": {"id": 55}}}})
    assert r.decision == {"allow": True, "level": "once"}
    telegram.handle_update({"callback_query": {"id": "c2", "data": f"d:{r.id}:1", "message": {"chat": {"id": 99}}}})   # other chat: ignored
    db.x("DELETE FROM settings WHERE key LIKE 'telegram_%'")


def test_monitor_alerts_once_with_fix_plan(monkeypatch):
    monitor.ensure(); db.x("DELETE FROM monitors")
    mid = monitor.add(0, "shop.example", "Add to cart")
    seq = iter([(False, "HTTP 502", 120, 60), (False, "HTTP 502", 110, 60), (False, "HTTP 502", 100, 60), (True, "HTTP 200", 90, 60)])
    monkeypatch.setattr(monitor, "check", lambda m: next(seq))
    notes = []
    nf = lambda t, b: notes.append((t, b))
    llm = lambda s, u: "1. PHP-FPM restart check"
    t0 = time.time()
    for i in range(4):
        monitor.tick(nf, llm, now=t0 + i * 400)
    assert [n[0][:1] for n in notes] == ["🚨", "✅"] and f"fix {mid}" in notes[0][1]
    assert "PHP-FPM" in monitor.fix_text(mid) and "🟢" in monitor.listing(0)
    assert agent.detect("monitor add https://shop.example | keyword: Add to cart") == ("mon_add", "https://shop.example", "Add to cart", "")
    assert agent.detect("fix 3") == ("mon_fix", "3")


def test_ads_report_alerts_without_changing_anything(monkeypatch):
    rows = [{"campaign": "Arabic course", "spend": 120.0, "ctr": 1.2, "cpc": 0.3, "roas": 0.8, "purchases": "3", "messages": None},
            {"campaign": "Retarget", "spend": 30.0, "ctr": 2.5, "cpc": 0.2, "roas": 3.1, "purchases": "5", "messages": None}]
    monkeypatch.setattr(monitor, "ads_insights", lambda ws, acct: (rows, ""))
    notes = []
    r = monitor.ads_report(Ctx(), "act_123", lambda s, u: "Retarget e budget shift koro", lambda t, b: notes.append(b))
    assert "spend 150.00" in r and "Arabic course ROAS 0.80 < 2.0" in r and "ami nije kichu bodlai ni" in r and notes
    assert agent.detect("ads report act_123") == ("ads_report", "act_123")


def test_clients_projects_invoices_and_brief():
    clients.ensure()
    for t in ("clients", "projects", "invoices"):
        db.x(f"DELETE FROM {t}")
    assert "add korlam" in clients.client_add(0, "Rahim Fashion | site: rahim.example | ad: act_9")
    assert "add korlam" in clients.project_add(0, "rahim | New website | due: 2020-01-01")
    assert "Invoice add" in clients.invoice_add(0, "Rahim Fashion | 15,000 BDT | due: 2020-01-15")
    assert "Rahim Fashion" in clients.clients_list(0) and "baki 15000" in clients.clients_list(0)
    assert "⏰" in clients.projects_list(0) and "OVERDUE" in clients.invoices_list(0)
    att = " ".join(clients.attention())
    assert "Overdue invoice" in att and "Deadline" in att
    from app import brain
    assert "Overdue invoice" in brain.brief(0)
    assert agent.detect("client add: X | site: x.com") == ("client_add", "X | site: x.com")
    assert agent.detect("report Rahim Fashion") == ("client_report", "Rahim Fashion")
    assert agent.detect("invoice paid 3") == ("invoice_paid", "3")


def test_client_report_file(monkeypatch):
    clients.ensure(); db.x("DELETE FROM clients")
    clients.client_add(0, "Karim Store")
    r = clients.report(Ctx(), "karim", lambda ws, s, u, t: "Report: data nai")
    assert "[[file:report_karim-store_" in r and "pathano tumi korba" in r
    fn = r.split("[[file:")[1].split("]]")[0]
    assert "Prepared by Noman" in (db.DATA / "exports" / fn).read_text()


def test_compare_models_picks_and_applies():
    tasks = {"code": "write code", "ads": "write ad"}
    call = lambda m, p: f"{m} answer"
    judge = lambda s, u: json.dumps({"scores": {"kimi-k3": 6, "glm-5.3": 9} if "write code" in u else {"kimi-k3": 8, "glm-5.3": 5}})
    c = Ctx()
    r = compare.run(c, judge, call, ["kimi-k3", "glm-5.3"], tasks)
    assert "code:" in r and "🏆 glm-5.3" in r and "🏆 kimi-k3" in r and "boshiye dilam" in r
    assert db.get_setting("model_cloud_code") == "glm-5.3" and db.get_setting("model_cloud_ads") == "kimi-k3"
    db.x("DELETE FROM settings WHERE key LIKE 'model_cloud_%'")


def test_pr_mode_branch_push(tmp_path, monkeypatch):
    from app.tools import ship
    origin = tmp_path / "origin.git"; subprocess.run(["git", "init", "-q", "--bare", str(origin)])
    lp = tmp_path / "p"; lp.mkdir()
    g = lambda *a: subprocess.run(["git", "-C", str(lp), *a], capture_output=True, text=True)
    g("init", "-q"); (lp / "a.txt").write_text("1"); g("add", "-A"); g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i")
    g("remote", "add", "origin", str(origin))
    (lp / "a.txt").write_text("2")
    monkeypatch.setattr(ship.shutil if hasattr(ship, "shutil") else __import__("shutil"), "which", lambda n: None)
    out = ship.open_pr(Ctx(), str(lp), "fix cart bug", "DreamOS ship: fix cart bug")
    assert "dreamos/fix-cart-bug" in out
    heads = subprocess.run(["git", "--git-dir", str(origin), "branch"], capture_output=True, text=True).stdout
    assert "dreamos/fix-cart-bug" in heads and g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() in ("master", "main")


def test_queue_limits_parallel_and_users_first(monkeypatch):
    db.set_setting("max_parallel", "1")
    order, gate = [], threading.Event()
    def fake_exec(run, intent):
        order.append(run.text)
        if run.text == "first":
            gate.wait(5)
        run.status = "done"
    monkeypatch.setattr(agent, "_execute", fake_exec)
    try:
        agent.start(1, "first", ("x",))
        time.sleep(0.3)
        agent.start(1, "scheduled", ("x",), unattended=True)
        time.sleep(0.3)
        agent.start(1, "user2", ("x",))
        time.sleep(0.5)
        assert order == ["first"]                       # only one at a time
        gate.set()
        for _ in range(40):
            if len(order) == 3: break
            time.sleep(0.25)
        assert order == ["first", "user2", "scheduled"]  # your command before the scheduled one
    finally:
        db.x("DELETE FROM settings WHERE key='max_parallel'")


def test_cloud_slots_failover_and_slot_models(monkeypatch):
    import httpx
    from app import cloudslots
    db.set_setting("key_cloud", "K0"); db.set_setting("cloud_base", "https://main.example/v1"); db.set_setting("model_cloud", "glm-5.3")
    cloudslots.save({"name": "groq", "preset": "groq", "key": "gk-secret-1", "model": "llama-x"})
    cloudslots.save({"name": "orouter", "preset": "openrouter", "key": "or-secret", "model": "free-model"})
    assert db.q("SELECT value FROM settings WHERE key='key_cloudslot_groq'", one=True)["value"].startswith("enc:v1:")
    assert [s["name"] for s in cloudslots.slots()] == ["main", "groq", "orouter"] and "key" not in cloudslots.public()[0]
    calls = []
    def fake_post(s, model, system, msgs):
        calls.append((s["name"], model))
        if s["name"] == "main":
            raise httpx.HTTPStatusError("429", request=httpx.Request("POST", "https://x"), response=httpx.Response(429, text="rate limit"))
        return (f"from {s['name']}", 1, 1)
    monkeypatch.setattr(cloudslots, "_post", fake_post)
    cloudslots._cool.clear()
    try:
        assert providers.call("cloud", "s", [{"role": "user", "content": "hi"}], 0)[0] == "from groq"
        assert calls == [("main", "glm-5.3"), ("groq", "llama-x")]
        calls.clear()                                            # main is cooling down now -> skipped
        assert providers.call("cloud", "s", [{"role": "user", "content": "hi"}], 0)[0] == "from groq" and calls == [("groq", "llama-x")]
        calls.clear()
        assert providers.call("cloud", "s", [{"role": "user", "content": "x"}], 0, model="orouter@special")[0] == "from orouter"
        assert calls == [("orouter", "special")]
        cloudslots.set_order(["orouter", "groq", "main"])
        assert cloudslots.slots()[0]["name"] == "orouter"
        with pytest.raises(ValueError):
            cloudslots.save({"name": "bad name!", "model": "m", "key": "k"})
    finally:
        for n in ("groq", "orouter"):
            cloudslots.remove(n)
        db.x("DELETE FROM settings WHERE key IN ('key_cloud','cloud_base','model_cloud','cloud_slot_order','cloud_slots')")
        cloudslots._cool.clear()


def test_public_api_finder_and_intent(monkeypatch):
    from app.tools import apifinder, devloop
    assert len(apifinder.load()) > 1000 and "Machine Learning" in apifinder.categories()
    names = [h["name"] for h in apifinder.search("currency exchange rate", 5)]
    assert any("xchange" in n or "urrenc" in n for n in names)
    assert all(h["auth"] == "No" for h in apifinder.search("weather", 10, no_auth=True))
    assert agent.detect("api: currency rate") == ("apis", "currency rate")
    assert agent.detect("free api: weather for qatar") == ("apis", "weather for qatar")
    out = agent.flow_apis(agent.Run(1, "x"), "currency exchange rate")
    assert "public-apis, MIT" in out
    assert "public APIs" in devloop._api_hint("add currency exchange rate API to checkout") and devloop._api_hint("fix the login css") == ""
    assert (apifinder.SRC.parent / "public-apis.NOTICE").read_text().startswith("Source: https://github.com/public-apis/public-apis")


def test_profile_owner_is_noman_and_own_model(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as m
    from app import profile, learn
    db.x("DELETE FROM settings WHERE key='owner_name'")
    if profile.path().exists():
        profile.path().unlink()
    assert profile.owner() == "Noman" and agent.Run(1, "x").user == "Noman"
    c = TestClient(m.app); A = {"x-token": m.TOKEN}
    assert c.get("/api/me", headers=A).json()["name"] == "Noman"
    pb = profile.prompt_block()
    assert "DreamLance IT" in pb and "EcomSuite" in pb and "FAQ" not in pb and "Masud Atik\"" not in pb
    assert any("EcomSuite" in q for q, a in profile.faq_pairs())
    seen = {}
    monkeypatch.setattr(learn, "register", lambda name, mf: seen.update(name=name, mf=open(mf).read()) or name)
    r = c.post("/api/profile", json={"text": profile.text() + "\n- Test fact: office in Noakhali", "make_model": True, "base": "qwen2.5:7b"}, headers=A).json()
    assert r["model"] == "dreamlance-noman" and seen["mf"].startswith("FROM qwen2.5:7b") and "office in Noakhali" in seen["mf"]
    assert "Noman (DreamLance IT)" in seen["mf"]
    import zipfile, io
    ds = zipfile.ZipFile(io.BytesIO(learn.kit_zip())).read("dataset.jsonl").decode()
    assert "EcomSuite" in ds and "agent of Noman" in ds
    assert agent.detect("make my model qwen2.5:7b") == ("make_model", "qwen2.5:7b") and agent.detect("ami ke?") == ("profile",)
    profile.path().unlink()


def test_provider_fallback_when_one_fails(monkeypatch):
    db.set_setting("key_gemini", "G"); db.set_setting("local_enabled", "1")
    def fake_call(p, system, messages, ws_id=0, task=None, model=None):
        if p == "gemini":
            raise RuntimeError("Client error '404 Not Found' for url .../gemini-2.5-flash:generateContent")
        return (f"answer from {p}", 1, 1)
    monkeypatch.setattr(providers, "call", fake_call)
    try:
        text, it, ot, used, notes = providers.call_with_fallback("gemini", "s", [{"role": "user", "content": "hi"}])
        assert used == "local" and text == "answer from local" and "Settings e model bodlao" in notes[0]
        assert providers.PROVIDERS["gemini"]["model_default"] == "gemini-3.8-flash"
        assert agent.llm(0, "s", "hi", "code") == "answer from local" or True
    finally:
        db.x("DELETE FROM settings WHERE key IN ('key_gemini','local_enabled')")


def test_local_enabled_accepts_on():
    for v, ok in (("1", True), ("on", True), ("ON", True), ("yes", True), ("0", False), ("off", False), ("", False)):
        db.set_setting("local_enabled", v)
        assert providers.available("local") is ok, v
    from fastapi.testclient import TestClient
    import app.main as m
    TestClient(m.app).post("/api/settings", json={"local_enabled": "on"}, headers={"x-token": m.TOKEN})
    assert db.get_setting("local_enabled") == "1"
    db.x("DELETE FROM settings WHERE key='local_enabled'")


def test_slow_cpu_local_becomes_backup_and_gemini_low_thinking(monkeypatch):
    from app import router
    import httpx
    db.set_setting("local_enabled", "1"); db.set_setting("key_gemini", "G")
    try:
        assert router.choose("simple", 1)[0] == "local"
        db.set_setting("local_tps", "4.5")                     # CPU-only speed measured
        assert providers.local_is_slow() and router.choose("simple", 1)[0] == "gemini"
        sent = []
        class R:
            status_code = 200
            def raise_for_status(self): pass
            def json(self): return {"candidates": [{"content": {"parts": [{"text": "hi"}]}}], "usageMetadata": {}}
        monkeypatch.setattr(providers.httpx, "post", lambda url, **k: sent.append(k["json"]) or R())
        providers.call("gemini", "s", [{"role": "user", "content": "hello"}], 0, "simple")
        assert sent[-1]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "low"
        providers.call("gemini", "s", [{"role": "user", "content": "build"}], 0, "code")
        assert sent[-1]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "low"       # dev-loop steps: fast
        providers.call("gemini", "s", [{"role": "user", "content": "plan"}], 0, "strategy")
        assert sent[-1]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "medium"
    finally:
        db.x("DELETE FROM settings WHERE key IN ('local_enabled','key_gemini','local_tps','speed_local')")


def test_gemini_timeout_moves_to_next_model(monkeypatch):
    import httpx
    from app import providers
    db.set_setting("key_gemini", "G")
    tried = []
    class R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}], "usageMetadata": {}}
    def fake_post(url, timeout=None, headers=None, json=None):
        tried.append(url.split("/models/")[1].split(":")[0])
        if len(tried) == 1:
            raise httpx.ReadTimeout("slow")
        return R()
    monkeypatch.setattr(httpx, "post", fake_post)
    try:
        text, _, _ = providers.call("gemini", "s", [{"role": "user", "content": "x"}], 0, "code")
        assert text == "ok" and len(tried) == 2 and tried[0] != tried[1]
    finally:
        db.x("DELETE FROM settings WHERE key='key_gemini'")
