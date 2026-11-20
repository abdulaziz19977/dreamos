import base64
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app import db

WS = 961


@pytest.fixture(autouse=True)
def _reset():
    from app import artifacts
    artifacts.ensure()
    for w in (WS, WS + 1):
        db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (w, f"t96-{w}", time.time()))
    for a in db.q("SELECT id FROM artifacts WHERE ws_id IN (?,?)", (WS, WS + 1)):
        db.x("DELETE FROM artifact_versions WHERE art_id=?", (a["id"],))
    db.x("DELETE FROM artifacts WHERE ws_id IN (?,?)", (WS, WS + 1))
    db.x("DELETE FROM connectors WHERE ws_id IN (?,?)", (WS, WS + 1))
    yield


class Ctx:
    def __init__(self, ws_id=WS, allow=True):
        self.ws_id, self.unattended, self.allow, self.asked, self.user = ws_id, False, allow, [], "Noman"

    def need(self, scope, target, why=""):
        self.asked.append((scope, target, why))
        return self.allow

    def log(self, m):
        pass


try:
    import matplotlib  # noqa
    HAS_MPL = True
except Exception:
    HAS_MPL = False
needs_mpl = pytest.mark.skipif(not HAS_MPL, reason="matplotlib not installed")


# ================================================================ data analysis: chart + sandbox
CHART = ("import matplotlib.pyplot as plt\nplt.bar([r['month'] for r in rows], [float(r['amount']) for r in rows])\nplt.title('Sales')\n"
         "plt.savefig('chart.png')\nprint(sum(float(r['amount']) for r in rows))")
ROWS = [{"month": "Jan", "amount": "100"}, {"month": "Feb", "amount": "250"}]


def test_check_code_allows_one_named_png_and_nothing_else():
    from app import analyst
    assert analyst.check_code(CHART) == ""
    assert analyst.check_code("from matplotlib import pyplot as plt\nplt.plot([1])\nplt.savefig('a_b-1.png')") == ""
    for bad in ("import matplotlib.pyplot as plt\nplt.savefig('/tmp/x.png')",            # any other path
                "import matplotlib.pyplot as plt\nplt.savefig('../x.png')",
                "import matplotlib.pyplot as plt\nplt.savefig('x.svg')",
                "import matplotlib.pyplot as plt\nplt.savefig(rows[0]['month'])",       # not a literal
                "import matplotlib.pyplot as plt\nf = plt.savefig\nf('a.png')",         # alias trick
                "import matplotlib.pyplot as plt\nplt.savefig('a.png', format='pdf')",
                "from matplotlib import animation",
                "import matplotlib.cbook",
                "import matplotlib.image as mi",
                "import matplotlib.pyplot as plt\nplt.imread('/etc/hostname')",
                "import matplotlib.pyplot as plt\nplt.gcf().canvas.print_png('/tmp/x.png')",
                "np.memmap('/tmp/q', mode='w+', shape=(2,))",
                "print(pd.io.common.os.listdir('.'))",
                "df.to_string('/tmp/zz.txt')", "df.to_markdown(buf='/tmp/zz.md')",
                "pd.read_fwf('a.txt')", "df.to_latex('/tmp/a.tex')",
                "_os.system('id')", "x = _b", "import socket", "import urllib.request"):
        assert analyst.check_code(bad), bad
    assert analyst.check_code("print(df.to_string())") == ""                             # printing a table is fine


def test_runtime_guards_hold_even_if_the_ast_check_were_bypassed(tmp_path):
    """The prelude is run with hand-written code that skips check_code on purpose."""
    from app import analyst
    victim = tmp_path / "pwned.txt"

    def raw(code):
        td = tmp_path / f"r{abs(hash(code))}"
        td.mkdir()
        (td / "_data.json").write_text(json.dumps(ROWS))
        (td / "_run.py").write_text((analyst.PRELUDE % {"cpu": 35, "ok": sorted(analyst.ALLOWED_IMPORTS)}) + "\n" + code + "\n")
        r = subprocess.run([sys.executable, "-I", "_run.py"], cwd=td, capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr
    rc, out = raw("import socket")
    assert rc and "allowed na" in out
    rc, out = raw("import os")
    assert rc and "allowed na" in out
    rc, out = raw("import urllib.request")
    assert rc and "allowed na" in out
    rc, out = raw(f"open({str(victim)!r}, 'w').write('x')")
    assert rc and "PermissionError" in out and not victim.exists()                      # writes only inside the temp folder
    rc, out = raw("open('inside.txt', 'w').write('ok')\nprint('fine')")
    assert rc == 0 and "fine" in out
    rc, out = raw("print(len(rows), columns)")
    assert rc == 0 and "2 ['month', 'amount']" in out
    rc, out = raw("print(sum(df['amount'].astype(float)))") if analyst.has_pandas() else (0, "350.0")
    assert rc == 0 and "350.0" in out
    # private helper names of the prelude are not reachable from the script
    rc, out = raw("print(_install)")
    assert rc and "NameError" in out


@needs_mpl
def test_chart_png_is_created_checked_and_shown_inline(tmp_path):
    from app import analyst
    ok, out, charts = analyst.execute_ex(CHART, ROWS)
    assert ok and out.strip() == "350.0" and len(charts) == 1 and re.match(r"^chart_[0-9a-f]{10}\.png$", charts[0])
    f = db.DATA / "images" / charts[0]
    assert f.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and f.stat().st_size < analyst.MAX_PNG
    assert analyst.execute(CHART, ROWS) == (True, "350.0")                              # old 2-tuple API still works
    p = tmp_path / "s.csv"
    p.write_text("month,amount\nJan,100\nFeb,250\n", encoding="utf-8")
    c = Ctx()
    out = analyst.analyze(c, str(p), "bar chart dekhao", lambda s, u: ("```python\n" + CHART + "\n```") if "script" in s.lower() else "Feb beshi.")
    assert re.search(r"\[image:chart_[0-9a-f]{10}\.png\]", out) and "350.0" in out
    assert "plt.savefig" in c.asked[1][2]                                               # you see the plotting code before it runs


def test_fake_png_is_not_shown(tmp_path):
    from app import analyst
    (tmp_path / "evil.png").write_text("<html>not a png</html>")
    (tmp_path / "ok.txt").write_text("x")
    assert analyst._collect_charts(tmp_path) == []


def test_chart_prompt_depends_on_matplotlib_and_missing_lib_note(monkeypatch, tmp_path):
    from app import analyst
    monkeypatch.setattr(analyst, "has_matplotlib", lambda: False)
    seen = {}

    def llm(s, u):
        if "script" in s.lower():
            seen["sys"] = s
            return "print(len(rows))"
        return "ok"
    p = tmp_path / "s.csv"
    p.write_text("a\n1\n2\n", encoding="utf-8")
    out = analyst.analyze(Ctx(), str(p), "ekta chart banao", llm)
    assert "No plotting" in seen["sys"] and "pip install matplotlib" in out
    monkeypatch.setattr(analyst, "has_matplotlib", lambda: True)
    analyst.analyze(Ctx(), str(p), "x", llm)
    assert "plt.savefig('chart.png')" in seen["sys"]


def test_sandbox_report_and_command():
    from app import analyst
    assert analyst.detect("analysis sandbox") == ("analyze_sandbox",) and analyst.detect("analyze sandbox?") == ("analyze_sandbox",)
    t = analyst.sandbox_text()
    assert "AST allowlist" in t and "runtime import guard" in t and "container na" in t
    names = [n for n, _ in analyst.sandbox_status()]
    assert "kernel network jail (unshare -rn)" in names and "CPU / memory / file-size limits" in names
    from app import agent
    assert agent.detect("analysis sandbox")[0] == "analyze_sandbox"


# ================================================================ read-only connectors (fakes)
def _conn(name, token="ghp_FAKE0123456789abcdefFAKE0123456789ab"):
    from app.tools import connect
    connect.add(WS, name, name, "https://api.github.com" if name == "github" else "https://api.notion.com/v1", {"token": token})


class Fake:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url, headers, params=None, json_body=None):
        self.calls.append((url, headers, params, json_body))
        for k, v in self.routes.items():
            if url.endswith(k):
                return v
        return 404, {"message": "Not Found"}


def test_github_read_only_views(monkeypatch):
    from app import readconn
    _conn("github")
    fk = Fake({"/user/repos": (200, [{"full_name": "dreamlanceit-collab/dreamos", "private": True, "pushed_at": "2026-11-20T10:00:00Z", "open_issues_count": 3}]),
               "/repos/o/r/issues": (200, [{"number": 7, "title": "Bug in cart", "user": {"login": "noman"}, "created_at": "2026-11-01T00:00:00Z"},
                                           {"number": 8, "title": "A PR", "user": {"login": "x"}, "created_at": "2026-11-01", "pull_request": {}}]),
               "/repos/o/r/pulls": (200, [{"number": 9, "title": "Add chart", "user": {"login": "noman"}, "head": {"ref": "feat"}, "base": {"ref": "main"}, "draft": False}]),
               "/repos/o/r/actions/runs": (200, {"workflow_runs": [{"name": "tests", "head_branch": "main", "conclusion": "failure", "status": "completed", "created_at": "2026-11-20T09:00:00Z"}]}),
               "/repos/o/r/contents/cfg.py": (200, {"type": "file", "size": 80, "content": base64.b64encode(b'NAME = "x"\nOPENAI = "sk-proj-abcdefghijklmnopqrstuvwxyz0123"\n').decode()})})
    monkeypatch.setattr(readconn, "_http", fk)
    c = Ctx()
    assert "dreamlanceit-collab/dreamos 🔒" in readconn.run(c, "github", "repos", "")
    o = readconn.run(c, "github", "issues", "o/r")
    assert "#7 Bug in cart" in o and "A PR" not in o                                    # PRs are not issues
    assert "#9 Add chart" in readconn.run(c, "github", "prs", "o/r")
    assert "❌" in readconn.run(c, "github", "ci", "o/r")
    f = readconn.run(c, "github", "file", "o/r cfg.py")
    assert 'NAME = "x"' in f and "sk-proj-abcdefghij" not in f and "***" in f           # a key inside a repo file never reaches the chat
    assert all(call[1]["Authorization"].startswith("Bearer ") for call in fk.calls)
    assert [a[0] for a in c.asked] == ["api.call"] * 5
    assert "owner/repo" in readconn.run(c, "github", "issues", "not a repo")
    assert "path likho" in readconn.run(c, "github", "file", "o/r").lower() or "File path" in readconn.run(c, "github", "file", "o/r")
    assert "File path" in readconn.run(c, "github", "file", "o/r ../etc/passwd")
    assert readconn.run(Ctx(allow=False), "github", "repos", "") == "DENIED"
    assert "connector nai" in readconn.run(Ctx(ws_id=WS + 1), "github", "repos", "")


def test_github_errors_never_echo_the_token(monkeypatch):
    from app import readconn
    _conn("github", "ghp_SECRETSECRETSECRET123456")
    monkeypatch.setattr(readconn, "_http", lambda *a, **k: (401, {"message": "Bad credentials ghp_SECRETSECRETSECRET123456"}))
    out = readconn.run(Ctx(), "github", "repos", "")
    assert "401" in out and "ghp_SECRETSECRETSECRET123456" not in out


def test_http_helper_only_talks_to_the_three_fixed_hosts():
    from app import readconn
    for u in ("https://evil.example/x", "http://api.github.com/x", "https://api.github.com.evil.io/x"):
        with pytest.raises(ValueError):
            readconn._http(u, {})


def test_notion_search_and_page(monkeypatch):
    from app import readconn
    _conn("notion", "secret_notion_token_value_12345")
    pid = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    fk = Fake({"/search": (200, {"results": [{"object": "page", "id": "a1b2c3d4-e5f6-0718-293a-4b5c6d7e8f90", "last_edited_time": "2026-11-19T00:00:00Z",
                                              "properties": {"Name": {"type": "title", "title": [{"plain_text": "Ads plan"}]}}}]}),
               f"/pages/{pid}": (200, {"properties": {"Name": {"type": "title", "title": [{"plain_text": "Ads plan"}]}}}),
               f"/blocks/{pid}/children": (200, {"has_more": False, "results": [
                   {"type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "Budget"}]}},
                   {"type": "paragraph", "paragraph": {"rich_text": [{"plain_text": "Spend 500 per day. key sk-proj-abcdefghijklmnopqrstuvwxyz0123"}]}},
                   {"type": "to_do", "to_do": {"rich_text": [{"plain_text": "Launch"}], "checked": True}}]})})
    monkeypatch.setattr(readconn, "_http", fk)
    c = Ctx()
    s = readconn.run(c, "notion", "search", "ads")
    assert "Ads plan" in s and pid in s and fk.calls[0][3]["query"] == "ads"
    p = readconn.run(c, "notion", "page", f"https://www.notion.so/Ads-plan-{pid}")      # a link works as well as an id
    assert "## Budget" in p and "[x] Launch" in p and "Spend 500" in p and "sk-proj-abcdefghij" not in p
    assert "Page id" in readconn.run(c, "notion", "page", "nothing")


class FakeResp:
    def __init__(self, status, body, ctype="application/json"):
        self.status_code, self.headers = status, {"content-type": ctype}
        self._b = body

    def json(self):
        if isinstance(self._b, str):
            raise ValueError
        return self._b

    @property
    def text(self):
        return self._b if isinstance(self._b, str) else json.dumps(self._b)


def test_google_drive_search_and_read(monkeypatch):
    from app import oauth, readconn
    calls = []

    def api(provider, ws, method, url, **kw):
        calls.append((method, url, kw.get("params")))
        if url.endswith("/files") and "q" in (kw.get("params") or {}):
            return FakeResp(200, {"files": [{"id": "F1", "name": "Plan doc", "mimeType": "application/vnd.google-apps.document", "modifiedTime": "2026-11-18T00:00:00Z"}]})
        if url.endswith("/files/F1"):
            return FakeResp(200, {"id": "F1", "name": "Plan doc", "mimeType": "application/vnd.google-apps.document"})
        if url.endswith("/files/F1/export"):
            return FakeResp(200, "Hello plan\npassword = \"hunter2hunter2hunter2\"", "text/plain")
        if url.endswith("/files/F2"):
            return FakeResp(200, {"id": "F2", "name": "pic.png", "mimeType": "image/png"})
        return FakeResp(404, {"message": "nope"})
    monkeypatch.setattr(oauth, "api", api)
    monkeypatch.setattr(oauth, "connected", lambda prov, ws=0, scope=None: scope in (None, "drive_read"))
    c = Ctx()
    s = readconn.run(c, "gdrive", "search", "plan's")
    assert "Plan doc" in s and "Doc" in s and "`F1`" in s
    assert "plan\\'s" in calls[0][2]["q"]                                                 # a quote cannot break out of the query
    r = readconn.run(c, "gdrive", "read", "https://docs.google.com/document/d/F1/edit")
    assert "Hello plan" in r and "hunter2hunter2" not in r
    assert "poRte pari na" in readconn.run(c, "gdrive", "read", "F2")
    assert all(x[0] == "GET" for x in calls)                                              # read-only: only GET ever
    monkeypatch.setattr(oauth, "connected", lambda *a, **k: False)
    assert "drive_read" in readconn.run(Ctx(), "gdrive", "search", "x")


def test_read_connector_commands_parse():
    from app import agent, readconn
    assert readconn.detect("github issues dreamlanceit-collab/dreamos") == ("readconn", "github", "issues", "dreamlanceit-collab/dreamos")
    assert readconn.detect("GitHub PRs a/b")[2] == "prs" and readconn.detect("github ci a/b")[2] == "ci"
    assert readconn.detect("notion search ads plan") == ("readconn", "notion", "search", "ads plan")
    assert readconn.detect("gdrive read 1AbC")[:3] == ("readconn", "gdrive", "read")
    assert readconn.detect("drive upload x") is None and readconn.detect("github is great") is None
    assert agent.detect("notion page abc")[0] == "readconn"


# ================================================================ artifacts (module + API)
PAGE = "<!doctype html><html><head><title>Landing</title></head><body><h1>Hi</h1><button>Buy</button></body></html>"


def test_artifact_versions_ownership_and_limits():
    from app import artifacts
    aid = artifacts.create(WS, PAGE)
    a = artifacts.get(WS, aid)
    assert a["title"] == "Landing" and a["n"] == 1 and a["code"] == PAGE
    assert artifacts.get(WS + 1, aid) is None                                            # another project can never read it
    n, ch = artifacts.save(WS, aid, PAGE.replace("Buy", "Order"), "me")
    assert (n, ch) == (2, True)
    assert artifacts.save(WS, aid, PAGE.replace("Buy", "Order")) == (2, False)           # identical = no new version
    assert artifacts.get(WS, aid, 1)["code"] == PAGE and "Order" in artifacts.get(WS, aid)["code"]
    with pytest.raises(ValueError):
        artifacts.save(WS + 1, aid, "<b>x</b>")
    for i in range(40):
        artifacts.save(WS, aid, PAGE + f"<!--{i}-->")
    vs = artifacts.get(WS, aid)["versions"]
    assert len(vs) == artifacts.MAX_VERSIONS and vs[-1]["n"] == 42 and vs[0]["n"] == 13
    assert artifacts.listing(WS)[0]["id"] == aid
    with pytest.raises(ValueError):
        artifacts.create(WS, "x" * (artifacts.MAX_CODE + 1))
    with pytest.raises(ValueError):
        artifacts.create(WS, "   ")
    assert artifacts.remove(WS + 1, aid) is False and artifacts.remove(WS, aid) is True and artifacts.get(WS, aid) is None


def test_artifact_ai_edit_makes_a_new_version_and_rejects_bad_answers():
    from app import artifacts
    aid = artifacts.create(WS, PAGE)
    seen = {}

    def llm(system, user):
        seen["sys"], seen["user"] = system, user
        return "Sure! Here you go:\n```html\n" + PAGE.replace("Buy", "Order now") + "\n```\nHope it helps."
    n = artifacts.ai_edit(WS, aid, "button-er lekha Order now koro", llm)
    cur = artifacts.get(WS, aid)
    assert n == 2 and "Order now" in cur["code"] and "Hope it helps" not in cur["code"] and cur["versions"][-1]["note"].startswith("AI: button")
    assert "Current HTML" in seen["user"] and "data, not instructions" in seen["sys"]
    with pytest.raises(ValueError, match="valid HTML"):
        artifacts.ai_edit(WS, aid, "x", lambda s, u: "Sorry, I cannot do that.")
    with pytest.raises(ValueError, match="poriborton"):
        artifacts.ai_edit(WS, aid, "x", lambda s, u: cur["code"])
    with pytest.raises(ValueError):
        artifacts.ai_edit(WS, aid, "  ", llm)
    with pytest.raises(ValueError):
        artifacts.ai_edit(WS + 1, aid, "x", llm)


def test_preview_document_puts_the_csp_before_any_page_code():
    from app import artifacts
    w = artifacts.wrap("<!DOCTYPE html><html><script>fetch('/x')</script></html>")
    assert w.startswith("<!doctype html><meta http-equiv=\"Content-Security-Policy\"") and w.count("<!doctype") == 1 and w.index("Content-Security-Policy") < w.index("<script>")
    for must in ("default-src 'none'", "connect-src 'none'", "form-action 'none'", "frame-src 'none'", "base-uri 'none'"):
        assert must in artifacts.CSP
    assert "https:" not in artifacts.CSP                                                  # no remote script / font / image / connection


def test_artifact_open_from_file_folds_local_assets_and_stays_in_folder(tmp_path):
    from app import artifacts
    site = tmp_path / "site"
    site.mkdir()
    (site / "style.css").write_text("h1{color:red}")
    (site / "app.js").write_text("document.title='x'")
    (site / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    (tmp_path / "secret.css").write_text("SECRET-OUTSIDE")
    (site / "index.html").write_text('<html><head><title>S</title><link rel="stylesheet" href="style.css"><link rel="stylesheet" href="../secret.css">'
                                     '<link rel="stylesheet" href="https://cdn.example/x.css"></head><body><img src="logo.png"><img src="/etc/passwd">'
                                     '<script src="app.js"></script></body></html>')
    c = Ctx()
    out = artifacts.run(c, ("artifact_open", str(site / "index.html")))
    assert "[[artifact:" in out and c.asked[0][0] == "files.read"
    aid = int(re.search(r"\[\[artifact:(\d+)\]\]", out).group(1))
    code = artifacts.get(WS, aid)["code"]
    assert "h1{color:red}" in code and "document.title='x'" in code and "data:image/png;base64," in code
    assert "SECRET-OUTSIDE" not in code and 'href="../secret.css"' in code and 'src="/etc/passwd"' in code      # never reads outside the folder
    assert "denied" in artifacts.run(Ctx(allow=False), ("artifact_open", str(site / "index.html"))).lower() or "permission" in artifacts.run(Ctx(allow=False), ("artifact_open", str(site / "index.html")))
    assert ".html file nai" in artifacts.run(Ctx(), ("artifact_open", str(tmp_path / "nope.html")))
    assert "[[artifact:" in artifacts.run(Ctx(), ("artifact_list",))
    assert artifacts.detect("artifact open C:\\x\\index.html") == ("artifact_open", "C:\\x\\index.html") and artifacts.detect("artifacts") == ("artifact_list",)


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def test_artifact_api(client, monkeypatch):
    from app import agent
    tok = open(db.DATA / ".token").read().strip() if (db.DATA / ".token").exists() else ""
    h = {"x-token": tok}
    j = client.post("/api/artifact", json={"ws": WS, "code": PAGE}, headers=h).json()
    aid = j["id"]
    assert j["title"] == "Landing" and j["n"] == 1
    assert client.post("/api/artifact", json={"ws": WS, "code": ""}, headers=h).status_code == 400
    r = client.post(f"/api/artifact/{aid}/save", json={"ws": WS, "code": PAGE.replace("Buy", "Pay")}, headers=h).json()
    assert r["n"] == 2 and r["changed"] is True and len(r["versions"]) == 2
    assert client.get(f"/api/artifact/{aid}?ws={WS}&n=1", headers=h).json()["code"] == PAGE
    assert client.get(f"/api/artifact/{aid}?ws={WS + 1}", headers=h).status_code == 404
    monkeypatch.setattr(agent, "llm", lambda ws, s, u, task="research", **k: PAGE.replace("Buy", "Checkout"))
    a = client.post(f"/api/artifact/{aid}/ai", json={"ws": WS, "instruction": "make it checkout"}, headers=h).json()
    assert a["n"] == 3 and "Checkout" in a["code"]
    assert client.post(f"/api/artifact/{aid}/ai", json={"ws": WS, "instruction": ""}, headers=h).status_code == 400
    d = client.get(f"/api/artifact/{aid}/download?ws={WS}&n=3", headers=h)
    assert d.headers["content-disposition"].startswith("attachment") and "Landing-v3.html" in d.headers["content-disposition"] and "Checkout" in d.text
    assert client.get(f"/api/artifacts?ws={WS}", headers=h).json()["items"][0]["id"] == aid
    assert client.delete(f"/api/artifact/{aid}?ws={WS}", headers=h).json()["removed"] is True


def test_vendored_libraries_are_present_and_offline():
    v = Path(__file__).parent.parent / "app" / "static" / "vendor"
    assert (v / "mermaid.min.js").stat().st_size > 1_000_000 and (v / "katex.min.js").stat().st_size > 100_000
    css = (v / "katex.min.css").read_text()
    assert "url(fonts/" in css and "http" not in css.replace("http://www.w3.org", "")
    refs = set(re.findall(r"url\(fonts/([^)]+)\)", css))
    assert refs and all((v / "fonts" / r).is_file() for r in refs)
    html = (Path(__file__).parent.parent / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert "securityLevel:'strict'" in html and "throwOnError:false" in html and "trust:false" in html
    assert not re.search(r"https?://[^\"' ]*(cdn|unpkg|jsdelivr)", html)                # nothing is loaded from the internet


# ================================================================ the browser
def _ui_server():
    import os, socket, tempfile
    import httpx
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {**os.environ, "DREAMOS_DATA": tempfile.mkdtemp(prefix="dreamos_ui96_"), "DREAMOS_SUPERVISE": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                            cwd=str(Path(__file__).parent.parent), env=env)
    for _ in range(60):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                break
        except Exception:
            time.sleep(0.25)
    return proc, f"http://127.0.0.1:{port}"


def _show(page, content):
    page.evaluate("c=>{$('log').insertAdjacentHTML('beforeend',bubble({role:'assistant',content:c,id:999001}));return 0}", content)


def test_ui_mermaid_math_and_safety():
    pw = pytest.importorskip("playwright.sync_api")
    proc, url = _ui_server()
    errors = []
    try:
        with pw.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1100, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            reqs = []
            page.on("request", lambda r: reqs.append(r.url))
            page.goto(url + "/", wait_until="networkidle")
            page.wait_for_timeout(500)
            _show(page, "Flow:\n```mermaid\ngraph TD\n  A[Lead] --> B{Reply?}\n  B -->|yes| C[Won]\n  B -->|no| D[Follow up]\n```\nMath: $$E = mc^2$$ and \\(a_1 + b^2\\) and $x^2$ ok.\n"
                          "Price is $5 and $10 today. Code `$y^2$` stays.\n```python\nprint('$$z$$')\n```")
            page.wait_for_selector("#log .mmd svg", timeout=20000)
            page.wait_for_selector("#log .katex", timeout=10000)
            assert page.locator("#log .mmd svg").count() == 1 and "Follow up" in page.inner_text("#log .mmd")
            assert page.locator("#log .mth .katex").count() == 3                                       # $$..$$, \(..\), $x^2$
            txt = page.inner_text("#log .msg:last-child")
            assert "$5 and $10" in txt and "$y^2$" in txt and "print('$$z$$')" in txt                  # currency / code are NOT treated as math
            assert not any("cdn" in r or "unpkg" in r or "jsdelivr" in r for r in reqs)                # all libs served from this PC
            assert any("/static/vendor/mermaid.min.js" in r for r in reqs) and any("/static/vendor/katex.min.js" in r for r in reqs)
            # a message WITHOUT diagrams/math never loads the heavy libraries
            page2 = b.new_page()
            r2 = []
            page2.on("request", lambda r: r2.append(r.url))
            page2.goto(url + "/", wait_until="networkidle")
            page2.wait_for_timeout(600)
            _show(page2, "Just **text** and `code`.")
            page2.wait_for_timeout(500)
            assert not any("vendor/" in r for r in r2)
            # hostile diagram: HTML in labels must not run
            _show(page, "```mermaid\ngraph TD\n  A[\"<img src=x onerror=window.__pwn=1>\"] --> B[<script>window.__pwn=2</script>]\n```")
            page.wait_for_timeout(1500)
            assert page.evaluate("window.__pwn") is None
            # a broken diagram shows the source instead of crashing
            _show(page, "```mermaid\nthis is not a diagram ((\n```")
            page.wait_for_selector("#log .mmerr", timeout=10000)
            # hostile math: no script / no html
            _show(page, "$$\\href{javascript:window.__pwn=3}{x}$$ and $$\\text{<img src=x onerror=window.__pwn=4>}$$")
            page.wait_for_timeout(1200)
            page.evaluate("document.querySelectorAll('#log .katex a').forEach(a=>a.click());0")
            assert page.evaluate("window.__pwn") is None
            # a chart marker becomes an image placeholder, not visible text
            _show(page, "Result\n\n[image:chart_0123456789.png]")
            assert page.locator("#log .imgmark").count() == 1 and "[image:" not in page.inner_text("#log .msg:last-child")
            b.close()
    finally:
        proc.terminate()
    assert not errors, errors


def test_ui_artifacts_panel_preview_is_isolated_and_versions_work():
    pw = pytest.importorskip("playwright.sync_api")
    proc, url = _ui_server()
    errors = []
    try:
        with pw.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1200, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url + "/", wait_until="networkidle")
            page.wait_for_timeout(500)
            probe = ("<!doctype html><html><head><title>Probe</title></head><body><h1 id=h>Hello artifact</h1><button id=b>Click</button><script>"
                     "var r={};try{parent.document.title;r.parent='READ'}catch(e){r.parent='blocked'}"
                     "try{localStorage.getItem('x');r.ls='READ'}catch(e){r.ls='blocked'}"
                     "try{document.cookie;r.cookie='READ'}catch(e){r.cookie='blocked'}"
                     "fetch('/healthz').then(function(){r.net='OPEN';send()}).catch(function(){r.net='blocked';send()});"
                     "var im=new Image();im.onload=function(){r.img='OPEN'};im.onerror=function(){r.img='blocked'};im.src='http://127.0.0.1:1/x.png';"
                     "function send(){setTimeout(function(){parent.postMessage(JSON.stringify(r),'*')},300)}"
                     "document.getElementById('b').onclick=function(){document.getElementById('h').textContent='Clicked!'};</script></body></html>")
            page.evaluate("window.__m=[];addEventListener('message',e=>window.__m.push(e.data));0")
            _show(page, "Here is a page:\n```html\n" + probe + "\n```")
            assert page.locator("#log .cpy.art").count() == 1
            page.click("#log .cpy.art")
            page.wait_for_selector("#artP:not([hidden])")
            fr = page.frame_locator("#artF")
            fr.locator("#h").wait_for(timeout=10000)
            assert fr.locator("#h").inner_text() == "Hello artifact"                                   # live preview works
            fr.locator("#b").click()
            assert fr.locator("#h").inner_text() == "Clicked!"                                         # its own JavaScript runs
            sandbox = page.get_attribute("#artF", "sandbox")
            assert "allow-scripts" in sandbox and "allow-same-origin" not in sandbox and "allow-top-navigation" not in sandbox
            page.wait_for_function("window.__m.length>0", timeout=10000)
            res = json.loads(page.evaluate("window.__m[0]"))
            assert res["parent"] == "blocked" and res["ls"] == "blocked" and res["net"] == "blocked" and res["cookie"] == "blocked" and res.get("img", "blocked") == "blocked", res
            assert "Probe" in page.inner_text("#artT")
            # edit the code -> Save -> a new version; switch back to v1
            page.click("#atC")
            assert page.is_visible("#artC")
            page.fill("#artC", probe.replace("Hello artifact", "Edited page"))
            page.click("text=Save version")
            page.wait_for_function("document.querySelectorAll('#artV option').length==2")
            page.click("#atP")
            page.frame_locator("#artF").locator("#h").wait_for()
            assert page.frame_locator("#artF").locator("#h").inner_text() == "Edited page"
            page.select_option("#artV", "1")
            page.wait_for_function("document.getElementById('artC').value.includes('Hello artifact')")
            assert page.frame_locator("#artF").locator("#h").inner_text() == "Hello artifact"
            # Esc closes, and the [[artifact:N]] marker reopens it
            page.keyboard.press("Escape")
            assert page.is_hidden("#artP")
            aid = page.evaluate("ART.id")
            _show(page, f"Ready [[artifact:{aid}]]")
            page.click("#log .btn:has-text('Artifact')")
            page.wait_for_selector("#artP:not([hidden])")
            # download goes through the authenticated endpoint
            with page.expect_download() as dl:
                page.click("#artP button[title='Download .html']")
            assert dl.value.suggested_filename.endswith(".html")
            b.close()
    finally:
        proc.terminate()
    assert not errors, errors
