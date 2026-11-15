"""Open Settings / apps on the PC, operate the user's browser by numbered elements, never type secrets or click buy/pay."""
import pytest
from app import pcopen, agent, agentcore, agenttools


@pytest.mark.parametrize("text,kind,value", [
    ("আমার কম্পিউটারের সেটিংসটা আমাকে খুলে দাও।", "settings", ""),
    ("settings khule dao", "settings", ""),
    ("wifi setting kholo", "settings", "network-wifi"),
    ("bluetooth settings open koro", "settings", "bluetooth"),
    ("windows update settings", "settings", "windowsupdate"),
    ("task manager kholo", "app", "task manager"),
    ("calculator khulo", "app", "calculator"),
])
def test_resolve(text, kind, value):
    k, v, _ = pcopen.resolve(text)
    assert (k, v) == (kind, value)


def test_resolve_refuses_unknown_and_registry(tmp_path):
    assert pcopen.resolve("xyzzy blorp")[0] is None
    assert pcopen.resolve(str(tmp_path))[0] == "path"
    (tmp_path / "evil.bat").write_text("echo")
    assert pcopen.resolve(str(tmp_path / "evil.bat"))[0] is None              # scripts are never opened
    class C:
        def need(self, *a): return True
    assert "khole na" in pcopen.open_target(C(), "regedit kholo")


def test_commands_per_os(monkeypatch):
    monkeypatch.setattr(pcopen, "_plat", lambda: "win")
    assert pcopen.command("settings", "bluetooth") == (None, "ms-settings:bluetooth")
    assert pcopen.command("app", "calculator") == (None, "calc")
    monkeypatch.setattr(pcopen, "_plat", lambda: "mac")
    assert pcopen.command("url", "https://x.com")[0] == ["open", "https://x.com"]
    monkeypatch.setattr(pcopen, "_plat", lambda: "linux")
    monkeypatch.setattr(pcopen.shutil, "which", lambda n: "/usr/bin/" + n if n == "gnome-control-center" else None)
    assert pcopen.command("settings", "network-wifi")[0] == ["gnome-control-center", "wifi"]


def test_open_settings_runs_without_ai(monkeypatch):
    opened = []
    monkeypatch.setattr(pcopen, "open_target", lambda ctx, t: opened.append(t) or "opened Settings")
    monkeypatch.setattr(agentcore, "run", lambda *a, **k: pytest.fail("no AI call needed"))
    r = agent.Run(1, "settings khule dao")
    assert agent.run_agent(r, "আমার কম্পিউটারের সেটিংসটা আমাকে খুলে দাও।") == "✅ Settings khulechi."


def test_routing_do_it():
    for t in ("samsung a55 er best deal khuje dao", "browser e giye search kore dao gaming laptop", "wifi setting kholo"):
        assert agent.detect(t)[0] == "agent", t
    for t in ("ami kemon achi", "Bangladesh er rajdhani ki?"):
        assert agent.detect(t) is None


def test_browser_tools_on_a_real_page(tmp_path, monkeypatch):
    pytest.importorskip("playwright.sync_api")
    from app.tools import browser as B
    (tmp_path / "shop.html").write_text("""<html><body><h1>Shop</h1><input name=q placeholder="Search products">
      <input type=password name=pass placeholder=Password><a href="#p1">Galaxy A55 — 42,999 Tk</a>
      <button onclick="document.body.insertAdjacentHTML('beforeend','<p id=added>added to cart</p>')">Add to cart</button>
      <button>Place order</button></body></html>""")
    monkeypatch.setattr(B.db, "get_setting", lambda k, d=None: "1" if k == "browser_headless" else d)
    B._run(B._goto, (tmp_path / "shop.html").as_uri())
    d = B._run(B._elements)
    refs = {e["text"]: e["ref"] for e in d["elements"]}
    assert "Galaxy A55 — 42,999 Tk" in refs and "Place order" in refs
    assert B._run(B._type_ref, refs["Search products"], "a55") .startswith("typed")
    assert B._run(B._type_ref, refs["Password"], "secret") == "SECRET_FIELD"
    assert B._run(B._click_ref, refs["Add to cart"]).startswith("clicked")
    assert "added to cart" in B._run(B._elements)["text"]
    assert B._run(B._click_ref, refs["Place order"]).startswith("GATE:")          # the buy click is always the user's
