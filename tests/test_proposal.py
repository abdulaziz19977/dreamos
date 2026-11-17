from app import proposal


class Ctx:
    def __init__(self, ws_id=0):
        self.ws_id = ws_id
        self.text = ""

    def log(self, m):
        pass


def test_detect():
    assert proposal.detect("proposal Rahim Fashion: ecommerce site with bkash")[0] == "proposal"
    d = proposal.detect("proposal Rahim Fashion: ecommerce site")
    assert d[1] == "Rahim Fashion" and "ecommerce" in d[2]
    s = proposal.detect("schedule Karim: project kickoff")
    assert s == ("schedule", "Karim", "project kickoff")
    assert proposal.detect("schedule Karim")[0] == "schedule"
    # a meeting audio file must NOT be caught as schedule
    assert proposal.detect("meeting call.mp3") is None
    assert proposal.detect("hello world") is None


def test_slots_are_business_hours():
    slots = proposal._slots(3)
    assert len(slots) == 3
    for s in slots:
        assert s.weekday() not in (4, 5)      # no Fri/Sat
        assert s.hour in (11, 15, 17)


def test_generate_writes_file(tmp_path, monkeypatch):
    import app.db as db
    monkeypatch.setattr(db, "DATA", tmp_path)

    def fake_llm(ws_id, sys, user, task):
        assert "PROPOSAL" in sys
        assert "ecommerce" in user
        return "# Rahim Fashion E-commerce\n## Summary\nBuild a store.\n## Pricing\n| Item | Price |\n| Site | ৳50,000 |"

    # force the simple-llm path
    import app.quality as quality
    monkeypatch.setattr(quality, "strong_ready", lambda ws_id=0: False)

    out = proposal.generate(Ctx(31), "Rahim Fashion", "ecommerce site with bkash", fake_llm)
    assert "Rahim Fashion" in out
    assert "[[path:" in out
    files = list((tmp_path / "ws31" / "proposals").glob("proposal-rahim-fashion-*.md"))
    assert files and "Summary" in files[0].read_text()


def test_generate_needs_brief():
    out = proposal.generate(Ctx(31), "Rahim", "", lambda *a, **k: "x")
    assert "brief" in out.lower()


def test_schedule_drafts_message(tmp_path, monkeypatch):
    import app.db as db
    monkeypatch.setattr(db, "DATA", tmp_path)
    out = proposal.schedule(Ctx(32), "Karim", "kickoff call", lambda *a, **k: "x")
    assert "Karim" in out
    assert "1." in out and "2." in out and "3." in out        # three slots offered
    assert "Noman" in out
    # stored
    rows = db.q("SELECT * FROM meetings WHERE ws_id=32", ())
    assert rows and rows[0]["person"] == "Karim" and rows[0]["status"] == "proposed"
