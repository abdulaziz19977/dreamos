import os
import tempfile

from app import docs, recipes


class Ctx:
    def __init__(self, ws_id=0):
        self.ws_id = ws_id
        self.text = ""
        self.logs = []

    def log(self, m):
        self.logs.append(m)


def test_docs_detect():
    assert docs.detect("docs add /home/noman/book.pdf") == ("docs_add", "/home/noman/book.pdf")
    assert docs.detect("ask docs: facebook sales secret ki bole")[0] == "docs_ask"
    assert docs.detect("amar doc: kon chapter e usb")[0] == "docs_ask"
    assert docs.detect("docs") == ("docs_list",)
    assert docs.detect("docs clear") == ("docs_clear",)
    assert docs.detect("random text") is None


def test_chunks():
    txt = "para one here is some text.\n\n" + ("para two is much longer " * 60) + "\n\nshort"
    cs = docs._chunks(txt, size=200)
    assert cs and all(len(c) > 40 for c in cs)


def test_index_and_retrieve(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text("The USB installer needs a FAT32 partition. Rufus writes the ISO.\n\n"
                 "Facebook ads work best with a clear offer and a strong hook headline.\n\n"
                 "Windows performance improves when you disable startup bloat and add an SSD.")
    msg = docs.add(5, str(p))
    assert "index" in msg.lower()
    hits = docs.retrieve(5, "how do I make a usb installer")
    assert hits and any("USB" in h["chunk"] for h in hits)
    hits2 = docs.retrieve(5, "facebook ads offer")
    assert hits2 and any("Facebook" in h["chunk"] for h in hits2)
    docs.clear(5)
    assert docs.retrieve(5, "usb") == []


def test_ask_uses_only_docs(tmp_path):
    p = tmp_path / "kb.md"
    p.write_text("DreamLance IT founder is Noman. The company builds WordPress plugins.")
    docs.add(7, str(p))
    seen = {}

    def fake_llm(ws_id, sys, user, task):
        seen["user"] = user
        return "Noman (DreamLance IT founder)."

    ctx = Ctx(7)
    ans = docs.ask(ctx, "ke founder?", fake_llm)
    assert "Noman" in ans
    assert "DreamLance" in seen["user"] or "founder" in seen["user"].lower()
    assert "Source" in ans
    docs.clear(7)


def test_ask_no_docs():
    ctx = Ctx(999)
    docs.clear(999)
    out = docs.ask(ctx, "kichu", lambda *a, **k: "x")
    assert "index" in out.lower()


def test_recipe_detect():
    assert recipes.detect("recipe add rank: browse and search dreamlance") == ("recipe_save", "rank", "browse and search dreamlance")
    assert recipes.detect("recipe rank") == ("recipe_run", "rank")
    assert recipes.detect("recipe run rank") == ("recipe_run", "rank")
    assert recipes.detect("recipes") == ("recipe_list",)
    assert recipes.detect("recipe del rank") == ("recipe_del", "rank")
    assert recipes.detect("hello") is None


def test_recipe_save_list_remove():
    recipes.remove(3, "rank")
    msg = recipes.save(3, "Rank", "browse google and search dreamlance it")
    assert "save" in msg.lower()
    row = recipes.get(3, "rank")
    assert row and row["command"].startswith("browse")
    lst = recipes.listing(3)
    assert "rank" in lst
    assert "muche" in recipes.remove(3, "rank").lower()
    assert recipes.get(3, "rank") is None


def test_recipe_run_dispatches(monkeypatch):
    recipes.save(4, "greet", "explain: hello.txt")
    called = {}

    import app.agent as agent

    def fake_detect(cmd):
        called["detect"] = cmd
        return ("explain", "hello.txt")

    def fake_dispatch(ctx, intent):
        called["intent"] = intent
        return "EXPLAINED"

    monkeypatch.setattr(agent, "detect", fake_detect)
    monkeypatch.setattr(agent, "dispatch", fake_dispatch)
    ctx = Ctx(4)
    out = recipes.run(ctx, "greet")
    assert out == "EXPLAINED"
    assert called["detect"] == "explain: hello.txt"
    assert called["intent"] == ("explain", "hello.txt")
    assert ctx.text == "explain: hello.txt"
    recipes.remove(4, "greet")
