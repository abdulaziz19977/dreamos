import json
import time

from app import baseline, db, plugintest, siteguard, wpagent, wpbulk


class Ctx:
    def __init__(self, allow=True):
        self.ws_id, self.unattended, self.allow, self.asked, self.logs = 0, False, allow, [], []

    def need(self, scope, target, why=""):
        self.asked.append((scope, target))
        return self.allow

    def log(self, m):
        self.logs.append(m)


def _reset():
    db.set_setting("siteguard_sites", "[]")
    db.set_setting("wp_sites", "[]")
    db.set_setting("plugintest_sites", "")


# ---------------------------------------------------------------- baseline
def test_compare_and_grade():
    old = {"/w/a.php": ["1", 1], "/w/b.php": ["2", 1], "/w/c.php": ["3", 1]}
    new = {"/w/a.php": ["1", 1], "/w/b.php": ["X", 1], "/w/d.php": ["4", 1]}
    d = baseline.compare(old, new)
    assert d == {"added": ["/w/d.php"], "modified": ["/w/b.php"], "removed": ["/w/c.php"]}
    assert baseline.grade("/h/public_html/wp-content/uploads/2024/x.php", "added")[0] == "critical"
    assert baseline.grade("/h/public_html/wp-content/mu-plugins/x.php", "added")[0] == "high"
    assert baseline.grade("/h/public_html/wp-config.php", "modified")[0] == "high"
    assert baseline.grade("/h/public_html/wp-includes/load.php", "modified")[0] == "high"
    assert baseline.grade("/h/public_html/wp-content/plugins/foo/a.php", "modified")[0] == "low"
    assert baseline.grade("/h/public_html/wp-content/plugins/foo/a.php", "added")[0] == "medium"


def test_analyse_groups_updates_but_keeps_dangerous():
    base = "/h/public_html/wp-content/plugins/big/"
    diff = {"added": [], "modified": [base + f"f{i}.php" for i in range(20)], "removed": []}
    diff["added"].append("/h/public_html/wp-content/uploads/shell.php")
    fs = baseline.analyse(diff)
    assert fs[0]["severity"] == "critical"
    assert any(f["kind"] == "update" and f["path"] == "plugins/big" for f in fs)
    assert sum(1 for f in fs if f["path"].startswith(base)) == 0        # not 20 separate lines


def test_analyse_core_flood_is_one_line():
    diff = {"added": [], "modified": [f"/h/public_html/wp-includes/f{i}.php" for i in range(40)], "removed": []}
    fs = baseline.analyse(diff)
    assert len(fs) == 1 and fs[0]["kind"] == "update"


def test_baseline_roundtrip_on_local_folder(tmp_path):
    _reset()
    site = tmp_path / "site"
    (site / "wp-content" / "uploads").mkdir(parents=True)
    (site / "wp-content" / "plugins" / "p").mkdir(parents=True)
    (site / "index.php").write_text("<?php echo 1;")
    (site / "wp-content" / "plugins" / "p" / "p.php").write_text("<?php // p")
    (site / "wp-content" / "uploads" / "pic.jpg").write_text("not code")
    c = Ctx()
    out = baseline.create(c, str(site))
    assert "Baseline holo" in out and "2 ta" in out
    assert ("site.scan", "local-site") in c.asked
    assert "kono file bodlayni" in baseline.check(c, str(site))
    (site / "wp-content" / "uploads" / "evil.php").write_text("<?php eval($_POST[1]);")
    (site / "index.php").write_text("<?php echo 2;")
    out = baseline.check(c, str(site))
    assert "evil.php" in out and "critical" not in out and "🔴" in out
    assert "index.php" in out
    assert "notun kore holo" in baseline.accept(c, str(site))
    assert "kono file bodlayni" in baseline.check(c, str(site))


def test_baseline_denied_and_missing():
    _reset()
    assert baseline.create(Ctx(allow=False), "/tmp") == "DENIED"
    assert "naame site/folder nai" in baseline.check(Ctx(), "no-such-site-xyz")
    assert baseline.detect("baseline create shopnow") == ("baseline_create", "shopnow")
    assert baseline.detect("baseline check all") == ("baseline_check", "all")
    assert baseline.detect("baseline foo") is None


class HashT:
    """Fake remote: hash_tree returns whatever the test sets."""
    def __init__(self):
        self.files = {}

    def hash_tree(self, roots):
        return {"files": dict(self.files), "n": len(self.files), "truncated": False}

    def home(self):
        return "/home/u/public_html"

    def sh(self, script, timeout=300):
        return 0, ""


def test_baseline_with_fake_ssh_site(monkeypatch):
    _reset()
    siteguard.add_site("shopnow", "u@example.com", "https://shopnow.test")
    t = HashT()
    t.files = {"/home/u/public_html/index.php": ["a", 1]}
    monkeypatch.setattr(siteguard, "transport", lambda s: t)
    c = Ctx()
    assert "Baseline holo" in baseline.create(c, "shopnow")
    t.files["/home/u/public_html/wp-content/uploads/x.php"] = ["b", 1]
    out = baseline.check(c, "shopnow")
    assert "uploads" in out and "siteguard scan" in out
    assert "shopnow" in baseline.check(c, "all")


# ---------------------------------------------------------------- plugin test
def _plugin(tmp_path, body="", ver="1.0.0", header_ver="1.0.0"):
    p = tmp_path / "my-plug"
    p.mkdir()
    (p / "my-plug.php").write_text(f"<?php\n/*\nPlugin Name: My Plug\nVersion: {header_ver}\nText Domain: my-plug\n*/\ndefined('ABSPATH') || exit;\n" + body)
    (p / "readme.txt").write_text(f"=== My Plug ===\nStable tag: {ver}\n")
    return p


def test_static_clean_plugin(tmp_path):
    p = _plugin(tmp_path)
    fs, info = plugintest.static_check(str(p))
    assert not [f for f in fs if f["severity"] in ("critical", "high")]
    assert info["kind"] == "plugin"


def test_static_flags_bad_code(tmp_path):
    p = _plugin(tmp_path, "var_dump($x);\n$r = eval($_POST['c']);\necho $_GET['q'];\n", ver="2.0.0")
    fs, _ = plugintest.static_check(str(p))
    msgs = " ".join(f["msg"] for f in fs)
    assert any(f["severity"] in ("critical", "high") for f in fs)
    assert "eval" in msgs
    assert "var_dump" in msgs


def test_static_no_main_file(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    (d / "x.php").write_text("<?php\n")
    fs, info = plugintest.static_check(str(d))
    assert fs and fs[0]["severity"] == "critical"


def test_plugintest_detect():
    assert plugintest.detect("plugintest site add testsite") == ("plugintest_site", "add", "testsite")
    assert plugintest.detect("plugin test /x/y on testsite") == ("plugintest_live", "/x/y", "testsite", False)
    assert plugintest.detect("plugin test /x/y on testsite --keep") == ("plugintest_live", "/x/y", "testsite", True)
    assert plugintest.detect("plugin test /x/y") == ("plugintest", "/x/y")


def test_live_refuses_non_test_site(tmp_path):
    _reset()
    siteguard.add_site("shopnow", "u@example.com", "https://shopnow.test")
    p = _plugin(tmp_path)
    c = Ctx()
    out = plugintest.live_test(c, str(p), "shopnow")
    assert "TEST site" in out and not c.asked


def test_live_pass_and_fail(tmp_path, monkeypatch):
    _reset()
    siteguard.add_site("staging1", "u@example.com", "https://staging.test")
    assert "TEST site" in plugintest.site_add("staging1")
    p = _plugin(tmp_path)

    class T:
        def __init__(self, out):
            self.out, self.puts = out, []

        def home(self):
            return "/home/u/public_html"

        def put(self, a, b):
            self.puts.append((a, b))

        def sh(self, script, timeout=300):
            if "wp-config.php" in script and "find" in script:
                return 0, "/home/u/public_html/wp-config.php\n"
            return 0, self.out

    good = ("==PRE\n==INSTALL\nSuccess: Plugin installed.\nrc=0\n==HTTP home\n200 0.4\n==HTTP login\n200 0.2\n==HTTP admin\n302 0.2\n==HTTP rest\n200 0.1\n"
            "==ACTIVE\nmy-plug\n==LOG1\n==DEACT\nPlugin deactivated.\n==END\n")
    t = T(good)
    c = Ctx()
    out = plugintest.live_test(c, str(p), "staging1", t=t)
    assert "PASS" in out and ("deploy.staging", "staging1") in c.asked and t.puts
    bad = good.replace("==HTTP home\n200 0.4", "==HTTP home\n500 0.4\nFatal error: Call to undefined function x()").replace("==LOG1\n", "==LOG1\nPHP Fatal error: boom\n")
    out = plugintest.live_test(Ctx(), str(p), "staging1", t=T(bad))
    assert "FAIL" in out and "Fatal" in out
    out = plugintest.live_test(Ctx(), str(p), "staging1", t=T("==ERR no-wpcli\n"))
    assert "FAIL" in out and "WP-CLI" in out


def test_live_denied(tmp_path):
    _reset()
    siteguard.add_site("staging1", "u@example.com", "https://staging.test")
    plugintest.site_add("staging1")
    assert plugintest.live_test(Ctx(allow=False), str(_plugin(tmp_path)), "staging1") == "DENIED"


def test_test_site_list_add_remove():
    _reset()
    assert "nei" in plugintest.site_cmd("list")
    assert "Site Guard-e nei" in plugintest.site_add("ghost")
    siteguard.add_site("s2", "u@example.com", "")
    plugintest.site_add("s2")
    assert "s2" in plugintest.site_cmd("list")
    plugintest.site_remove("s2")
    assert "nei" in plugintest.site_cmd("list")


# ---------------------------------------------------------------- fleet
def test_fleet_detect():
    assert wpbulk.detect("fleet") == ("fleet_health",)
    assert wpbulk.detect("fleet health") == ("fleet_health",)
    assert wpbulk.detect("fleet updates") == ("fleet_updates", "")
    assert wpbulk.detect("fleet updates shopnow") == ("fleet_updates", "shopnow")
    assert wpbulk.detect("fleet update shopnow") == ("fleet_update", "shopnow", "plugins")
    assert wpbulk.detect("fleet update shopnow themes") == ("fleet_update", "shopnow", "themes")
    assert wpbulk.detect("fleet something else here") is None


def test_parse_updates():
    out = ("==VERSION\n6.5.2\n==CORE\n6.6,minor\n==PLUGINS\nwoocommerce,8.0.0,8.1.0\nakismet,5.0,5.1\n==THEMES\n==END\n")
    u = wpbulk.parse_updates(out)
    assert u["version"] == "6.5.2" and len(u["plugins"]) == 2 and u["core"][0][0] == "6.6" and u["themes"] == []
    assert "WP-CLI" in wpbulk.parse_updates("==ERR no-wpcli\n")["error"]
    assert "up-to-date" in wpbulk._upd_line({"version": "6", "core": [], "plugins": [], "themes": []})


class FleetT:
    def __init__(self, updates="", page_ok=True):
        self.calls = []
        self.updates = updates

    def home(self):
        return "/home/u/public_html"

    def sh(self, script, timeout=300):
        self.calls.append(script)
        if "find" in script and "wp-config.php" in script:
            return 0, "/home/u/public_html/wp-config.php\n"
        return 0, self.updates


UPD = "==VERSION\n6.5\n==CORE\n==PLUGINS\nwoo,1.0,1.1\n==THEMES\n==END\n"


def test_health_reports_status_and_updates():
    _reset()
    siteguard.add_site("shopnow", "u@example.com", "https://shopnow.test")
    wpagent.add_site = getattr(wpagent, "add_site", None)
    db.set_setting("wp_sites", json.dumps([{"name": "blog", "url": "https://blog.test", "user": "n"}]))
    pages = {"https://shopnow.test": (200, 300, "ok"), "https://blog.test": (503, 100, "Fatal error: x")}

    def fetch(u):
        return pages[u]
    t = FleetT(UPD)
    out = wpbulk.health(Ctx(), fetch=fetch, ssl_fn=lambda h: 10 if "blog" in h else 60, t_for=lambda s: t)
    assert "shopnow" in out and "🟢" in out and "1 plugin" in out
    assert "blog" in out and "🔴" in out and "Fatal" in out and "SSL 10" in out


def test_health_no_sites():
    _reset()
    assert "Kono WordPress site nei" in wpbulk.health(Ctx())


def test_update_site_success_and_rollback():
    _reset()
    siteguard.add_site("shopnow", "u@example.com", "https://shopnow.test")
    upd_out = "==DB\nSuccess: Exported\nrc=0\n==BEFORE\nwoo,1.0,1.1\nakismet,5.0,5.1\n==UPDATE\nSuccess\nrc=0\n==END\n"
    state = {"n": 0}

    class T(FleetT):
        def sh(self, script, timeout=300):
            self.calls.append(script)
            if "find" in script and "wp-config.php" in script:
                return 0, "/home/u/public_html/wp-config.php\n"
            if "==RB" in script:
                return 0, "==RB woo\nrc=0\n==RB akismet\nrc=0\n==END\n"
            return 0, upd_out
    # success path
    t = T()
    c = Ctx()
    out = wpbulk.update_site(c, "shopnow", "plugins", t=t, fetch=lambda u: (200, 100, "fine"))
    assert "2 ta plugin update holo" in out and "thik ache" in out
    assert ("deploy.production", "shopnow") in c.asked
    assert any("db export" in s for s in t.calls)
    # broken after update -> rollback
    seq = iter([(200, 100, "ok"), (500, 100, "Fatal error: x"), (200, 100, "ok")])
    t = T()
    out = wpbulk.update_site(Ctx(), "shopnow", "plugins", t=t, fetch=lambda u: next(seq))
    assert "bhenge" in out and "2/2" in out and "Site abar thik" in out
    assert any("--version=1.0" in s for s in t.calls) and any("--version=5.0" in s for s in t.calls)


def test_update_refuses_when_db_export_fails_or_site_already_broken():
    _reset()
    siteguard.add_site("shopnow", "u@example.com", "https://shopnow.test")

    class T(FleetT):
        def sh(self, script, timeout=300):
            if "find" in script and "wp-config.php" in script:
                return 0, "/home/u/public_html/wp-config.php\n"
            return 0, "==DB\nError: cannot write\nrc=1\n==BEFORE\n==UPDATE\n==END\n"
    out = wpbulk.update_site(Ctx(), "shopnow", "plugins", t=T(), fetch=lambda u: (200, 1, "ok"))
    assert "Database export hoy ni" in out
    out = wpbulk.update_site(Ctx(), "shopnow", "plugins", t=T(), fetch=lambda u: (500, 1, "x"))
    assert "age-i site thik na" in out
    assert wpbulk.update_site(Ctx(allow=False), "shopnow") == "DENIED"
    assert "SSH-jukto site nei" in wpbulk.update_site(Ctx(), "ghost")


def test_rollback_script_rejects_weird_names():
    s = wpbulk.rollback_script("/r", "plugins", [("ok-plug", "1.2.3", "2"), ("bad;rm -rf", "1", "2"), ("x", "1;ls", "2")])
    assert "ok-plug" in s and "rm -rf" not in s and "1;ls" not in s
