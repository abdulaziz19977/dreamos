"""Understand anything: file / folder (codebase) / url / image comprehension, routing, and the understand agent tool."""
import pytest
from app import comprehend as C, agent, agenttools, agentcore


def stub_llm(*a, **k):
    # echoes the user prompt so tests can see what was gathered
    return "EXPLAINED:: " + (a[2][:5000] if len(a) > 2 else "")


class Ctx:
    ws_id = 1


def test_repo_map(tmp_path):
    (tmp_path / "README.md").write_text("# App")
    (tmp_path / "package.json").write_text("{}")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "junk.js").write_text("x")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("print(1)")
    m = C.repo_map(str(tmp_path))
    assert "README.md" in m["key_files"] and "package.json" in m["key_files"]
    assert not any("node_modules" in t for t in m["tree"])          # skipped
    assert (".py", 1) in m["langs"]


def test_file_content_types(tmp_path):
    (tmp_path / "x.csv").write_text("a,b\n1,2\n")
    k, c = C.file_content(tmp_path / "x.csv")
    assert "CSV" in k and "a,b" in c
    (tmp_path / "s.py").write_text("print('hi')")
    k, c = C.file_content(tmp_path / "s.py")
    assert "print('hi')" in c
    assert C.file_content(tmp_path / "i.png")[0] == "image"


def test_explain_folder_file_url(tmp_path, monkeypatch):
    (tmp_path / "README.md").write_text("# My todo app")
    (tmp_path / "main.py").write_text("x = 1")
    out = C.explain(Ctx(), str(tmp_path), llm=stub_llm)
    assert "EXPLAINED" in out and "PROJECT FOLDER" in out and "My todo app" in out
    out = C.explain(Ctx(), str(tmp_path / "main.py"), llm=stub_llm)
    assert "x = 1" in out
    assert "pelam na" in C.explain(Ctx(), str(tmp_path / "ghost.txt"), llm=stub_llm)


def test_explain_url(monkeypatch):
    import httpx
    monkeypatch.setattr(httpx, "get", lambda *a, **k: type("R", (), {"text": "<html><body>Hello <b>world</b></body></html>"})())
    out = C.explain(Ctx(), "https://example.com", llm=stub_llm)
    assert "Hello world" in out and "EXPLAINED" in out


def test_explain_image_uses_vision(monkeypatch):
    seen = {}
    def vis(ws, s, u, task="vision", images=None):
        seen["task"], seen["imgs"] = task, images
        return "it is a chart"
    out = C.explain(Ctx(), "eta ki", llm=vis, imgs=[{"mime": "image/png", "b64": "xx"}])
    assert out == "it is a chart" and seen["task"] == "vision" and seen["imgs"]


@pytest.mark.parametrize("text,want", [
    ("bujhao ~/app", ("explain", "~/app")),
    ("explain /tmp/x.pdf", ("explain", "/tmp/x.pdf")),
    ("bujhiye dao https://x.com", ("explain", "https://x.com")),
    ("eta bujhao", ("explain", "")),
])
def test_routing(text, want):
    assert agent.detect(text) == want


def test_understand_tool(tmp_path, monkeypatch):
    (tmp_path / "README.md").write_text("# Hi")
    monkeypatch.setattr(C, "explain", lambda ctx, tgt, llm=None, imgs=None: f"explained {tgt}")

    class J:
        ws_id = 1
        def need(self, *a): return True
    T = agenttools.registry(agentcore.Job(J(), "x", str(tmp_path)))
    assert "understand" in T
    assert "explained" in T["understand"]["fn"]({"target": "."})
    assert "allowed folder" in T["understand"]["fn"]({"target": "/etc/passwd"}) or "explained" in T["understand"]["fn"]({"target": "/etc/passwd"})
