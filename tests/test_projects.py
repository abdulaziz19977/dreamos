"""Projects (own/client) instead of fixed tabs, website builder writes real files in a chosen folder, downloads, model picker,
site check, code map."""
import io, json, subprocess, sys, zipfile
import httpx
from fastapi.testclient import TestClient
from app import db, agent, projects, models
from app.tools import sitecheck, repomap, ship
import app.main as m

c = TestClient(m.app)
A = {"x-token": m.TOKEN}


class Ctx:
    def __init__(self, ws_id, answer=""):
        self.ws_id, self.answer, self.asked, self.q = ws_id, answer, [], []
    def need(self, scope, target, why):
        self.asked.append(scope); return True
    def ask_input(self, q, ex=""):
        self.q.append(q); return self.answer
    def log(self, m): pass


def test_projects_api_client_fields_archive_and_prompt(tmp_path):
    r = c.post("/api/workspace", json={"name": "Rahim Tailors", "kind": "client", "client": "Rahim, 017", "folder": str(tmp_path), "notes": "5 page site"}, headers=A)
    assert r.status_code == 200, r.text
    wid = r.json()["id"]
    assert c.post("/api/workspace", json={"name": "Rahim Tailors"}, headers=A).status_code == 400
    assert c.post("/api/workspace", json={"name": "x", "folder": "relative/path"}, headers=A).status_code == 400
    w = next(x for x in c.get(f"/api/state?ws={wid}", headers=A).json()["workspaces"] if x["id"] == wid)
    assert w["kind"] == "client" and w["client"].startswith("Rahim") and w["folder"] == str(tmp_path) and w["archived"] == 0
    pb = projects.prompt_block(projects.get(wid))
    assert "CLIENT project for Rahim" in pb and str(tmp_path) in pb and "Never mix" in pb and "build:" in pb
    assert c.post(f"/api/workspace/{wid}", json={"name": "Rahim Tailors BD", "archived": True}, headers=A).json()["ok"]
    assert projects.get(wid)["archived"] == 1 and projects.get(wid)["name"] == "Rahim Tailors BD" and projects.get(wid)["kind"] == "client"


def test_build_asks_drive_creates_tidy_folder_and_remembers(tmp_path, monkeypatch):
    wid = db.x("INSERT INTO workspaces(name,kind,created) VALUES('Karim Shop','client',0)")
    def fake_ship(ctx, folder, instr, test_cmd=None, staging=None, llm=None):
        from pathlib import Path
        f = Path(folder)
        (f / "index.html").write_text('<html><head><title>K</title><meta name="viewport" content="x"><link href="assets/css/style.css" rel="stylesheet"></head><body><h1>K</h1></body></html>')
        (f / "assets/css/style.css").write_text("body{}")
        r = subprocess.run(test_cmd, shell=True, cwd=f, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        return "done\n\n✅ test PASS"
    monkeypatch.setattr(ship, "ship", fake_ship)
    monkeypatch.setattr(sitecheck, "browser_check", lambda start, slug: ([], []))
    monkeypatch.setattr(projects, "drives", lambda: [tmp_path])
    ctx = Ctx(wid, "1")                                        # "1" = first drive in the list
    out = projects.build(ctx, "kapor-er dokaner jonno website, Bangla, WhatsApp button")
    root = tmp_path / "DreamLance-Projects" / "karim-shop"
    site = next(root.iterdir())
    assert ctx.q and "kothay rakhbo" in ctx.q[0] and ctx.asked == ["files.write"]
    for f in ("README.md", "docs/brief.md", "tests/check_site.py", "index.html", "assets/css/style.css"):
        assert (site / f).exists(), f
    assert projects.get(wid)["folder"] == str(root) and f"[[path:{site}]]" in out and "Kono shomossha pai ni" in out
    ctx2 = Ctx(wid, "")                                        # second build: no question, same project folder
    projects.build(ctx2, "landing page for eid offer, Bangla")
    assert ctx2.q == [] and len(list(root.iterdir())) == 2
    wid2 = db.x("INSERT INTO workspaces(name,created) VALUES('Exact Folder',0)")
    exact = tmp_path / "my-client-work"
    projects.build(Ctx(wid2, str(exact)), "website for a dentist in Feni")      # a typed folder path is used as is
    assert projects.get(wid2)["folder"] == str(exact) and any(exact.iterdir())


def test_check_site_script_catches_broken_link(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "check_site.py").write_text(projects.CHECK_SITE)
    (tmp_path / "index.html").write_text('<title>x</title><meta name="viewport"><img src="assets/images/nai.png">')
    r = subprocess.run([sys.executable, "tests/check_site.py"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 1 and "nai.png" in r.stdout
    issues, n = sitecheck.static_check(tmp_path)
    assert n == 1 and any("nai.png" in i for i in issues) and any("alt" in i for i in issues) and any("H1" in i for i in issues)


def test_download_only_inside_dreamos_or_project_folders(tmp_path):
    f = db.DATA / "exports" / "hello.txt"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("hi")
    assert c.get("/api/dl", params={"path": str(f)}, headers=A).text == "hi"
    assert c.get("/api/dl", params={"path": "/etc/passwd"}, headers=A).status_code == 403
    assert c.get("/api/dl", params={"path": str(db.DB_PATH)}, headers=A).status_code == 403
    proj = tmp_path / "site"
    (proj / "css").mkdir(parents=True)
    (proj / "index.html").write_text("<h1>x</h1>"); (proj / "css" / "a.css").write_text("x"); (proj / ".env").write_text("SECRET=1")
    assert c.get("/api/dl", params={"path": str(proj)}, headers=A).status_code == 403          # not a project folder yet
    db.x("INSERT INTO workspaces(name,folder,created) VALUES('dl test',?,0)", (str(tmp_path),))
    r = c.get("/api/dl", params={"path": str(proj)}, headers=A)
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "site/index.html" in names and "site/css/a.css" in names and not any(".env" in n for n in names)


def test_model_picker_lists_and_switches(monkeypatch):
    db.set_setting("key_gemini", "g-test")
    class R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"models": [{"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                                            {"name": "models/text-embedding-9", "supportedGenerationMethods": ["embedContent"]}]}
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R())
    ms, err = models.list_models("gemini", 1, fresh=True)
    assert ms == ["gemini-3.8-flash"] and err == ""
    models.set_model("gemini", "gemini-3.6-flash")
    assert db.get_setting("model_gemini") == "gemini-3.6-flash"
    try:
        models.set_model("gemini", "bad name"); assert False
    except ValueError:
        pass
    assert any(t["target"] == "gemini_fast" for t in models.targets(1))
    assert "gemini" in models.command("", 1) and "✅" in models.command("gemini gemini-3.8-flash", 1)
    assert c.get("/api/models/list", params={"target": "gemini"}, headers=A).json()["models"] == ["gemini-3.8-flash"]
    assert c.post("/api/models/set", json={"target": "nope", "model": "x"}, headers=A).status_code == 400


def test_detect_and_code_map(tmp_path):
    assert agent.detect("build: 5 page website for a gym") == ("build", "5 page website for a gym")
    assert agent.detect("amar client er jonno ekta website banao, kapor er dokan")[0] == "build"
    assert agent.detect("website banate koto khoroch hoy?") is None or agent.detect("website banate koto khoroch hoy?")[0] != "build"
    assert agent.detect("site check https://example.com") == ("sitecheck", "https://example.com")
    assert agent.detect("models gemini") == ("model", "gemini") and agent.detect("model") == ("model", "")
    assert agent.detect("model ta kemon?") is None or agent.detect("model ta kemon?")[0] != "model"
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "Order.php").write_text("<?php\nclass Order {\n public function total() {}\n}\nRoute::get('/orders', 'x');")
    (tmp_path / "vendor").mkdir(); (tmp_path / "vendor" / "x.php").write_text("<?php class Vendor {}")
    mp = repomap.build(tmp_path)
    assert "app/Order.php: Order, total, /orders" in mp and "Vendor" not in mp


def test_local_auto_login_only_from_this_pc():
    assert c.get("/auth/local").status_code == 403                                     # test client is not 127.0.0.1
    lc = TestClient(m.app, client=("127.0.0.1", 5555))
    assert lc.get("/auth/local", headers={"host": "127.0.0.1:8000"}).json()["token"] == m.TOKEN
    assert lc.get("/auth/local", headers={"host": "evil.example.com"}).status_code == 403     # DNS rebinding blocked
    assert lc.get("/auth/local", headers={"host": "localhost:8000", "sec-fetch-site": "cross-site"}).status_code == 403
    db.set_setting("local_auto_login", "0")
    assert lc.get("/auth/local", headers={"host": "127.0.0.1:8000"}).status_code == 403
    db.set_setting("local_auto_login", "1")


def test_main_ai_top_bar_and_settings_view():
    from app import router
    db.set_setting("key_gemini", "gem-secret-xyz"); db.set_setting("key_openai", "oai-secret-xyz")
    db.set_setting("main_provider", "openai")
    assert router.choose("code", 1)[0] == "openai" and router.choose("simple", 1)[0] == "openai"
    t = c.get("/api/models/targets?ws=1", headers=A).json()
    assert t["main"] == "openai" and t["auto_pick"] == "openai"
    db.set_setting("main_provider", "claude")                    # not connected -> normal routing
    assert router.choose("simple", 1)[0] in ("gemini", "openai")
    db.set_setting("main_provider", "auto")
    v = c.get("/api/settings/view", headers=A).json()
    assert v["keys_set"]["key_gemini"] is True and v["keys_set"]["key_anthropic"] is False
    assert "secret-xyz" not in json.dumps(v) and "main_provider" in v["values"]
    assert c.post("/api/settings", json={"main_provider": "gemini"}, headers=A).status_code == 200 and db.get_setting("main_provider") == "gemini"
    db.set_setting("main_provider", "auto")
