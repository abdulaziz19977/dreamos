"""Deeper agent tools: dependency parsing + OSV scan, security headers, PageSpeed, lint — all read-only, all fail gracefully offline."""
import json
import pytest
from app import agentskills as K


def test_parse_deps(tmp_path):
    (tmp_path / "requirements.txt").write_text("django==2.2.0\nrequests==2.19.0\n# comment\nflask\n")
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"left-pad": "^1.0.0"}, "devDependencies": {"jest": "29.0.0"}}))
    (tmp_path / "composer.json").write_text(json.dumps({"require": {"monolog/monolog": "^2.0", "php": ">=8.0"}}))
    deps = K.parse_deps(str(tmp_path))
    assert ("PyPI", "django", "2.2.0") in deps and ("PyPI", "requests", "2.19.0") in deps
    assert ("npm", "left-pad", "1.0.0") in deps and ("npm", "jest", "29.0.0") in deps
    assert ("Packagist", "monolog/monolog", "2.0") in deps
    assert all(name != "php" for _, name, _ in deps)      # php platform req skipped


def test_dep_scan_empty_and_offline(tmp_path, monkeypatch):
    assert "pelam na" in K.dep_scan(str(tmp_path))
    (tmp_path / "requirements.txt").write_text("django==2.2.0\n")
    class Boom:
        def post(self, *a, **k): raise OSError("blocked")
    monkeypatch.setattr(K, "_http", lambda: Boom())
    out = K.dep_scan(str(tmp_path))
    assert "connect kora gelo na" in out and "1 ta dependency" in out


def test_dep_scan_reports_vulns(tmp_path, monkeypatch):
    (tmp_path / "requirements.txt").write_text("django==2.2.0\nsafe==1.0\n")
    class R:
        def json(self): return {"results": [{"vulns": [{"id": "GHSA-xxxx"}, {"id": "CVE-2019-1"}]}, {}]}
    monkeypatch.setattr(K, "_http", lambda: type("H", (), {"post": staticmethod(lambda *a, **k: R())})())
    out = K.dep_scan(str(tmp_path))
    assert out.startswith("🔴") and "django" in out and "GHSA-xxxx" in out and "safe" not in out.split("[[details]]")[0]


def test_dep_scan_clean(tmp_path, monkeypatch):
    (tmp_path / "requirements.txt").write_text("django==4.2.0\n")
    monkeypatch.setattr(K, "_http", lambda: type("H", (), {"post": staticmethod(lambda *a, **k: type("R", (), {"json": lambda s: {"results": [{}]}})())})())
    assert K.dep_scan(str(tmp_path)).startswith("✅")


def test_security_headers(monkeypatch):
    class Resp:
        url = "https://x.com"; status_code = 200
        headers = {"X-Frame-Options": "DENY", "Server": "nginx/1.1", "X-Powered-By": "PHP/8"}
    monkeypatch.setattr(K, "_http", lambda: type("H", (), {"get": staticmethod(lambda *a, **k: Resp())})())
    out = K.security_headers("x.com")
    assert "content-security-policy" in out and "x-frame-options" in out.lower()
    assert "X-Powered-By" in out and "Server header" in out               # info leaks flagged
    # all present → clean
    class Resp2(Resp):
        headers = {k: "v" for k in K._SEC_HEADERS}
    monkeypatch.setattr(K, "_http", lambda: type("H", (), {"get": staticmethod(lambda *a, **k: Resp2())})())
    assert K.security_headers("https://x.com").startswith("✅")


def test_security_headers_offline(monkeypatch):
    monkeypatch.setattr(K, "_http", lambda: type("H", (), {"get": staticmethod(lambda *a, **k: (_ for _ in ()).throw(OSError("no")))})())
    assert "kholte parlam na" in K.security_headers("x.com")


def test_pagespeed(monkeypatch):
    data = {"lighthouseResult": {"categories": {"performance": {"score": 0.45}},
            "audits": {"largest-contentful-paint": {"displayValue": "3.1 s"}, "cumulative-layout-shift": {"displayValue": "0.02"},
                       "total-blocking-time": {"displayValue": "500 ms"}, "speed-index": {"displayValue": "4 s"}, "first-contentful-paint": {"displayValue": "2 s"},
                       "unused-css": {"title": "Reduce unused CSS", "score": 0.3, "details": {"type": "opportunity"}}}}}
    monkeypatch.setattr(K, "_http", lambda: type("H", (), {"get": staticmethod(lambda *a, **k: type("R", (), {"json": lambda s: data})())})())
    out = K.pagespeed("x.com")
    assert "45/100" in out and "LCP 3.1 s" in out and "Reduce unused CSS" in out and out[0] == "🔴"


def test_pagespeed_offline(monkeypatch):
    monkeypatch.setattr(K, "_http", lambda: type("H", (), {"get": staticmethod(lambda *a, **k: (_ for _ in ()).throw(OSError("x")))})())
    assert "connect kora gelo na" in K.pagespeed("x.com")


def test_lint_runs_ruff_when_present(tmp_path):
    import shutil
    if not shutil.which("ruff"):
        pytest.skip("ruff not installed")
    (tmp_path / "a.py").write_text("import os\nx=1\n")
    out = K.lint(str(tmp_path))
    assert "ruff" in out and "[[details]]" in out


def test_lint_no_linter(tmp_path, monkeypatch):
    monkeypatch.setattr(K.shutil, "which", lambda n: None)
    (tmp_path / "a.py").write_text("x=1\n")
    assert "linter pelam na" in K.lint(str(tmp_path))


def test_deep_tools_registered(tmp_path):
    from app import agenttools, agentcore

    class C:
        ws_id = 1
        def need(self, *a): return True
    T = agenttools.registry(agentcore.Job(C(), "x", str(tmp_path)))
    for n in ("dep_scan", "security_headers", "pagespeed", "lint"):
        assert n in T, n
