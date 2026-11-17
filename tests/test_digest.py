import time

from app import digest, market, trackers, db


class Ctx:
    def __init__(self, ws_id=0):
        self.ws_id = ws_id
        self.unattended = False


def test_detect():
    assert digest.detect("digest") == ("digest",)
    assert digest.detect("weekly digest") == ("digest",)
    assert digest.detect("digest of something") is None


def test_empty_digest():
    out = digest.build(9001)
    assert "digest" in out.lower()


def test_digest_sections():
    ws = 9002
    market.ensure(); trackers.ensure()
    db.x("DELETE FROM rank_kw WHERE ws_id=?", (ws,)); db.x("DELETE FROM rank_hist WHERE ws_id=?", (ws,))
    db.x("DELETE FROM pagewatch_hist WHERE ws_id=?", (ws,))
    market.track(ws, "shikhoarabic.com", "arabic course")
    now = time.time()
    db.x("INSERT INTO rank_hist(ws_id, site, keyword, pos, ts) VALUES(?,?,?,?,?)", (ws, "shikhoarabic.com", "arabic course", 5, now - 100))
    db.x("INSERT INTO rank_hist(ws_id, site, keyword, pos, ts) VALUES(?,?,?,?,?)", (ws, "shikhoarabic.com", "arabic course", 3, now))
    db.x("INSERT INTO pagewatch_hist(ws_id, url, change, ts) VALUES(?,?,?,?)", (ws, "https://rival.example", "notun number/price: 3500", now))
    trackers.lead_add(ws, "Rahim", "wants site")
    out = digest.build(ws)
    assert "#5 → #3" in out and "🔼" in out
    assert "rival.example" in out
    assert "Leads" in out


def test_run_push_notifies(monkeypatch):
    import app.agent as agent
    sent = {}
    monkeypatch.setattr(agent, "notify", lambda t, b: sent.update(t=t, b=b))
    digest.run(Ctx(9003), push=True)
    assert "digest" in sent["t"].lower()
