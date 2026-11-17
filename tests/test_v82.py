import datetime as dt
import random
import time

from app import algos, insights, trackers, db


# ---------------- anomaly detection ----------------
def test_ewma_flags_spike_not_noise():
    base = [10, 11, 9, 10, 12, 10, 11, 10, 9, 11, 10, 10]
    assert algos.ewma_anomalies(base) == []
    an = algos.ewma_anomalies(base + [30])
    assert an and an[-1][0] == len(base) and an[-1][3] > 3


def test_ewma_flags_drop_and_short_series():
    assert algos.ewma_anomalies([1, 2, 3]) == []
    s = [100, 102, 98, 101, 99, 100, 103, 97, 100, 20]
    an = algos.ewma_anomalies(s)
    assert an and an[-1][3] < -3


def test_ewma_flat_history_no_false_alarm_on_tiny_wobble():
    s = [50] * 10 + [50.5]
    assert algos.ewma_anomalies(s) == []


def test_ewma_spike_does_not_mask_the_next_spike():
    s = [10, 10, 11, 9, 10, 10, 10, 11, 9, 10, 40, 10, 10, 42]
    idx = [a[0] for a in algos.ewma_anomalies(s)]
    assert 10 in idx and 13 in idx


# ---------------- lead scoring ----------------
def test_lead_score_orders_sensibly():
    now = time.time()
    hot = {"stage": "talking", "notes": ["budget 50k, kobe start hobe", "bkash payment ready, proposal pathao", "call korbo"], "last": now}
    cold = {"stage": "new", "notes": ["just asking, pore bolbo, expensive"], "last": now - 25 * 86400}
    sh = algos.lead_score(algos.lead_features(hot, now))
    sc = algos.lead_score(algos.lead_features(cold, now))
    assert sh > 70 and sc < 30 and sh > sc
    assert any("buying" in x for x in algos.explain_lead(algos.lead_features(hot, now)))


def test_fit_logistic_learns_direction():
    rng = random.Random(1)
    X, y = [], []
    for _ in range(60):
        win = rng.random() < 0.5
        # in this (made-up) business, "conversation depth" is what predicts winning, not buying words
        X.append([rng.random() * 0.3, 0.0, (0.9 if win else 0.1) + rng.random() * 0.1, 0.2, 1.0])
        y.append(1.0 if win else 0.0)
    w, b = algos.fit_logistic(X, y)
    assert w[2] > algos.PRIOR_W[2]
    assert algos.lead_score([0.1, 0, 0.95, 0.2, 1.0], w, b) > algos.lead_score([0.1, 0, 0.1, 0.2, 1.0], w, b)


def test_fit_empty_returns_prior():
    assert algos.fit_logistic([], []) == (algos.PRIOR_W, algos.PRIOR_B)


# ---------------- renewal risk ----------------
def test_renewal_risk_ordering():
    assert algos.renewal_risk(3)[0] > algos.renewal_risk(20)[0] > algos.renewal_risk(90)[0]
    assert algos.renewal_risk(-5)[0] >= 90
    assert algos.renewal_risk(10, customer_licences=4)[0] < algos.renewal_risk(10, customer_licences=1)[0]
    assert algos.renewal_risk(None)[0] < 20
    assert algos.renewal_risk(30, active=False)[0] == 100


# ---------------- keyword clustering ----------------
def test_cluster_keywords_groups_topics():
    kws = ["learn arabic online", "arabic course online", "gulf arabic course", "wordpress plugin license", "best wordpress plugin",
           "woocommerce plugin", "arabic speaking course"]
    cl = algos.cluster_keywords(kws)
    by = {k: i for i, c in enumerate(cl) for k in c["keywords"]}
    assert by["learn arabic online"] == by["arabic course online"] == by["gulf arabic course"]
    assert by["wordpress plugin license"] == by["best wordpress plugin"]
    assert by["learn arabic online"] != by["wordpress plugin license"]
    assert cl[0]["label"]


def test_cluster_edge_cases():
    assert algos.cluster_keywords([]) == []
    assert len(algos.cluster_keywords(["one", "one"])) == 1


# ---------------- Bayesian A/B + split ----------------
def test_bayes_ab_clear_winner_and_tie():
    r = algos.bayes_ab(12, 200, 40, 210, rng=random.Random(1))
    assert r["verdict"] == "B" and r["p_b_better"] > 0.99 and r["lift"] > 1
    t = algos.bayes_ab(20, 200, 21, 200, rng=random.Random(1))
    assert t["verdict"] == "keep testing"
    a = algos.bayes_ab(40, 200, 12, 200, rng=random.Random(1))
    assert a["verdict"] == "A"


def test_thompson_split_favours_better_but_keeps_exploring():
    sp = algos.thompson_split({"A": (12, 200), "B": (40, 210), "C": (1, 40)}, rng=random.Random(3))
    assert abs(sum(sp.values()) - 1) < 1e-9
    assert sp["B"] > sp["A"] > 0 and sp["C"] >= 0.04          # nobody drops to zero


def test_parse_arms():
    assert algos.parse_arms("A 12/200, B 25/210; C x") == {"A": (12, 200), "B": (25, 210)}
    assert algos.parse_arms("A 300/200") == {}                  # successes > trials rejected


# ---------------- commands ----------------
def test_detect():
    assert insights.detect("metric add followers 250") == ("metric_add", "followers", 250.0)
    assert insights.detect("metric followers") == ("metric_show", "followers")
    assert insights.detect("anomalies") == ("anomalies",)
    assert insights.detect("lead score") == ("lead_score", None)
    assert insights.detect("lead score 4") == ("lead_score", 4)
    assert insights.detect("renewals") == ("renewals",)
    assert insights.detect("keyword cluster: a, b")[0] == "kw_cluster"
    assert insights.detect("ab test: A 1/10, B 2/10")[0] == "ab_test"
    assert insights.detect("ad split 1,000: A 1/10, B 2/10") == ("ad_split", 1000.0, "A 1/10, B 2/10")
    assert insights.detect("lead 4") is None and insights.detect("hello") is None


def test_metric_flow_flags_spike():
    ws = 8201
    insights.ensure(); db.x("DELETE FROM metric_hist WHERE ws_id=?", (ws,))
    for v in [100, 102, 98, 101, 99, 100, 103, 97]:
        insights.metric_add(ws, "followers", v)
    out = insights.metric_add(ws, "followers", 400)
    assert "shadharon" in out
    assert "Ojanabhabik" in insights.metric_show(ws, "followers")
    assert "followers" in insights.anomalies(ws)


def test_lead_score_text_and_learning():
    ws = 8202
    trackers.ensure(); db.x("DELETE FROM records WHERE ws_id=?", (ws,))
    trackers.lead_add(ws, "Rahim", "budget 40k, kobe start")
    rid = db.q("SELECT id FROM records WHERE ws_id=? AND kind='lead'", (ws,), one=True)["id"]
    trackers.lead_stage(ws, rid, "talking")
    trackers.lead_add(ws, "Karim", "just asking, pore bolbo")
    out = insights.lead_score_text(ws)
    assert out.index("Rahim") < out.index("Karim") and "rule-based" in out
    assert "open-e nei" in insights.lead_score_text(ws, 999999)
    # enough closed leads -> personalised
    for i in range(10):
        trackers.lead_add(ws, f"W{i}", "ready payment")
        r = db.q("SELECT MAX(id) m FROM records WHERE ws_id=?", (ws,), one=True)["m"]; trackers.lead_stage(ws, r, "won")
    for i in range(10):
        trackers.lead_add(ws, f"L{i}", "just asking")
        r = db.q("SELECT MAX(id) m FROM records WHERE ws_id=?", (ws,), one=True)["m"]; trackers.lead_stage(ws, r, "lost")
    assert "shikhe score" in insights.lead_score_text(ws)


def test_renewals():
    ws = 8203
    trackers.ensure(); db.x("DELETE FROM records WHERE ws_id=?", (ws,))
    soon = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    far = (dt.date.today() + dt.timedelta(days=200)).isoformat()
    trackers.licence_add(ws, "DreamCart", "Rahim", "5000", soon)
    trackers.licence_add(ws, "DreamLMS", "Karim", "3000", far)
    out = insights.renewals(ws)
    assert out.index("Rahim") < out.index("Karim") and "🔴" in out
    ws2 = 8205
    db.x("DELETE FROM records WHERE ws_id=?", (ws2,))
    trackers.licence_add(ws2, "DreamCart", "Nobody", "100", "")
    assert "expiry date nei" in insights.renewals(ws2)


def test_keyword_cluster_text_and_ab_and_split():
    out = insights.keyword_clusters(1, "learn arabic online, arabic course online, wordpress plugin license, best wordpress plugin")
    assert "topic" in out
    assert "Kom-e 2" in insights.keyword_clusters(1, "single")
    assert "B" in insights.ab_text("A 12/200, B 40/210") and "jitche" in insights.ab_text("A 12/200, B 40/210")
    assert "duita" in insights.ab_text("A 1/10")
    sp = insights.ad_split_text(1000, "A 12/200, B 40/210")
    assert "poramorsho" in sp and "B:" in sp
    assert "Kom-e 2" in insights.ad_split_text(1000, "A 1/10")


def test_digest_includes_insights():
    from app import digest
    ws = 8204
    trackers.ensure(); db.x("DELETE FROM records WHERE ws_id=?", (ws,))
    soon = (dt.date.today() + dt.timedelta(days=9)).isoformat()
    trackers.licence_add(ws, "DreamCart", "Rahim", "5000", soon)
    assert "expire hocche" in digest.build(ws)
