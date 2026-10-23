"""Older print-style end-to-end scripts (permissions/voice rules, planner, image tool). Each runs in its own process with a clean data dir + fake HOME."""
import os, subprocess, sys, tempfile
from pathlib import Path
import pytest

HERE = Path(__file__).parent / "legacy"


@pytest.mark.parametrize("name", ["backend", "planner", "img"])
def test_script(name):
    home = tempfile.mkdtemp(); (Path(home) / "Downloads").mkdir()
    env = dict(os.environ, DREAMOS_DATA=tempfile.mkdtemp(), HOME=home)
    r = subprocess.run([sys.executable, str(HERE / f"script_{name}.py")], capture_output=True, text=True, env=env, timeout=150)
    out = r.stdout + r.stderr
    assert "Traceback" not in out, out[-1500:]
    assert "FAIL" not in out, "\n".join(l for l in out.splitlines() if "FAIL" in l)
    assert out.count("PASS") >= 5
