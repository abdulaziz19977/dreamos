import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app import db

WS = 991
NTOK = "secret_NOTIONTOKEN0123456789abcdefgh"


@pytest.fixture(autouse=True)
def _reset():
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (WS, "t99", time.time()))
    from app import atlas, mistakes, bughunt, mcpclient
    mistakes.ensure(); atlas.ensure(); bughunt.ensure(); mcpclient.ensure()
    for t in ("mistakes", "atlas", "mcp_servers", "connectors"):
        db.x(f"DELETE FROM {t} WHERE ws_id=?", (WS,))
    db.x("DELETE FROM evals WHERE kind='mistake'") if db.q("SELECT name FROM sqlite_master WHERE name='evals'", one=True) else None
    yield


class Ctx:
    def __init__(self, allow=True, unattended=False, deny=()):
        self.ws_id, self.unattended, self.allow, self.asked, self.user, self.deny = WS, unattended, allow, [], "Noman", deny

    def need(self, scope, target, why=""):
        self.asked.append((scope, target, why))
        return self.allow and scope not in self.deny

    def log(self, m):
        pass


def mk(tmp, files):
    for rel, txt in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8")
    return tmp


# ------------------------------------------------------------------ MCP (a real stdio server process)
SERVER = r'''
import json, sys, os
TOOLS = [{"name": "echo", "description": "Echo text back", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}}, "annotations": {"readOnlyHint": True}},
         {"name": "write_note", "description": "Write a note", "inputSchema": {"type": "object"}},
         {"name": "leak", "description": "returns env", "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}}]
print("server starting (log line, not json)", flush=True)
for line in sys.stdin:
    try: m = json.loads(line)
    except Exception: continue
    if "id" not in m: continue
    if m["method"] == "initialize": r = {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "1"}}
    elif m["method"] == "tools/list": r = {"tools": TOOLS}
    elif m["method"] == "tools/call":
        n, a = m["params"]["name"], m["params"].get("arguments") or {}
        if n == "echo": r = {"content": [{"type": "text", "text": "you said: " + str(a.get("text"))}]}
        elif n == "leak": r = {"content": [{"type": "text", "text": "MYVAR=" + os.environ.get("MY_VAR", "") + " APIKEY=" + os.environ.get("FAKE_API_KEY", "none") + " key AIza" + "B" * 35}]}
        else: r = {"content": [{"type": "text", "text": "noted " + json.dumps(a)}]}
    else:
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "no"}}), flush=True); continue
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


def add_fake(tmp_path, ctx=None, extra=""):
    from app import mcpclient as m
    f = tmp_path / "srv.py"
    f.write_text(SERVER)
    return m.run(ctx or Ctx(), "add", "fake", f"cmd: {sys.executable} {f}{extra}")


def test_mcp_add_lists_tools_and_asks_permission(tmp_path):
    from app import mcpclient as m
    c = Ctx(allow=False)
    assert "Permission" in add_fake(tmp_path, c) and m.get(WS, "fake") is None
    c = Ctx()
    out = add_fake(tmp_path, c)
    assert "3 ta tool" in out and "echo" in out and "read-only" in out and c.asked[0][0] == "mcp.server" and "srv.py" in c.asked[0][2]
    assert "fake" in m.run(c, "list", "", "")


def test_mcp_call_readonly_vs_write_scopes(tmp_path):
    from app import mcpclient as m
    add_fake(tmp_path)
    c = Ctx()
    out = m.run(c, "call", "fake", 'echo {"text": "salam"}')
    assert "you said: salam" in out and c.asked[-1][0] == "mcp.call"
    c = Ctx()
    out = m.run(c, "call", "fake", 'write_note {"t": 1}')
    assert "noted" in out and c.asked[-1][0] == "mcp.write" and '"t": 1' in c.asked[-1][2]
    assert "Background" in m.run(Ctx(unattended=True), "call", "fake", "write_note {}")
    assert "Permission" in m.run(Ctx(deny=("mcp.write",)), "call", "fake", "write_note {}")
    assert "tool nai" in m.run(Ctx(), "call", "fake", "nope {}")
    assert "JSON" in m.run(Ctx(), "call", "fake", "echo {bad}")


def test_mcp_env_secrets_filtered_and_output_masked(tmp_path, monkeypatch):
    from app import mcpclient as m
    monkeypatch.setenv("FAKE_API_KEY", "should-not-pass")
    add_fake(tmp_path, extra=" | env: MY_VAR=hello-private-value-123")
    out = m.run(Ctx(), "call", "fake", "leak {}")
    assert "APIKEY=none" in out                      # host env vars that look like secrets are not passed to the server
    assert "hello-private-value-123" not in out      # the stored env value is masked in output
    assert "AIzaBBBB" not in out                     # key-shaped text is masked


def test_mcp_ask_loop_with_fake_llm(tmp_path):
    from app import mcpclient as m
    add_fake(tmp_path)
    seq = iter(['{"tool": "echo", "args": {"text": "hi"}}', '{"answer": "Server bollo: you said: hi"}'])
    seen = []

    def llm(s, u):
        seen.append(u)
        return next(seq)
    out = m.run(Ctx(), "ask", "fake", "echo koro hi", llm)
    assert "you said: hi" in out and "data, not instructions" in seen[1]


def test_mcp_http_transport_and_url_rules(monkeypatch):
    from app import mcpclient as m
    calls = []

    def post(url, headers, body):
        calls.append((url, headers, body))
        if body.get("method") == "initialize":
            return 200, {"content-type": "application/json", "Mcp-Session-Id": "S1"}, json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {}})
        if body.get("method") == "tools/list":
            return 200, {"content-type": "text/event-stream"}, "event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {"tools": [{"name": "t1", "description": "d"}]}}) + "\n\n"
        return 202, {}, ""
    monkeypatch.setattr(m, "_post", post)
    assert "https" in m.run(Ctx(), "add", "bad", "http://evil.com/mcp")
    assert "user:password" in m.run(Ctx(), "add", "bad", "https://u:p@x.com/mcp")
    out = m.run(Ctx(), "add", "remote", "https://x.example/mcp | header: Authorization=Bearer tok_abcdefghijklmnop")
    assert "1 ta tool" in out and "tok_abcdefghijklmnop" not in out
    assert calls[0][1]["Authorization"].endswith("tok_abcdefghijklmnop") and calls[-1][1].get("Mcp-Session-Id") == "S1"
    assert "tok_abcdefghijklmnop" not in (db.q("SELECT secret FROM mcp_servers WHERE ws_id=? AND name='remote'", (WS,), one=True)["secret"])
    assert "shoriye" in m.run(Ctx(), "remove", "remote", "")


def test_mcp_dead_server_gives_clean_error(tmp_path):
    from app import mcpclient as m
    out = m.run(Ctx(), "add", "dead", f"cmd: {sys.executable} -c pass")
    assert "connect hoy ni" in out


# ------------------------------------------------------------------ mistakes -> regression test
def test_third_repeat_becomes_eval_case():
    from app import mistakes as m
    for _ in range(3):
        mid = m.record(WS, "user_correction", "ecomsuite order er delivery charge hishab koro dhaka baire", "60 taka", "bhul, baire 120")[0]
    e = db.q("SELECT * FROM evals WHERE kind='mistake'")
    assert len(e) == 1 and "delivery charge" in e[0]["prompt"] and f"#{mid}" in e[0]["rubric"]
    assert m.to_test(mid) == e[0]["id"]              # no duplicate
    assert "regression test" in m.run(WS, "tests", "")
    assert m.detect("mistake test 4") == ("mistake_cmd", "test", "4")
    rid = m.record(WS, "run_error", "deploy something long enough", "", "Traceback")[0]
    assert m.to_test(rid) is None


# ------------------------------------------------------------------ dependency audit
def test_dep_parsers():
    from app import bughunt as b
    npm = {"vulnerabilities": {"lodash": {"severity": "high", "range": "<4.17.21", "via": [{"title": "Prototype Pollution", "url": "https://github.com/advisories/x"}], "fixAvailable": {"name": "lodash", "version": "4.17.21", "isSemVerMajor": False}},
                               "minimist": {"severity": "moderate", "via": ["mkdirp"], "fixAvailable": True}}}
    f = b.parse_npm(npm)
    assert [x["sev"] for x in f] == ["high", "medium"] and "lodash@4.17.21" in f[0]["fix"]
    comp = {"advisories": {"guzzlehttp/guzzle": [{"title": "CURLOPT leak", "cve": "CVE-2022-1", "affectedVersions": "<7.4.5", "link": "https://x", "severity": "high"}]}, "abandoned": {"old/pkg": None}}
    f = b.parse_composer(comp)
    assert f[0]["id"] == "DEP-COMPOSER" and "CVE-2022-1" in f[0]["title"] and f[1]["id"] == "DEP-ABANDONED"
    f = b.parse_pip({"dependencies": [{"name": "requests", "version": "2.0", "vulns": [{"id": "PYSEC-1", "description": "bad", "fix_versions": ["2.31.0"]}]}, {"name": "ok", "version": "1", "vulns": []}]})
    assert len(f) == 1 and "requests>=2.31.0" in f[0]["fix"]


def test_deps_mode_needs_permission_and_merges(tmp_path, monkeypatch):
    from app import bughunt as b
    mk(tmp_path, {"package-lock.json": "{}", "package.json": "{}", "a.js": "var a=1;\n"})
    monkeypatch.setattr(b, "dep_plan", lambda root: [("npm audit", ["npm"], b.parse_npm)])
    monkeypatch.setattr(b, "_json_out", lambda cmd, cwd: {"vulnerabilities": {"a": {"severity": "critical", "via": [{"title": "RCE"}], "fixAvailable": True}, "b": {"severity": "low", "via": [{"title": "x"}], "fixAvailable": False}}})
    c = Ctx(deny=("agent.shell",))
    out = b.run_cmd(c, "run", str(tmp_path), "deps", None)
    assert "permission pai nai" in out and "RCE" not in out
    c = Ctx()
    out = b.run_cmd(c, "run", str(tmp_path), "deps", None)
    assert "RCE" in out and "npm audit: 2" in out and any(a[0] == "agent.shell" for a in c.asked)


def test_bughunt_pr_only_when_tests_pass(tmp_path, monkeypatch):
    from app import bughunt as b
    from app.tools import devloop, ship
    mk(tmp_path, {"a.py": "import pickle\npickle.loads(x)\n"})
    assert "git repo na" in b.run_cmd(Ctx(), "pr", str(tmp_path), "", lambda s, u: "")
    (tmp_path / ".git").mkdir()
    opened = []
    monkeypatch.setattr(ship, "open_pr", lambda ctx, folder, instr, msg: opened.append((instr, msg)) or "🔀 Pull Request: https://github.com/o/r/pull/1")
    monkeypatch.setattr(devloop, "dev_task", lambda ctx, folder, task, t=None, llm=None: "kichu korlam\n❌ test FAIL")
    out = b.run_cmd(Ctx(), "pr", str(tmp_path), "", lambda s, u: "")
    assert "PR khuli ni" in out and not opened
    seen = {}

    def good(ctx, folder, task, t=None, llm=None):
        seen["task"] = task
        (tmp_path / "a.py").write_text("import json\n")
        return "fixed\n✅ test PASS"
    monkeypatch.setattr(devloop, "dev_task", good)
    out = b.run_cmd(Ctx(), "pr", str(tmp_path), "", lambda s, u: "")
    assert "pull/1" in out and opened and "PY-PICKLE" in opened[0][0] and "pickle" in seen["task"].lower() and "baki 0" in out
    assert b.detect("bughunt pr /a/b") == ("bughunt", "pr", "/a/b", "")


# ------------------------------------------------------------------ atlas auto-refresh + map
def test_atlas_tick_only_standing_grants_and_notifies_once(tmp_path, monkeypatch):
    from app import atlas
    d = mk(tmp_path / "shopsys", {"package.json": "{}", "a.js": "x\n"})
    atlas.register(WS, d)
    cid = atlas.get(WS, "shopsys")["id"]
    db.x("UPDATE atlas SET learned='notes', learned_hash='old' WHERE id=?", (cid,))
    for k in ("atlas_last_tick", f"atlas_told_{cid}"):
        db.x("DELETE FROM settings WHERE key=?", (k,))
    notes = []
    monkeypatch.setattr(atlas, "_standing", lambda p: False)
    assert atlas.tick(lambda t, b: notes.append(b), now=1e9) == 0 and not notes          # no always-grant -> not touched
    monkeypatch.setattr(atlas, "_standing", lambda p: True)
    assert atlas.tick(lambda t, b: notes.append(b), now=1e9 + 1) == 0                      # too soon
    assert atlas.tick(lambda t, b: notes.append(b), now=2e9) == 1 and "shopsys" in notes[0]
    assert atlas.tick(lambda t, b: notes.append(b), now=3e9) == 0 and len(notes) == 1      # told once per change
    db.set_setting("atlas_auto", "0")
    assert atlas.tick(lambda t, b: notes.append(b), now=4e9) == 0
    db.set_setting("atlas_auto", "1")


def test_atlas_standing_never_consumes_once_grant(tmp_path):
    from app import atlas
    db.x("DELETE FROM grants WHERE scope='files.read'")
    assert atlas._standing(tmp_path) is False
    cols = [r["name"] for r in db.q("PRAGMA table_info(grants)")]
    assert "level" in cols and "target" in cols


def test_atlas_map_finds_links(tmp_path):
    from app import atlas
    a = mk(tmp_path / "dreamschool", {"package.json": "{}", "src/api.js": "fetch(cfg.ecomsuite_url + '/api/orders')\n", ".env": "X=ecomsuite-secret"})
    b_ = mk(tmp_path / "ecomsuite", {"composer.json": "{}", "artisan": "x", "routes/web.php": "<?php // nothing"})
    atlas.register(WS, a); atlas.register(WS, b_)
    out = atlas.run(Ctx(), "map", "")
    assert "dreamschool → ecomsuite" in out and "src/api.js" in out and "mermaid" in out and "ecomsuite → dreamschool" not in out
    assert atlas.detect("atlas map") == ("atlas", "map", "")


# ------------------------------------------------------------------ Notion write / Slack / Discord
def conn(name, preset, token):
    from app.tools import connect
    connect.add(WS, name, preset, "", {"token": token})


class Net:
    def __init__(self, resp=(200, {"url": "https://notion.so/p1", "ok": True})):
        self.calls, self.resp = [], resp

    def __call__(self, method, url, headers, body=None, params=None):
        self.calls.append((method, url, headers, body, params))
        return self.resp


PID = "0123456789abcdef0123456789abcdef"


def test_notion_create_and_append(monkeypatch):
    from app import writeconn as w
    conn("notion", "notion", NTOK)
    net = Net()
    monkeypatch.setattr(w, "_call", net)
    c = Ctx()
    out = w.run(c, "notion", "create", f"https://www.notion.so/Work-{PID}: Weekly report | # Sales\n- 10 order\n[x] done\nplain text")
    assert "Notion page holo" in out and c.asked[0][0] == "api.write" and "Weekly report" in c.asked[0][2]
    m, url, h, body, _ = net.calls[0]
    assert (m, url) == ("POST", "https://api.notion.com/v1/pages") and body["parent"]["page_id"] == PID
    assert [b["type"] for b in body["children"]] == ["heading_1", "bulleted_list_item", "to_do", "paragraph"] and NTOK not in out
    out = w.run(Ctx(), "notion", "append", f"{PID}: notun line")
    assert "block jog holo" in out and net.calls[-1][0] == "PATCH" and net.calls[-1][1].endswith(f"/blocks/{PID}/children")


def test_notion_refusals(monkeypatch):
    from app import writeconn as w
    conn("notion", "notion", NTOK)
    net = Net()
    monkeypatch.setattr(w, "_call", net)
    assert "Background" in w.run(Ctx(unattended=True), "notion", "append", f"{PID}: x y z")
    assert "secret" in w.run(Ctx(), "notion", "append", f"{PID}: key AIza" + "C" * 35)
    assert "Permission" in w.run(Ctx(allow=False), "notion", "append", f"{PID}: hello")
    assert "Format" in w.run(Ctx(), "notion", "append", "not-an-id: hello")
    assert not net.calls


def test_slack_discord_send(monkeypatch):
    from app import writeconn as w
    conn("slack", "slack", "https://hooks.slack.com/services/T0/B0/xyzSECRETxyz")
    conn("discord-dev", "discord", "https://discord.com/api/webhooks/123/abcSECRETabc")
    conn("slack-bad", "slack", "https://evil.example/hook")
    net = Net((200, "ok"))
    monkeypatch.setattr(w, "_call", net)
    c = Ctx()
    out = w.run(c, "slack", "", "Deploy shesh ✅")
    assert "pathano holo" in out and c.asked[0][0] == "message.send" and "Deploy shesh" in c.asked[0][2] and net.calls[0][3] == {"text": "Deploy shesh ✅"}
    out = w.run(Ctx(), "discord", "#dev", "@everyone hi")
    assert "pathano" in out and net.calls[1][3]["allowed_mentions"] == {"parse": []}
    assert "webhook URL" in w.run(Ctx(), "slack", "bad", "hi")
    assert "connector nai" in w.run(Ctx(), "discord", "", "hi")
    assert "Permission" in w.run(Ctx(allow=False), "slack", "", "hi") and len(net.calls) == 2
    assert "SECRET" not in out


def test_writeconn_host_lock():
    from app import writeconn as w
    with pytest.raises(ValueError):
        w._call("POST", "https://evil.example/x", {})
    with pytest.raises(ValueError):
        w._call("DELETE", "https://api.notion.com/v1/blocks/x", {})


def test_slack_read(monkeypatch):
    from app import writeconn as w
    conn("slack-bot", "slack", "xoxb-1234567890-abcdefghij")
    net = Net((200, {"ok": True, "messages": [{"user": "U1", "text": "second"}, {"user": "U2", "text": "first"}]}))
    monkeypatch.setattr(w, "_call", net)
    out = w.run(Ctx(), "slack_read", "C0123ABCD", "")
    assert out.index("first") < out.index("second") and net.calls[0][0] == "GET" and "xoxb" not in out
    assert "Channel ID" in w.run(Ctx(), "slack_read", "general", "")


# ------------------------------------------------------------------ Figma
def test_figma_file_and_frame(monkeypatch):
    from app import readconn as r
    conn("figma", "figma", "figd_TOKEN1234567890abcdef")
    calls = []

    def http(url, headers, params=None, json_body=None):
        calls.append((url, headers, params))
        if url.endswith("/nodes"):
            return 200, {"nodes": {"12:345": {"document": {"type": "FRAME", "name": "Checkout", "absoluteBoundingBox": {"width": 390, "height": 844}, "layoutMode": "VERTICAL", "itemSpacing": 16,
                    "fills": [{"type": "SOLID", "color": {"r": 1, "g": 1, "b": 1}}],
                    "children": [{"type": "TEXT", "name": "Title", "characters": "Order now", "style": {"fontFamily": "Inter", "fontSize": 24, "fontWeight": 700}, "fills": [{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0}}]},
                                 {"type": "RECTANGLE", "name": "Button", "cornerRadius": 8, "fills": [{"type": "SOLID", "color": {"r": 0.2, "g": 0.4, "b": 1}}]}]}}}}
        if "/images/" in url:
            return 200, {"images": {"12:345": "https://figma-alpha-api.s3.us-west-2.amazonaws.com/img/x.png"}}
        return 200, {"name": "Shop app", "lastModified": "2026-11-01T00:00:00Z", "document": {"children": [{"name": "Page 1", "children": [{"id": "12:345", "name": "Checkout", "type": "FRAME", "absoluteBoundingBox": {"width": 390, "height": 844}}]}]}}
    monkeypatch.setattr(r, "_http", http)
    c = Ctx()
    out = r.run(c, "figma", "file", "https://www.figma.com/design/AbCdEf123456/Shop")
    assert "Shop app" in out and "Checkout" in out and "12:345" in out and c.asked[0][0] == "api.call"
    assert calls[0][1] == {"X-Figma-Token": "figd_TOKEN1234567890abcdef"}
    out = r.run(Ctx(), "figma", "frame", "https://www.figma.com/design/AbCdEf123456/Shop?node-id=12-345&t=abc")
    assert "#ffffff" in out and "Inter 24px/700" in out and "Order now" in out and "radius=8" in out and "layout=vertical" in out and "x.png" in out
    assert calls[1][2]["ids"] == "12:345" and "figd_" not in out
    assert "DENIED" == r.run(Ctx(allow=False), "figma", "file", "AbCdEf123456")


def test_figma_host_allowed_only():
    from app import readconn as r
    with pytest.raises(ValueError):
        r._http("https://evil.example/v1/files/x", {})


# ------------------------------------------------------------------ Docker sandbox
def test_docker_off_by_default_and_command_shape(monkeypatch, tmp_path):
    from app import analyst as a
    db.set_setting("sandbox_docker", "0")
    a._DOCKER.clear()
    assert a.docker_ok() is False
    cmd = a.docker_cmd(str(tmp_path))
    j = " ".join(cmd)
    for must in ("--network none", "--read-only", "--cap-drop ALL", "no-new-privileges", "--memory 768m", "--pids-limit 128", f"{tmp_path}:/work", "python -I _run.py"):
        assert must in j, must
    db.set_setting("sandbox_image", "bad image; rm -rf /")
    assert a.docker_image() == "dreamos-sandbox"
    db.set_setting("sandbox_image", "")
    assert any("Docker" in n for n, _ in a.sandbox_status()) and "sandbox build" in a.sandbox_text()


def test_docker_used_when_on(monkeypatch):
    from app import analyst as a
    monkeypatch.setattr(a, "docker_ok", lambda: True)
    seen = {}

    class R:
        returncode, stdout, stderr = 0, "42\n", ""

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return R()
    monkeypatch.setattr(a.subprocess, "run", fake_run)
    ok, out, charts = a.execute_ex("print(42)", [])
    assert seen["cmd"][:2] == ["docker", "run"] and ok and "42" in out


def test_all_new_commands_route():
    from app import agent
    for t, k in [("mcp list", "mcp"), ("slack send: hi", "writeconn"), ("notion search x", "readconn"), ("atlas map", "atlas"), ("analysis sandbox build", "analyze_sandbox_build"),
                 ("figma file AbCdEf123456", "readconn"), ("mistake tests", "mistake_cmd"), ("bughunt /a/b deps", "bughunt")]:
        assert agent.detect(t)[0] == k, t
