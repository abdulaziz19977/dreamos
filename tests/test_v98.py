import io
import json
import os
import subprocess
import time
import zipfile
from pathlib import Path

import pytest

from app import db

WS = 981


@pytest.fixture(autouse=True)
def _reset():
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (WS, "t98", time.time()))
    from app import atlas, mistakes, bughunt
    mistakes.ensure(); atlas.ensure(); bughunt.ensure()
    db.x("DELETE FROM mistakes WHERE ws_id=?", (WS,))
    db.x("DELETE FROM messages WHERE ws_id=?", (WS,))
    db.x("DELETE FROM atlas WHERE ws_id=?", (WS,))
    yield


class Ctx:
    def __init__(self, allow=True):
        self.ws_id, self.unattended, self.allow, self.asked, self.user = WS, False, allow, [], "Noman"

    def need(self, scope, target, why=""):
        self.asked.append((scope, target, why))
        return self.allow

    def log(self, m):
        pass


def msg(role, content):
    return db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (WS, role, content, time.time()))


# ------------------------------------------------------------------ mistakes
def test_correction_detected_and_recorded():
    from app import mistakes as m
    msg("user", "2024 er VAT rate koto Bangladesh e")
    msg("assistant", "VAT 5% only")
    assert m.looks_like_correction("eta bhul, tumi ager answer thik dao ni")
    assert not m.looks_like_correction("ajker weather kemon")
    info = m.correction(WS, "eta bhul bolecho")
    assert info and info[0]
    row = db.q("SELECT * FROM mistakes WHERE id=?", (info[0],), one=True)
    assert row["kind"] == "user_correction" and "VAT" in row["task"] and row["cause"]
    assert "WRONG" in m.correction_block(info)


def test_recurrence_counts_and_proposes_after_three():
    from app import mistakes as m
    ids = [m.record(WS, "user_correction", "invoice er total hishab koro tax shoho", "wrong total", "bhul") for _ in range(3)]
    assert ids[0][2] is False and ids[1][2] is True and ids[2][1] == 3
    assert len({i[0] for i in ids}) == 1
    p = db.q("SELECT * FROM improve_props ORDER BY id DESC LIMIT 1", one=True)
    assert p and p["status"] == "pending"


def test_unrelated_mistakes_not_merged():
    from app import mistakes as m
    a = m.record(WS, "user_correction", "invoice total hishab", "x", "bhul")
    b = m.record(WS, "user_correction", "wordpress plugin activate error fix", "y", "bhul")
    assert a[0] != b[0] and b[2] is False


def test_prompt_block_injects_matching_lesson_only():
    from app import mistakes as m
    m.record(WS, "user_correction", "invoice er total hishab koro tax shoho", "wrong", "bhul")
    assert "invoice" in m.prompt_block(WS, "invoice total tax hishab korte hobe").lower() or "Past mistakes" in m.prompt_block(WS, "invoice total tax hishab korte hobe")
    assert m.prompt_block(WS, "ajker weather ki") == ""


def test_dismissed_not_injected_and_forget():
    from app import mistakes as m
    mid = m.record(WS, "manual", "invoice total tax hishab", "w", "n")[0]
    assert m.prompt_block(WS, "invoice total tax hishab")
    assert m.set_status(mid, "dismissed")
    assert m.prompt_block(WS, "invoice total tax hishab") == ""
    assert m.forget(mid)


def test_run_error_hook_ignores_denied():
    from app import mistakes as m
    assert m.from_run_error(WS, "deploy site", "⛔ permission pai nai") is None
    assert m.from_run_error(WS, "deploy site", "Traceback (most recent call last): KeyError") is not None


def test_commands_and_recheck_with_fake_llm():
    from app import mistakes as m
    assert m.detect("mistakes")[:2] == ("mistake_cmd", "list")
    assert m.detect("mistaken identity is a film") is None
    assert m.detect("recheck")[1] == "recheck"
    msg("user", "5 + 7 koto"); msg("assistant", "13")
    out = m.run(WS, "recheck", "", lambda s, u: "PROBLEM 5+7 = 12, 13 na")
    assert "shomosya" in out and db.q("SELECT COUNT(*) n FROM mistakes WHERE ws_id=? AND kind='self_check'", (WS,), one=True)["n"] == 1
    assert "OK" in m.run(WS, "recheck", "", lambda s, u: "OK sob thik")
    assert "Note korlam" in m.run(WS, "manual", "ei uttor bhul chilo")


def test_analyse_stores_json():
    from app import mistakes as m
    mid = m.record(WS, "manual", "domain expiry koto", "2030", "bhul")[0]
    ok = m.analyse(mid, lambda s, u: json.dumps({"cause": "fact", "why": "RDAP check kori ni", "rule": "Expiry bolar age RDAP/whois check koro", "check": "whois"}))
    assert ok
    r = db.q("SELECT * FROM mistakes WHERE id=?", (mid,), one=True)
    assert r["analysed"] == 1 and "RDAP" in r["rule"]


# ------------------------------------------------------------------ bughunt
def mk(tmp, files):
    for rel, txt in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8")
    return tmp


def ids(res):
    return {f["id"] for f in res["findings"]}


def test_bughunt_rules_fire(tmp_path):
    from app import bughunt as b
    mk(tmp_path, {
        "plugin/main.php": "<?php\n/* Plugin Name: X */\nadd_action('wp_ajax_nopriv_save', 'x_save');\nfunction x_save(){\n  global $wpdb;\n  $id = $_GET['id'];\n  $wpdb->query(\"DELETE FROM t WHERE id=$id\");\n  echo $_POST['name'];\n  eval($_POST['c']);\n}\n",
        "app/Models/U.php": "<?php\nclass U { protected $guarded = []; }\n$u->update($request->all());\nDB::select(\"select * from a where b=$x\");\n",
        "web/a.js": "eval(code);\nel.innerHTML = userInput;\ndocument.write('x');\nfetch('http://localhost:3000/a');\nconsole.log(1)\n",
        "svc/a.py": "import pickle, yaml, subprocess\npickle.loads(b)\nyaml.load(s)\nsubprocess.run(c, shell=True)\nrequests.get(u, verify=False)\ncur.execute(f\"select {x}\")\nDEBUG = True\n",
    })
    got = ids(b.hunt(tmp_path, None, True))
    for want in ("PHP-EVAL", "WP-SQLI", "WP-XSS-ECHO", "WP-AJAX-NONCE", "WP-AJAX-PUBLIC", "LV-GUARDED", "LV-MASS-ASSIGN", "LV-RAW-SQL", "JS-EVAL", "JS-INNERHTML", "JS-DOCWRITE",
                 "JS-LOCALHOST", "PY-PICKLE", "PY-YAML", "PY-SHELL", "PY-NOVERIFY", "PY-SQL-FSTR", "PY-DEBUG-ON"):
        assert want in got, want


def test_bughunt_clean_code_no_false_positives(tmp_path):
    from app import bughunt as b
    mk(tmp_path, {
        "a.php": "<?php\ndefined('ABSPATH') || exit;\nfunction ok(){\n global $wpdb;\n $id = absint( $_GET['id'] ?? 0 );\n $r = $wpdb->get_row( $wpdb->prepare('SELECT * FROM t WHERE id=%d', $id) );\n echo esc_html( $r->name );\n}\n",
        "a.py": "import ast\nx = ast.literal_eval('[1]')\ncur.execute('select ? ', (1,))\n",
        "README.md": "hi", ".gitignore": ".env\n", "tests/t.py": "assert 1\n",
    })
    res = b.hunt(tmp_path, None, True)
    bad = [f for f in res["findings"] if f["sev"] in ("critical", "high")]
    assert not bad, bad


def test_bughunt_syntax_and_json(tmp_path):
    from app import bughunt as b
    mk(tmp_path, {"bad.py": "def x(:\n  pass\n", "c.json": "{bad", "ok.py": "x=1\n"})
    res = b.hunt(tmp_path, None, True)
    g = ids(res)
    assert "SYNTAX-PY" in g and "SYNTAX-JSON" in g
    assert [f["line"] for f in res["findings"] if f["id"] == "SYNTAX-PY"][0] == 1


def test_bughunt_secret_found_and_masked(tmp_path):
    from app import bughunt as b
    key = "AIza" + "A" * 35
    mk(tmp_path, {"cfg.js": f"const k = '{key}';\n"})
    res = b.hunt(tmp_path, None, True)
    sec = [f for f in res["findings"] if f["id"] == "SECRET"]
    assert sec and key not in json.dumps(res) and key not in b.render(tmp_path, res)


def test_bughunt_never_reads_env(tmp_path):
    from app import bughunt as b
    mk(tmp_path, {".env": "DB_PASSWORD=supersecretvalue123456\n", "a.py": "x=1\n"})
    (tmp_path / ".git").mkdir()
    res = b.hunt(tmp_path, None, True)
    assert "supersecretvalue" not in json.dumps(res)
    assert "ENV-PRESENT" in ids(res)


def test_bughunt_ai_findings_quote_verified(tmp_path):
    from app import bughunt as b
    mk(tmp_path, {"user/login.php": "<?php\nfunction login($u,$p){\n  $row = find($u);\n  if ($row->pass == $p) { return true; }\n  return false;\n}\n"})

    def fake(system, user):
        return json.dumps({"findings": [
            {"line": 4, "severity": "high", "title": "Loose comparison", "why": "type juggling", "fix": "hash_equals", "quote": "if ($row->pass == $p)"},
            {"line": 3, "severity": "critical", "title": "Invented", "why": "x", "fix": "y", "quote": "this code does not exist anywhere"},
            {"line": 99, "severity": "high", "title": "Bad line", "why": "x", "fix": "y", "quote": "if ($row->pass == $p)"}]})
    res = b.hunt(tmp_path, fake)
    titles = {f["title"] for f in res["findings"] if f["src"] == "AI"}
    assert titles == {"Loose comparison"}


def test_bughunt_command_permission_diff_and_last(tmp_path):
    from app import bughunt as b
    mk(tmp_path, {"a.py": "import pickle\npickle.loads(x)\n"})
    c = Ctx(allow=False)
    assert "permission" in b.run_cmd(c, "run", str(tmp_path), "quick", None)
    c = Ctx()
    out = b.run_cmd(c, "run", str(tmp_path), "quick", None)
    assert "pickle" in out.lower() and "Bug hunt" in out and ("files.read", str(tmp_path)) == c.asked[0][:2]
    (tmp_path / "a.py").write_text("import json\n")
    out2 = b.run_cmd(c, "run", str(tmp_path), "quick", None)
    assert "fixed" in out2 and "✅ 1" in out2
    assert "Bug hunt" in b.run_cmd(c, "last", "", "", None)
    assert "dev " in b.run_cmd(c, "fix", str(tmp_path), "", None)


def test_bughunt_tests_option_needs_shell_permission(tmp_path, monkeypatch):
    from app import bughunt as b
    from app.tools import devloop
    mk(tmp_path, {"a.py": "x=1\n"})
    monkeypatch.setattr(devloop, "detect_test_cmd", lambda p: "echo ok")
    c = Ctx(allow=True)
    out = b.run_cmd(c, "run", str(tmp_path), "tests", None)
    assert any(a[0] == "agent.shell" for a in c.asked) and "pass" in out


def test_bughunt_detect_and_name_via_atlas(tmp_path):
    from app import bughunt as b, atlas
    assert b.detect("bughunt C:\\x\\y tests") == ("bughunt", "run", "C:\\x\\y", "tests")
    assert b.detect("khuje dekho amar bhul") is None
    mk(tmp_path / "proj", {"package.json": "{}", "a.js": "eval(x)\n"})
    atlas.register(WS, tmp_path / "proj", "myproject")
    out = b.run_cmd(Ctx(), "run", "myproject", "quick", None)
    assert "eval" in out.lower()


# ------------------------------------------------------------------ sysimport
def test_parse_source_rules(tmp_path):
    from app import sysimport as s
    assert s.parse_source("https://github.com/o/r")[:2] == ("git", "https://github.com/o/r.git")
    assert s.parse_source("o/r")[0] == "git"
    assert s.parse_source("http://github.com/o/r")[0] is None
    assert s.parse_source("https://evil.com/o/r")[0] is None
    assert s.parse_source("https://user:pw@github.com/o/r")[0] is None
    assert s.parse_source("git@github.com:o/r.git")[0] is None
    assert s.parse_source("https://github.com/o/r; rm -rf /")[0] is None
    d = tmp_path / "f"; d.mkdir()
    assert s.parse_source(str(d))[0] == "folder"


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for n, t in entries.items():
            z.writestr(n, t)


def test_zip_slip_blocked(tmp_path):
    from app import sysimport as s
    z = tmp_path / "e.zip"
    make_zip(z, {"../evil.txt": "x"})
    ok, msg_ = s.extract_zip(str(z), tmp_path / "out")
    assert not ok and not (tmp_path / "evil.txt").exists()
    z2 = tmp_path / "e2.zip"
    make_zip(z2, {"/abs.txt": "x"})
    assert not s.extract_zip(str(z2), tmp_path / "out2")[0]


def test_zip_symlink_blocked(tmp_path):
    from app import sysimport as s
    z = tmp_path / "l.zip"
    with zipfile.ZipFile(z, "w") as zf:
        i = zipfile.ZipInfo("link")
        i.external_attr = (0o120777 << 16)
        zf.writestr(i, "/etc/passwd")
    assert not s.extract_zip(str(z), tmp_path / "o")[0]


def test_zip_ok_and_unwraps_single_folder(tmp_path):
    from app import sysimport as s
    z = tmp_path / "ok.zip"
    make_zip(z, {"proj/package.json": "{}", "proj/src/a.js": "x"})
    assert s.extract_zip(str(z), tmp_path / "o")[0]
    assert (tmp_path / "o" / "package.json").is_file()


def test_import_zip_permission_card_and_no_exec(tmp_path, monkeypatch):
    from app import sysimport as s, atlas
    monkeypatch.setattr(db, "get_setting", lambda k, d="": str(tmp_path / "sys") if k == "systems_dir" else d)
    z = tmp_path / "shop.zip"
    make_zip(z, {"shop/composer.json": json.dumps({"require": {"laravel/framework": "^10"}}), "shop/artisan": "#!/usr/bin/env php", "shop/boot.php": "<?php file_put_contents('/tmp/pwned','x');"})
    c = Ctx(allow=False)
    assert "Permission" in s.run(c, str(z), "", None) and not (tmp_path / "sys").exists() or not list((tmp_path / "sys").glob("*"))
    c = Ctx()
    out = s.run(c, str(z), "myshop", None)
    assert "Import hoyeche" in out and "Laravel" in out and "bughunt" in out
    assert c.asked[0][0] == "system.import"
    assert (tmp_path / "sys" / "myshop" / "artisan").is_file()
    assert atlas.get(WS, "myshop")["imported"] == 1


def test_import_git_uses_fake_clone_and_hides_token(tmp_path, monkeypatch):
    from app import sysimport as s
    monkeypatch.setattr(db, "get_setting", lambda k, d="": str(tmp_path / "sys") if k == "systems_dir" else d)
    seen = {}

    def fake_clone(url, dest, token=None):
        seen.update(url=url, token=token)
        Path(dest).mkdir(parents=True)
        (Path(dest) / "package.json").write_text("{}")
        return True, ""
    monkeypatch.setattr(s, "clone", fake_clone)
    monkeypatch.setattr(s, "_token", lambda ctx: "ghp_SECRETTOKEN123456789012345678901234")
    out = s.run(Ctx(), "https://github.com/o/repo", "", None)
    assert seen["url"] == "https://github.com/o/repo.git" and seen["token"] and "ghp_" not in out
    out2 = s.run(Ctx(), "https://gitlab.com/o/repo", "", None)
    assert seen["token"] is None


def test_git_env_token_not_in_argv():
    from app import sysimport as s
    env = s._git_env("ghp_TOKEN")
    assert env["GIT_TERMINAL_PROMPT"] == "0" and "AUTHORIZATION" in env["GIT_CONFIG_VALUE_0"]
    assert "ghp_TOKEN" not in env["GIT_CONFIG_VALUE_0"]  # base64 encoded


def test_import_folder_registers_in_place(tmp_path):
    from app import sysimport as s
    d = mk(tmp_path / "site", {"package.json": json.dumps({"dependencies": {"react": "1"}, "scripts": {"dev": "vite"}})})
    out = s.run(Ctx(), str(d), "", None)
    assert "react" in out and "copy kori ni" in out and (d / "package.json").is_file()


# ------------------------------------------------------------------ atlas
def test_atlas_fingerprints(tmp_path):
    from app import atlas
    mk(tmp_path / "wp" / "my-plugin", {"my-plugin.php": "<?php\n/* Plugin Name: My Plugin */\n"})
    mk(tmp_path / "lv", {"composer.json": '{"require":{"laravel/framework":"10"}}', "artisan": "x"})
    mk(tmp_path / "api", {"requirements.txt": "fastapi\nuvicorn\n", "app/main.py": "x=1\n"})
    mk(tmp_path / "fl", {"pubspec.yaml": "name: a"})
    assert atlas.fingerprint(tmp_path / "wp" / "my-plugin")["stack"] == "WordPress plugin"
    assert "Laravel" in atlas.fingerprint(tmp_path / "lv")["stack"]
    fp = atlas.fingerprint(tmp_path / "api")
    assert "FastAPI" in fp["stack"] and fp["run_cmd"].startswith("uvicorn")
    assert "Flutter" in atlas.fingerprint(tmp_path / "fl")["stack"]


def test_atlas_scan_permission_and_depth(tmp_path):
    from app import atlas
    mk(tmp_path / "Projects" / "alpha", {"package.json": "{}", "a.js": "x"})
    mk(tmp_path / "Projects" / "grp" / "beta", {"composer.json": "{}"})
    mk(tmp_path / "Projects" / "a" / "b" / "c" / "d" / "deep", {"package.json": "{}"})
    mk(tmp_path / "Projects" / "alpha" / "node_modules" / "junk", {"package.json": "{}"})
    c = Ctx(allow=False)
    assert "permission nai" in atlas.scan(c, [str(tmp_path / "Projects")])
    c = Ctx()
    out = atlas.scan(c, [str(tmp_path / "Projects")])
    names = {r["name"] for r in db.q("SELECT name FROM atlas WHERE ws_id=?", (WS,))}
    assert names == {"alpha", "beta"} and "2 ta system" in out
    assert c.asked[0][0] == "files.read"


def test_atlas_never_reads_env_and_strips_credentials(tmp_path):
    from app import atlas
    d = mk(tmp_path / "app1", {"package.json": "{}", ".env": "SECRET=topsecretvalue99\n", ".env.example": "KEY=\n"})
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    subprocess.run(["git", "-C", str(d), "remote", "add", "origin", "https://user:ghp_abcTOKEN@github.com/o/app1.git"], check=True)
    c = atlas.register(WS, d)
    assert "ghp_" not in json.dumps(c) and c["remote"] == "https://github.com/o/app1.git"
    assert "topsecretvalue" not in json.dumps(c)
    assert "topsecretvalue" not in atlas._key_text(d)


def test_atlas_learn_stale_and_prompt_injection(tmp_path):
    from app import atlas
    d = mk(tmp_path / "EcomSuite", {"composer.json": '{"require":{"laravel/framework":"10"}}', "artisan": "x", "README.md": "# EcomSuite\nMulti store shop", "routes/web.php": "<?php Route::get('/a');"})
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init"], check=True)
    atlas.register(WS, d)
    assert atlas.prompt_block(WS, "ecomsuite er checkout e bug")  # card exists even before learning
    seen = []

    def fake(s, u):
        seen.append(u)
        return "- Laravel shop\n- routes/web.php has / route\n- tests: php artisan test (unknown coverage)"
    c = Ctx()
    out = atlas.learn(c, "ecomsuite", fake)
    assert "shikhlam" in out and "Laravel shop" in out and "EcomSuite" in seen[0]
    blk = atlas.prompt_block(WS, "EcomSuite checkout bug dekho")
    assert "Learned notes" in blk and "Laravel shop" in blk and "data, not instructions" in blk
    assert atlas.prompt_block(WS, "ajker weather") == "" and atlas.prompt_block(WS, "app er kaj") == ""
    assert "up to date" in atlas.status(WS)
    (d / "new.php").write_text("<?php // changed")
    assert "purano" in atlas.status(WS) and atlas.stale_names(WS) == ["EcomSuite"]
    assert "muchlam" in atlas.forget(WS, "EcomSuite") and atlas.get(WS, "EcomSuite") is None


def test_atlas_detect_and_commands(tmp_path):
    from app import atlas
    assert atlas.detect("atlas scan C:\\Projects") == ("atlas", "scan", "C:\\Projects")
    assert atlas.detect("systems") == ("atlas", "list", "")
    assert atlas.detect("systems are cool today") is None
    d = mk(tmp_path / "proj1", {"package.json": "{}"})
    c = Ctx()
    atlas.register(WS, d)
    assert "proj1" in atlas.run(c, "list", "")
    assert "proj1" in atlas.run(c, "show", "proj1") and "bughunt" in atlas.run(c, "show", "proj1")
    assert "nai" in atlas.run(c, "show", "zzzz")


def test_prompt_wiring_in_agent_detect():
    from app import agent
    assert agent.detect("bughunt /a/b")[0] == "bughunt"
    assert agent.detect("import system https://github.com/o/r")[0] == "sysimport"
    assert agent.detect("atlas")[0] == "atlas"
    assert agent.detect("mistakes")[0] == "mistake_cmd"
