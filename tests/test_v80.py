import time

from app import retrieval, semcache, loopguard, docs, db


# ---------- hybrid retrieval ----------
def test_tokens_multilang():
    t = retrieval.tokens("Ranking courses শিখো আরবি the")
    assert "rank" in t and "course" in t and "the" not in t
    assert any("শিখো" == w for w in t) and any("آ" <= w[0] <= "ۿ" or w == "আরবি" for w in t)


def test_bm25_prefers_relevant():
    docs_ = ["usb installer needs fat32 partition and rufus", "facebook ads need a strong hook", "random cooking recipe"]
    s = retrieval.bm25_scores("how to make usb installer", docs_)
    assert s[0] > s[1] and s[0] > s[2]


def test_rank_no_embeddings_falls_back_to_bm25():
    items = ["alpha beta", "usb installer fat32", "gamma delta"]
    out = retrieval.rank("usb installer", items, lambda x: x, embed_fn=lambda q: None)
    assert out and out[0] == "usb installer fat32"


def test_rank_dense_rescues_semantic_match():
    items = ["car automobile engine repair", "cooking pasta recipe", "usb stick boot"]
    vecs = {items[0]: [1, 0], items[1]: [0, 1], items[2]: [0.1, 0.9]}
    # query shares a word with item 2 (BM25) but is semantically about cars (dense)
    out = retrieval.rank("fix my vehicle boot", items, lambda x: x, emb_of=lambda x: vecs[x], embed_fn=lambda q: [1, 0], k=3)
    assert items[0] in out


def test_rrf():
    sc = retrieval.rrf([[0, 1, 2], [2, 0, 1]])
    assert sc[0] > sc[1]


def test_docs_retrieve_hybrid(tmp_path):
    p = tmp_path / "n.txt"
    p.write_text("Rufus writes the ISO to a FAT32 USB installer.\n\nFacebook ads convert with a clear offer and hook.\n\nSSD upgrade speeds Windows.")
    docs.add(40, str(p))
    hits = docs.retrieve(40, "usb installer rufus")
    assert hits and "Rufus" in hits[0]["chunk"]
    docs.clear(40)


# ---------- semantic cache ----------
def test_cache_exact_hit_and_ttl():
    db.set_setting("llm_cache", "on")
    semcache.clear()
    assert semcache.get(1, "research", "sys", "Hello  World") is None
    semcache.put(1, "research", "sys", "hello world", "ANSWER")
    assert semcache.get(1, "research", "sys", "Hello   World") == "ANSWER"      # normalised
    assert semcache.get(2, "research", "sys", "hello world") is None           # other workspace
    assert semcache.get(1, "research", "sys", "hello world", images=[{"b64": "x"}]) is None
    assert semcache.get(1, "review", "sys", "hello world") is None              # NEVER task
    db.x("UPDATE llm_cache SET ts=?", (time.time() - 99 * 3600,))
    assert semcache.get(1, "research", "sys", "hello world") is None            # expired
    db.set_setting("llm_cache", "off")


def test_cache_off_and_empty():
    db.set_setting("llm_cache", "off")
    semcache.put(1, "research", "s", "u", "A")
    assert semcache.get(1, "research", "s", "u") is None
    db.set_setting("llm_cache", "on")
    semcache.put(1, "research", "s", "u2", "   ")
    assert semcache.get(1, "research", "s", "u2") is None
    db.set_setting("llm_cache", "off")


def test_llm_uses_cache(monkeypatch):
    import app.agent as agent
    import app.providers as providers
    db.set_setting("llm_cache", "on")
    semcache.clear()
    calls = {"n": 0}
    monkeypatch.setattr(agent.router, "choose", lambda *a, **k: ("fake", None))

    def fake_call(p, system, msgs, ws_id, task):
        calls["n"] += 1
        return "ans", 1, 1, "fake", []
    monkeypatch.setattr(providers, "call_with_fallback", fake_call)
    monkeypatch.setattr(providers, "est_cost", lambda *a: 0)
    assert agent.llm(5, "s", "q", "research") == "ans"
    assert agent.llm(5, "s", "q", "research") == "ans"
    assert calls["n"] == 1
    assert agent.llm(5, "s", "q", "research", fresh=True) == "ans"
    assert calls["n"] == 2
    db.set_setting("llm_cache", "off")


def test_cache_commands():
    assert semcache.detect("cache") == ("cache", "stats")
    assert semcache.detect("cache clear") == ("cache", "clear")
    assert semcache.detect("cache off") == ("cache", "off")
    assert semcache.detect("cachet") is None
    assert "cache" in semcache.stats().lower()


# ---------- loop guard ----------
def test_loop_same_call_three_times():
    g = loopguard.LoopGuard()
    assert g.record("read", {"p": "a"}, "ok")[0] is None
    assert g.record("read", {"p": "a"}, "ok")[0] is None
    msg, stop = g.record("read", {"p": "a"}, "ok")
    assert msg and "LOOP" in msg and not stop


def test_loop_errors_and_hard_stop():
    g = loopguard.LoopGuard()
    stops = []
    for i in range(12):
        msg, stop = g.record("shell", {"cmd": str(i)}, "ERROR boom")
        stops.append(stop)
    assert any(stops)


def test_loop_alternation():
    g = loopguard.LoopGuard()
    res = []
    for n in range(4):
        res.append(g.record("a" if n % 2 == 0 else "b", {}, "ok")[0])
    assert res[-1] is not None


def test_no_false_positive_varied_calls():
    g = loopguard.LoopGuard()
    for i in range(10):
        msg, stop = g.record("read", {"p": i}, "ok")
        assert msg is None
