from app import market


class Ctx:
    def __init__(self, ws_id=0):
        self.ws_id = ws_id
        self.text = ""

    def log(self, m):
        pass


def test_detect():
    assert market.detect("rank track shikhoarabic.com: arabic course") == ("rank_track", "shikhoarabic.com", "arabic course")
    assert market.detect("rank check") == ("rank_check",)
    assert market.detect("rank shikhoarabic.com") == ("rank_report", "shikhoarabic.com")
    assert market.detect("rank untrack shikhoarabic.com") == ("rank_untrack", "shikhoarabic.com")
    assert market.detect("nojor check") == ("nojor_check",)
    assert market.detect("nojor") == ("nojor_list",)
    assert market.detect("nojor list") == ("nojor_list",)
    assert market.detect("nojor competitor.com: Rival") == ("nojor_add", "competitor.com", "Rival")
    assert market.detect("nojor https://x.com/y") == ("nojor_add", "https://x.com/y", "")
    assert market.detect("nojor del 3") == ("nojor_del", "3")
    assert market.detect("something else") is None


def test_domain():
    assert market._domain("https://www.shikhoarabic.com/course") == "shikhoarabic.com"
    assert market._domain("Probashishop.com") == "probashishop.com"


def test_serp_position():
    html = ('<a href="/url?q=https://wikipedia.org/x">w</a>'
            '<a href="/url?q=https://competitor.com/a">c</a>'
            '<a href="/url?q=https://shikhoarabic.com/course">mine</a>')
    assert market.serp_position(html, "shikhoarabic.com") == 3
    assert market.serp_position(html, "competitor.com") == 2
    assert market.serp_position(html, "notranked.com") is None


def test_rank_track_check_report():
    ws = 21
    market.untrack(ws, "shikhoarabic.com")
    market.track(ws, "https://shikhoarabic.com", "arabic course bangla")

    pages = {}

    def fake_fetch(url):
        # site sits at position 2 first, then position 1 (improved)
        if not pages:
            pages["x"] = 1
            return '<a href="https://rival.com/a">r</a><a href="https://shikhoarabic.com/c">m</a>'
        return '<a href="https://shikhoarabic.com/c">m</a><a href="https://rival.com/a">r</a>'

    ctx = Ctx(ws)
    out1 = market.check(ctx, fetcher=fake_fetch)
    assert "#2" in out1
    out2 = market.check(ctx, fetcher=fake_fetch)
    assert "#1" in out2 and "🔼" in out2
    rep = market.rank_report(ws, "shikhoarabic.com")
    assert "#2 → #1" in rep
    market.untrack(ws, "shikhoarabic.com")


def test_snapshot_and_prices():
    h, ln, prices = market._snapshot("<html><body>Price: ৳1,999 and $25 <script>x</script></body></html>")
    assert ln > 0 and h
    assert any("1,999" in p or "1999" in p for p in prices)


def test_nojor_detects_change():
    ws = 22
    market.nojor_del(ws, "https://rival.example/p")
    state = {"html": "<html><body>Course price ৳5000. Buy now.</body></html>"}

    def fake_fetch(url):
        return state["html"]

    ctx = Ctx(ws)
    add = market.nojor_add(ctx, "https://rival.example/p", "Rival", fetcher=fake_fetch)
    assert "Nojor" in add
    # no change yet
    c0 = market.nojor_check(ctx, fetcher=fake_fetch)
    assert "same" in c0.lower()
    # competitor drops the price
    state["html"] = "<html><body>Course price ৳3500. Buy now, limited offer!</body></html>"
    c1 = market.nojor_check(ctx, fetcher=fake_fetch)
    assert "Rival" in c1 and ("3500" in c1 or "3,500" in c1 or "change" in c1.lower())
    lst = market.nojor_list(ws)
    assert "Rival" in lst
    market.nojor_del(ws, "https://rival.example/p")


def test_nojor_add_fetch_error():
    def bad_fetch(url):
        raise RuntimeError("boom")
    out = market.nojor_add(Ctx(23), "down.example", "", fetcher=bad_fetch)
    assert "parlam na" in out.lower() or "kholte" in out.lower()
