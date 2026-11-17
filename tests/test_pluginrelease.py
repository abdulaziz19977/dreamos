"""Plugin release automation: version bump across files, changelog, zip."""
import zipfile
import pytest
from app import pluginrelease as PR, agent


class Ctx:
    def __init__(self, allow=True): self.allow = allow
    def need(self, *a): return self.allow


def _plugin(tmp_path, ver="1.2.3"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "myplugin.php").write_text(f"<?php\n/*\nPlugin Name: My Plugin\nVersion: {ver}\n*/\ndefine('MYPLUGIN_VERSION', '{ver}');\n")
    (tmp_path / "readme.txt").write_text(f"=== My Plugin ===\nStable tag: {ver}\n\n== Changelog ==\n= {ver} =\n* old\n")
    return tmp_path


@pytest.mark.parametrize("part,expect", [("patch", "1.2.4"), ("minor", "1.3.0"), ("major", "2.0.0")])
def test_bump(tmp_path, part, expect):
    _plugin(tmp_path)
    new, changed, msg = PR.bump(str(tmp_path), part)
    assert new == expect
    assert f"Version: {expect}" in (tmp_path / "myplugin.php").read_text()
    assert f"MYPLUGIN_VERSION', '{expect}'" in (tmp_path / "myplugin.php").read_text()
    assert f"Stable tag: {expect}" in (tmp_path / "readme.txt").read_text()


def test_bump_no_plugin(tmp_path):
    assert PR.bump(str(tmp_path))[0] is None


def test_changelog(tmp_path):
    _plugin(tmp_path)
    PR.add_changelog(str(tmp_path), "1.3.0", "added dark mode")
    assert "= 1.3.0 =" in (tmp_path / "readme.txt").read_text() and "dark mode" in (tmp_path / "readme.txt").read_text()


def test_zip_wraps_and_skips(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    proj = _plugin(tmp_path / "myplugin")
    (proj / "node_modules").mkdir(); (proj / "node_modules" / "x.js").write_text("junk")
    (proj / ".git").mkdir(); (proj / ".git" / "cfg").write_text("x")
    zp, note = PR.build_zip(str(proj))
    names = zipfile.ZipFile(zp).namelist()
    assert all(n.startswith("myplugin/") for n in names)      # wrapped in top folder
    assert not any("node_modules" in n or ".git" in n for n in names)


def test_release_full(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    _plugin(tmp_path)
    out = PR.release(Ctx(), str(tmp_path), "minor", "new feature")
    assert "v1.3.0" in out and "Zip:" in out and "Changelog" in out
    assert PR.release(Ctx(allow=False), str(tmp_path)) == "DENIED"


@pytest.mark.parametrize("text,want", [
    ("release ~/p minor: added x", ("release", "~/p", "minor", "added x")),
    ("release ~/p: fix", ("release", "~/p", "patch", "fix")),
    ("bump ~/p major", ("bump", "~/p", "major")),
])
def test_routing(text, want):
    assert agent.detect(text) == want
