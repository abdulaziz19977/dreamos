"""Hybrid retrieval for DreamOS — BM25 (keyword, works offline, Bangla/Arabic/English aware) fused with dense embeddings (when an
embedding model is reachable) by Reciprocal Rank Fusion, then a light proximity/phrase rerank. Pure Python, no extra packages.

    rank(query, items, text_of, emb_of=None, embed_fn=None, k=6)  -> top-k items

Used by `ask docs`. Falls back to BM25 + rerank alone when there is no embedding model, so it never gets worse than keyword search."""
import math
import re

STOP = set("the a an and or of to in is are was for on at by it this that with as be from your you our we i "
           "ki ke ar o er te ta eta kono kore hoy ache na".split())
_TOK = re.compile(r"[a-z0-9]+|[؀-ۿ]+|[ঀ-৿]+")


def tokens(text):
    out = []
    for w in _TOK.findall((text or "").lower()):
        if w in STOP or len(w) < 2:
            continue
        out.append(w)
        # cheap stemming so "ranking"/"ranks" and "courses"/"course" meet; Arabic/Bangla untouched
        if w.isascii():
            for suf in ("ing", "ed", "es", "s"):
                if w.endswith(suf) and len(w) - len(suf) >= 3 and not (suf == "s" and w.endswith("ss")):
                    out.append(w[:-len(suf)])
                    if suf == "es":
                        out.append(w[:-1])          # courses -> course
                    break
    return out


def bm25_scores(query, docs, k1=1.4, b=0.75):
    """docs: list[str] -> list[float] BM25 score per doc."""
    qt = set(tokens(query))
    toks = [tokens(d) for d in docs]
    n = len(docs)
    if not n or not qt:
        return [0.0] * n
    avg = (sum(len(t) for t in toks) / n) or 1.0
    df = {}
    for t in toks:
        for w in set(t) & qt:
            df[w] = df.get(w, 0) + 1
    scores = []
    for t in toks:
        tf = {}
        for w in t:
            if w in qt:
                tf[w] = tf.get(w, 0) + 1
        s = 0.0
        for w, f in tf.items():
            idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
            s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * len(t) / avg))
        scores.append(s)
    return scores


def cosine(a, b):
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def rrf(rank_lists, k=60):
    """Reciprocal Rank Fusion over several ranked lists of indices -> {index: score}."""
    out = {}
    for lst in rank_lists:
        for pos, idx in enumerate(lst):
            out[idx] = out.get(idx, 0.0) + 1.0 / (k + pos + 1)
    return out


def rerank_bonus(query, text):
    """Small boost for an exact phrase hit and for query terms appearing close together."""
    q = (query or "").lower().strip()
    t = (text or "").lower()
    bonus = 0.0
    if len(q) > 6 and q in t:
        bonus += 0.02
    qt = [w for w in tokens(query) if w.isascii() or True][:6]
    pos = []
    for w in qt:
        i = t.find(w)
        if i >= 0:
            pos.append(i)
    if len(pos) >= 2 and (max(pos) - min(pos)) < 200:
        bonus += 0.01
    return bonus


def rank(query, items, text_of, emb_of=None, embed_fn=None, k=6, candidates=30):
    """Return the top-k items for the query. emb_of(item)->vector|None may fill/cache embeddings lazily; embed_fn(text)->vector|None."""
    if not items:
        return []
    texts = [text_of(i) for i in items]
    sparse = bm25_scores(query, texts)
    order = sorted(range(len(items)), key=lambda i: -sparse[i])
    cand = [i for i in order[:candidates] if sparse[i] > 0]
    dense_order = []
    qv = embed_fn(query) if embed_fn else None
    if qv:
        pool = list(dict.fromkeys(cand + order[:candidates]))
        sims = {}
        for i in pool:
            v = emb_of(items[i]) if emb_of else None
            if v and len(v) == len(qv):
                sims[i] = cosine(qv, v)
        dense_order = sorted(sims, key=lambda i: -sims[i])
        dense_order = [i for i in dense_order if sims[i] > 0.3]
    if not cand and not dense_order:
        return []
    fused = rrf([cand, dense_order] if dense_order else [cand])
    for i in fused:
        fused[i] += rerank_bonus(query, texts[i])
    best = sorted(fused, key=lambda i: -fused[i])[:k]
    return [items[i] for i in best]
