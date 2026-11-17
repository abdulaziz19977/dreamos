"""DeepSeek-Harness-inspired additions: code-mode batch tool calls (multi), run trace/replay, and the tool plugin loader."""
import json
import pytest
from app import agenttools, agentcore, agenttrace, agent


class C:
    ws_id = 1
    def need(self, *a): return True


def _reg(tmp_path):
    return agenttools.registry(agentcore.Job(C(), "x", str(tmp_path)))


def test_multi_batches_readonly_tools(tmp_path):
    (tmp_path / "a.txt").write_text("alpha")
    (tmp_path / "b.txt").write_text("beta")
    T = _reg(tmp_path)
    assert "multi" in T
    out = T["multi"]["fn"]({"calls": [
        {"tool": "read_file", "args": {"path": "a.txt"}},
        {"tool": "read_file", "args": {"path": "b.txt"}},
    ]})
    assert "alpha" in out and "beta" in out and "[0]" in out and "[1]" in out


def test_multi_blocks_write_tools(tmp_path):
    T = _reg(tmp_path)
    out = T["multi"]["fn"]({"calls": [{"tool": "write_file", "args": {"path": "x", "content": "y"}},
                                      {"tool": "run_command", "args": {"cmd": "rm -rf /"}}]})
    assert "allowed na" in out and not (tmp_path / "x").exists()     # no write happened
    assert "calls khali" in T["multi"]["fn"]({"calls": []})


def test_multi_tolerates_a_failing_call(tmp_path):
    T = _reg(tmp_path)
    out = T["multi"]["fn"]({"calls": [{"tool": "read_file", "args": {"path": "nope.txt"}},
                                      {"tool": "knowledge", "args": {"topic": "seo"}}]})
    assert "WHITE-HAT" in out        # the good call still returned despite the bad one


@pytest.fixture
def run_db(monkeypatch, tmp_path):
    from app import db
    monkeypatch.setattr(db, "DATA", tmp_path)
    rows = []
    def q(sql, args=(), one=False):
        if "FROM runs WHERE ws_id=? ORDER BY ts DESC LIMIT ?" in sql:
            return [r for r in rows if r["ws_id"] == args[0]][: args[1]]
        if "ORDER BY ts DESC LIMIT 1" in sql:
            m = [r for r in rows if r["ws_id"] == args[0]]
            return m[0] if m else None
        if "WHERE id=?" in sql:
            m = [r for r in rows if r["id"] == args[0]]
            return (m[0] if m else None) if one else m
        return None
    monkeypatch.setattr(db, "q", q)
    return rows, tmp_path


def test_trace_recent_and_detail(run_db):
    rows, data = run_db
    rows.append({"id": "run1", "ws_id": 1, "user": "Noman", "text": "seo: shopnowbd.net", "status": "done", "result": "Done the audit", "ts": 1000})
    (data / "runs").mkdir()
    (data / "runs" / "run1.json").write_text(json.dumps({"events": [
        {"t": "step", "ts": 1000, "text": "starting"},
        {"t": "tool", "ts": 1001, "name": "pagespeed", "arg": "shopnowbd.net"},
        {"t": "check", "ts": 1002, "ok": True, "note": "page looks right"}]}))
    rec = agenttrace.recent(1)
    assert "run1" in rec and "seo: shopnowbd.net" in rec
    tr = agenttrace.trace(1, "run1")
    assert "pagespeed" in tr and "check" in tr and "Done the audit" in tr
    assert "last" not in agenttrace.trace(1, "last")        # resolves to run1
    assert "kono run" in agenttrace.trace(1, "ghost").lower()


def test_trace_other_workspace_blocked(run_db):
    rows, _ = run_db
    rows.append({"id": "r9", "ws_id": 2, "user": "x", "text": "secret", "status": "done", "result": "", "ts": 5})
    assert "kono run nei" in agenttrace.trace(1, "r9")       # ws 1 cannot see ws 2's run


def test_plugin_loader(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setattr(db, "DATA", tmp_path)
    pd = agenttools.plugin_dir()
    (pd / "hello.py").write_text("def g(a, job):\n    return 'hi ' + str(a.get('name',''))\nTOOLS=[{'name':'greet','desc':'hello','fn':g}]\n")
    (pd / "broken.py").write_text("import does_not_exist\n")
    lp = agenttools.list_plugins()
    names = {f: (ns, err) for f, ns, err in lp}
    assert names["hello.py"][0] == ["greet"] and not names["hello.py"][1]
    assert names["broken.py"][1]                            # reported, not crashing
    T = _reg(tmp_path)
    assert "plugin_greet" in T and T["plugin_greet"]["fn"]({"name": "Noman"}) == "hi Noman"


def test_plugin_error_is_contained(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setattr(db, "DATA", tmp_path)
    pd = agenttools.plugin_dir()
    (pd / "bad.py").write_text("def g(a, job):\n    raise RuntimeError('boom')\nTOOLS=[{'name':'bad','fn':g}]\n")
    T = _reg(tmp_path)
    assert "plugin_bad" in T
    assert "plugin error" in T["plugin_bad"]["fn"]({})      # never raises out of the tool


@pytest.mark.parametrize("text,want", [
    ("agent runs", ("agent_runs",)),
    ("trace run1", ("agent_trace", "run1")),
    ("trace last", ("agent_trace", "last")),
    ("plugins", ("plugins",)),
])
def test_routing(text, want):
    assert agent.detect(text) == want


class CtxP:
    ws_id = 1
    def __init__(self, allow=True): self.allow, self.asked = allow, []
    def need(self, scope, target, why): self.asked.append(scope); return self.allow


def test_code_exec_runs_a_program_with_sdk(tmp_path):
    (tmp_path / "data.txt").write_text("2\n3\n5\n")
    ctx = CtxP()
    T = agenttools.registry(agentcore.Job(ctx, "x", str(tmp_path)))
    assert "code_exec" in T
    code = "import dsh\nn=[int(x) for x in dsh.read('data.txt').split()]\ndsh.write('out.txt', str(sum(n)))\ndsh.log('ok')\n"
    out = T["code_exec"]["fn"]({"code": code})
    assert "exit 0" in out and (tmp_path / "out.txt").read_text() == "10"
    assert ctx.asked[0] == "agent.code"                       # approval asked per folder
    assert not (tmp_path / "_dsh_code.py").exists()           # temp script cleaned up


def test_code_exec_needs_permission(tmp_path):
    T = agenttools.registry(agentcore.Job(CtxP(allow=False), "x", str(tmp_path)))
    assert T["code_exec"]["fn"]({"code": "print(1)"}) == "DENIED — user code chalate dey ni"


def test_code_exec_blocks_destructive_and_publish(tmp_path):
    T = agenttools.registry(agentcore.Job(CtxP(), "x", str(tmp_path)))
    for bad in ("import shutil; shutil.rmtree('/')", "import os; os.system('rm -rf /')", "# git push origin main",
                "import smtplib", "deploy to production now"):
        assert "REFUSED" in T["code_exec"]["fn"]({"code": bad}), bad


def test_code_exec_sdk_cannot_escape_folder(tmp_path):
    T = agenttools.registry(agentcore.Job(CtxP(), "x", str(tmp_path)))
    out = T["code_exec"]["fn"]({"code": "import dsh; dsh.write('../evil.txt', 'x')"})
    assert "outside" in out and not (tmp_path.parent / "evil.txt").exists()


def test_code_exec_in_multi_safe_list_excluded(tmp_path):
    # code_exec must NOT be runnable via multi (multi is read-only only)
    T = agenttools.registry(agentcore.Job(CtxP(), "x", str(tmp_path)))
    out = T["multi"]["fn"]({"calls": [{"tool": "code_exec", "args": {"code": "print(1)"}}]})
    assert "allowed na" in out
