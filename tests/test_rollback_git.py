"""Auto-rollback snapshots and the git agent tools."""
import subprocess
import pytest
from app import rollback as R, agent, agenttools, agentcore, db


class Ctx:
    ws_id = 1
    def __init__(self, allow=True): self.allow, self.asked = allow, []
    def need(self, scope, target, why): self.asked.append(scope); return self.allow


def test_snapshot_and_restore(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    proj = tmp_path / "proj"; proj.mkdir()
    (proj / "a.txt").write_text("v1")
    (proj / "node_modules").mkdir(); (proj / "node_modules" / "big.js").write_text("junk")
    snap, note = R.snapshot(str(proj))
    assert snap and "1 file" in note                        # node_modules skipped
    (proj / "a.txt").write_text("BROKEN")
    (proj / "added.txt").write_text("new")
    out = R.restore(Ctx(), str(proj))
    assert "ferot" in out and (proj / "a.txt").read_text() == "v1"
    assert (proj / "added.txt").exists()                    # files added later are kept


def test_restore_needs_permission(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    proj = tmp_path / "p"; proj.mkdir(); (proj / "x").write_text("1")
    R.snapshot(str(proj))
    assert R.restore(Ctx(allow=False), str(proj)) == "DENIED"


def test_no_snapshot_message(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    proj = tmp_path / "p"; proj.mkdir()
    assert "kono snapshot nei" in R.restore(Ctx(), str(proj))


def test_keep_only_last_5(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    proj = tmp_path / "p"; proj.mkdir(); (proj / "x").write_text("1")
    import time
    for _ in range(8):
        R.snapshot(str(proj)); time.sleep(1.05)
    assert len(R.list_snaps(str(proj))) <= 5


def test_git_tools(tmp_path):
    if not __import__("shutil").which("git"):
        pytest.skip("git missing")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=tmp_path)
    subprocess.run(["git", "config", "user.name", "t"], cwd=tmp_path)
    (tmp_path / "f.txt").write_text("hi")
    T = agenttools.registry(agentcore.Job(Ctx(), "x", str(tmp_path)))
    for n in ("git_status", "git_diff", "git_log", "git_commit"):
        assert n in T
    assert "f.txt" in T["git_status"]["fn"]({})
    out = T["git_commit"]["fn"]({"message": "first commit"})
    assert "first commit" in out or "master" in out or "main" in out
    assert "first commit" in T["git_log"]["fn"]({})


def test_git_commit_needs_approval(tmp_path):
    if not __import__("shutil").which("git"):
        pytest.skip("git missing")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path)
    ctx = Ctx(allow=False)
    T = agenttools.registry(agentcore.Job(ctx, "x", str(tmp_path)))
    assert T["git_commit"]["fn"]({"message": "x"}) == "DENIED"


@pytest.mark.parametrize("text,want0", [("rollback", "rollback"), ("snapshots", "snapshots"), ("undo code", "rollback")])
def test_routing(text, want0):
    assert agent.detect(text)[0] == want0
