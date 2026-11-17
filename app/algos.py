"""Pure-Python algorithms behind DreamOS's analytics (no numpy needed, deterministic when given an rng):

  ewma_anomalies    — spot a value that is unusually high/low vs its own recent history (EWMA mean + EWMA variance, z-score)
  lead_features / lead_score / fit_logistic — transparent lead scoring; starts rule-based, then fits a small logistic regression on
                      Noman's own won/lost leads once there are enough closed ones
  renewal_risk      — which licences are likely to lapse, from time-to-expiry and customer loyalty
  cluster_keywords  — group SEO keywords into topics (TF-IDF vectors + leader clustering by cosine)
  bayes_ab          — Bayesian A/B test: P(B beats A), expected lift, 95% credible interval
  thompson_split    — how to divide an ad budget between variants (probability each one is the best, with an exploration floor)

Everything here only SUGGESTS — nothing spends money or changes anything."""
import math
import random
import re
import time

from . import retrieval


# ---------------- anomaly detection ----------------
def ewma_anomalies(series, alpha=0.3, z_thresh=3.0, warmup=6):
    """series: list of numbers (oldest -> newest). Returns [(index, value, expected, z)] for points far from the EWMA expectation.
    The EWMA mean/variance are updated AFTER testing a point, and an anomalous point is down-weighted so one spike does not hide the next."""
    out = []
    if len(series) <= warmup:
        return out
    m = sum(series[:warmup]) / warmup
    v = sum((x - m) ** 2 for x in series[:warmup]) / warmup
    for i in range(warmup, len(series)):
        x = float(series[i])
        sd = math.sqrt(v)
        sd = max(sd, 0.1 * abs(m), 1e-9)               # floor: a perfectly flat history must not make every tiny wobble "infinite z"
        z = (x - m) / sd
        if abs(z) >= z_thresh:
            out.append((i, x, m, z))
            a = alpha * 0.25                           # learn slowly from an outlier
        else:
            a = alpha
        d = x - m
        m += a * d
        v = (1 - a) * (v + a * d * d)
    return out


# ---------------- lead scoring ----------------
POS = ("budget", "price", "quote", "kobe", "kotto", "demo", "ready", "urgent", "joldi", "bkash", "payment", "advance", "start", "need", "chai",
       "agree", "confirm", "ok", "yes", "hobe", "call", "meeting", "proposal", "deadline", "taka")
NEG = ("later", "pore", "expensive", "beshi", "no reply", "reply dey ni", "busy", "next month", "just asking", "browsing", "cancel", "not interested", "lost")
STAGE_W = {"new": 0.0, "talking": 1.0, "won": 3.0, "lost": -3.0}


def lead_features(lead, now=None):
    """lead: {'stage','notes':[...], 'created': ts, 'last': ts}. -> feature list (fixed order, see FEATURE_NAMES)."""
    now = now or time.time()
    notes = " ".join(lead.get("notes") or []).lower()
    pos = sum(1 for w in POS if w in notes)
    neg = sum(1 for w in NEG if w in notes)
    n = len(lead.get("notes") or [])
    last = lead.get("last") or lead.get("created") or now
    idle_days = max(0.0, (now - last) / 86400)
    talking = 1.0 if lead.get("stage") == "talking" else 0.0
    return [min(pos, 6) / 3.0, min(neg, 4) / 2.0, min(n, 8) / 4.0, min(idle_days, 30) / 15.0, talking]


FEATURE_NAMES = ["buying words", "negative words", "conversation depth", "days idle", "already talking"]
PRIOR_W = [1.1, -1.4, 0.7, -0.9, 0.9]
PRIOR_B = -0.4


def _sig(z):
    return 1 / (1 + math.exp(-max(-30, min(30, z))))


def lead_score(features, weights=None, bias=None):
    w = weights or PRIOR_W
    b = PRIOR_B if bias is None else bias
    z = sum(a * x for a, x in zip(w, features)) + b
    return _sig(z) * 100


def explain_lead(features, weights=None):
    w = weights or PRIOR_W
    contrib = sorted(((a * x, FEATURE_NAMES[i]) for i, (a, x) in enumerate(zip(w, features))), key=lambda t: -abs(t[0]))
    return [f"{'+' if c > 0 else '-'} {name}" for c, name in contrib[:3] if abs(c) > 0.05]


def fit_logistic(X, y, epochs=400, lr=0.3, l2=0.05):
    """Tiny logistic regression (batch gradient descent, L2) started from the rule-based prior. -> (weights, bias)."""
    n = len(X)
    if n == 0:
        return list(PRIOR_W), PRIOR_B
    w, b = list(PRIOR_W), PRIOR_B
    for _ in range(epochs):
        gw = [0.0] * len(w)
        gb = 0.0
        for xi, yi in zip(X, y):
            p = _sig(sum(a * x for a, x in zip(w, xi)) + b)
            e = p - yi
            for j, x in enumerate(xi):
                gw[j] += e * x
            gb += e
        for j in range(len(w)):
            w[j] -= lr * (gw[j] / n + l2 * (w[j] - PRIOR_W[j]))      # pull towards the prior, so a few leads can't flip everything
        b -= lr * gb / n
    return w, b


# ---------------- licence renewal risk ----------------
def renewal_risk(days_left, customer_licences=1, amount=0.0, active=True):
    """0..100 (higher = more likely to lapse / needs attention now)."""
    if not active:
        return 100.0, "already inactive"
    if days_left is None:
        return 10.0, "expiry set nei"
    if days_left < 0:
        return 95.0, f"{-days_left} din age expire hoyeche"
    base = 85 if days_left <= 7 else 65 if days_left <= 14 else 45 if days_left <= 30 else 25 if days_left <= 60 else 8
    loyal = min(customer_licences - 1, 3) * 7                # repeat customers renew more
    big = 6 if amount and amount >= 5000 else 0              # high-value renewals deserve earlier attention
    risk = max(0.0, min(100.0, base - loyal + big))
    why = f"{days_left} din baki" + (f", {customer_licences} ta licence ache (loyal)" if customer_licences > 1 else "")
    return risk, why


# ---------------- keyword clustering ----------------
def cluster_keywords(keywords, threshold=0.34):
    """Leader clustering on TF-IDF cosine. -> [{'label', 'keywords':[...]}] largest first."""
    kws = [k.strip() for k in keywords if k and k.strip()]
    kws = list(dict.fromkeys(kws))
    if not kws:
        return []
    toks = [retrieval.tokens(k) or [k.lower()] for k in kws]
    df = {}
    for t in toks:
        for w in set(t):
            df[w] = df.get(w, 0) + 1
    n = len(kws)

    def vec(t):
        tf = {}
        for w in t:
            tf[w] = tf.get(w, 0) + 1
        return {w: c * (math.log((n + 1) / (df[w] + 0.5)) + 1.0) for w, c in tf.items()}

    def cos(a, b):
        dot = sum(a[w] * b.get(w, 0) for w in a)
        na = math.sqrt(sum(x * x for x in a.values()))
        nb = math.sqrt(sum(x * x for x in b.values()))
        return dot / (na * nb) if na and nb else 0.0

    vecs = [vec(t) for t in toks]
    order = sorted(range(n), key=lambda i: -len(toks[i]))      # longer phrases become leaders first
    clusters = []                                               # {'idx': [...], 'centroid': {...}}
    for i in order:
        best, bs = None, 0.0
        for c in clusters:
            s = cos(vecs[i], c["centroid"])
            if s > bs:
                best, bs = c, s
        if best and bs >= threshold:
            best["idx"].append(i)
            for w, x in vecs[i].items():
                best["centroid"][w] = best["centroid"].get(w, 0) + x
        else:
            clusters.append({"idx": [i], "centroid": dict(vecs[i])})
    out = []
    for c in clusters:
        members = [kws[i] for i in sorted(c["idx"])]
        freq = {}
        for i in c["idx"]:
            for w in set(toks[i]):
                freq[w] = freq.get(w, 0) + 1
        top = sorted(freq, key=lambda w: (-freq[w], -len(w)))[:2]
        out.append({"label": " ".join(top) or members[0], "keywords": members})
    out.sort(key=lambda c: -len(c["keywords"]))
    return out


# ---------------- Bayesian A/B + budget split ----------------
def bayes_ab(a_succ, a_n, b_succ, b_n, draws=20000, rng=None, prior=(1.0, 1.0)):
    rng = rng or random.Random(12345)
    a1, b1 = prior[0] + a_succ, prior[1] + max(0, a_n - a_succ)
    a2, b2 = prior[0] + b_succ, prior[1] + max(0, b_n - b_succ)
    wins, lifts = 0, []
    for _ in range(draws):
        pa, pb = rng.betavariate(a1, b1), rng.betavariate(a2, b2)
        wins += pb > pa
        lifts.append((pb - pa) / pa if pa > 0 else 0.0)
    lifts.sort()
    p = wins / draws
    return {"p_b_better": p, "lift": sum(lifts) / draws, "lift_lo": lifts[int(0.025 * draws)], "lift_hi": lifts[int(0.975 * draws) - 1],
            "rate_a": a_succ / a_n if a_n else 0.0, "rate_b": b_succ / b_n if b_n else 0.0,
            "verdict": "B" if p >= 0.95 else "A" if p <= 0.05 else "keep testing"}


def thompson_split(arms, draws=4000, rng=None, floor=0.05):
    """arms: {name: (successes, trials)} -> {name: share of budget 0..1}. Share = P(arm is best), blended with an exploration floor."""
    rng = rng or random.Random(777)
    names = list(arms)
    if not names:
        return {}
    wins = {k: 0 for k in names}
    for _ in range(draws):
        best, bv = None, -1.0
        for k in names:
            s, t = arms[k]
            v = rng.betavariate(1 + s, 1 + max(0, t - s))
            if v > bv:
                best, bv = k, v
        wins[best] += 1
    raw = {k: wins[k] / draws for k in names}
    fl = min(floor, 1.0 / len(names))
    blended = {k: fl + (1 - fl * len(names)) * raw[k] for k in names}
    tot = sum(blended.values()) or 1.0
    return {k: v / tot for k, v in blended.items()}


def parse_arms(text):
    """'A 12/200, B 25/210' -> {'A': (12, 200), 'B': (25, 210)}"""
    arms = {}
    for part in re.split(r"[,\n;]+", text or ""):
        m = re.match(r"\s*(.+?)\s+(\d+)\s*/\s*(\d+)\s*$", part)
        if m:
            s, t = int(m.group(2)), int(m.group(3))
            if t >= s >= 0 and t > 0:
                arms[m.group(1).strip()] = (s, t)
    return arms
