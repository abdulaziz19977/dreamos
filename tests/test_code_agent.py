import os, stat, subprocess
from app import agent, perms


def test_code_agent_snapshot_and_diff(tmp_path, monkeypatch):
    proj = tmp_path / "proj"; proj.mkdir()
    (proj / "index.html").write_text("hi")
    fake = tmp_path / "bin"; fake.mkdir()
    cli = fake / "claude"
    cli.write_text('#!/bin/sh\necho "fake agent ran: $2"; echo hi > contact.html\n')
    cli.chmod(cli.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ['PATH']}")
    perms.grant("code.agent", "session", str(proj))
    out = agent.code.code_task(agent.Run(1, "c"), str(proj), "add contact page")
    assert "fake agent ran: add contact page" in out and "contact.html" in out
    log = subprocess.run(["git", "log", "--oneline"], cwd=proj, capture_output=True, text=True).stdout
    assert "snapshot" in log


def test_code_agent_denied_other_folder(tmp_path):
    d = agent.Run(1, "d", unattended=True)
    assert agent.code.code_task(d, str(tmp_path), "x") == "DENIED"
    assert agent.detect("code /tmp/proj: do x")[0] == "code"
