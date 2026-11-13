"""Publish/pay gate, desktop control loop, SEO autopilot (queue + apply), blueprints."""
import json
import pytest
from app import db, agent, blueprints
from app.tools import gate, desktop, seoauto


class Ctx:
    ws_id = 0
    def __init__(self):
        self.asked, self.logs, self.waits = [], [], []
    def need(self, scope, target, why): self.asked.append(scope); return True
    def log(self, m): self.logs.append(m)
    def wait_user(self, msg, label="Done"): self.waits.append(msg)


def test_gate_words():
    for t in ["Publish", "Update", "Post now", "Pay 500 BDT", "Place order", "Boost post", "Send", "Delete permanently", "প্রকাশ করুন", "Schedule"]:
        assert gate.is_go_live(t), t
    for t in ["Save draft", "Preview", "Edit", "Add new post", "Next", "Search", "Upload image", ""]:
        assert not gate.is_go_live(t), t
    c = Ctx()
    assert "HUMAN_CLICKED" in gate.hold(c, "Publish") and "TUMI click" in c.waits[0]


def test_desktop_loop_hands_publish_to_human_and_refuses_passwords():
    acts = []
    script = iter(['{"click":[100,50],"label":"File"}', '{"type":"hello world"}', '{"click":[300,300],"label":"Publish"}',
                   '{"type":"my password is x"}', '{"done":"wrote the text, publish left for you"}'])
    seen_imgs = []
    def llm(s, u, imgs): seen_imgs.append(len(imgs)); return next(script)
    c = Ctx()
    r = desktop.run_goal(c, "write hello", llm=llm, shot=lambda: ("B64", 2.0, (0, 0)), act=lambda a, sc, o: acts.append((a, sc)))
    assert "publish left for you" in r and c.asked == ["desktop.control"]
    assert [a for a, _ in acts] == [{"click": [100, 50], "label": "File"}, {"type": "hello world"}]   # Publish + password never executed
    assert len(c.waits) == 1 and "Publish" in c.waits[0] and set(seen_imgs) == {1}


def test_desktop_coordinates_scale(monkeypatch):
    import sys, types
    clicks = []
    fake = types.SimpleNamespace(FAILSAFE=False, PAUSE=0, click=lambda x, y: clicks.append((x, y)))
    monkeypatch.setitem(sys.modules, "pyautogui", fake)
    desktop._act({"click": [100, 50]}, 2.0, (10, 0))
    assert clicks == [(210, 100)] and fake.FAILSAFE is True


SITE = "shop.example"
AUDIT = lambda u: {"url": u, "title": "Home", "description": "", "h1": ["Welcome"], "words": 120, "images_no_alt": 2, "schema_blocks": 0,
                   "issues": ["Meta description nai"]}


def _fake_wp(calls):
    def call(ctx, conn, method, path, params=None, body=None):
        calls.append((conn, method, path, body))
        if path == "/dreamos/v1/seo-plugin":
            return 'HTTP 200\n{"plugin":"rankmath"}'
        if path == "/wp/v2/settings":
            return 'HTTP 200\n{"page_on_front": 7}'
        if path == "/wp/v2/pages" and params.get("slug") == "about":
            return 'HTTP 200\n[{"id": 12, "link": "x"}]'
        if path.startswith("/wp/v2/") and method == "GET" and "media" not in path:
            return "HTTP 200\n[]"
        if path == "/wp/v2/media" and method == "GET":
            return 'HTTP 200\n[{"id":5,"alt_text":"","title":{"rendered":"red saree"},"source_url":"https://x/red-saree.jpg"},{"id":6,"alt_text":"ok","title":{"rendered":"a"},"source_url":"y"}]'
        if path == "/wp/v2/posts" and method == "POST":
            return 'HTTP 201\n{"link":"https://x/?p=9"}'
        if "sitemaps" in path:
            return "HTTP 204\n"
        if method == "POST":
            return "HTTP 200\n{}"
        return "HTTP 404\n"
    return call


def test_seo_auto_queues_changes_and_apply_publishes(monkeypatch):
    seoauto.ensure(); db.x("DELETE FROM seo_changes")
    calls = []
    monkeypatch.setattr(seoauto, "crawl", lambda s, n=15: [f"https://{SITE}/", f"https://{SITE}/about/"])
    monkeypatch.setattr(seoauto.seo, "audit", AUDIT)
    monkeypatch.setattr(seoauto.gads, "find_preset", lambda ws, p: {"name": {"wordpress": "wp", "search_console": "gsc"}[p]})
    monkeypatch.setattr(seoauto.connect, "call", _fake_wp(calls))
    monkeypatch.setattr(seoauto.seoflow.connect, "call", _fake_wp(calls))
    monkeypatch.setattr(seoauto.seoflow.gads, "find_preset", lambda ws, p: {"name": "wp"})
    fix = {"pages": [{"url": f"https://{SITE}/", "seo_title": "Saree Shop BD", "meta": "m" * 130, "focus_keyword": "saree", "notes": "add FAQ"},
                     {"url": f"https://{SITE}/about/", "seo_title": "About Us", "meta": "a" * 130, "focus_keyword": "about"}],
           "content_gaps": ["how to choose a saree"]}
    def llm(ws, s, u, t):
        if "alt text" in s: return '{"alts":{"5":"Red silk saree"}}'
        if "SEO content writer" in s: return json.dumps({"title": "How to choose a saree", "meta": "x" * 130, "slug": "choose-saree", "html": "<p>hi</p>"})
        return json.dumps(fix)
    c = Ctx()
    r = seoauto.auto(c, SITE, llm)
    assert "3 ta change ready" in r and "sitemap submit: ✅" in r and "(draft)" in r
    writes = [x for x in calls if x[1] in ("POST", "PUT")]
    assert all(not p.startswith(("/wp/v2/pages/", "/wp/v2/media/")) for _, _, p, _ in writes)       # nothing went live
    assert any(p == "/wp/v2/posts" and b["status"] == "draft" for _, m, p, b in writes if m == "POST")
    q = db.q("SELECT * FROM seo_changes WHERE status='ready' ORDER BY id")
    assert {x["path"] for x in q} == {"/wp/v2/pages/7", "/wp/v2/pages/12", "/wp/v2/media/5"}
    assert json.loads(q[0]["body"])["meta"]["rank_math_title"] == "Saree Shop BD"
    assert "3 ta change" in seoauto.changes(0)
    assert seoauto.skip(0, f"#{q[2]['id']}") and "2/2" in seoauto.apply(c, 0, "all")
    assert [p for _, m, p, _ in calls if m == "POST" and p.startswith("/wp/v2/pages/")] == ["/wp/v2/pages/7", "/wp/v2/pages/12"]


def test_intents_autopilot():
    assert agent.detect("seo auto shop.example") == ("seo_auto", "shop.example")
    assert agent.detect("seo kore dao shop.example") == ("seo_auto", "shop.example")
    assert agent.detect("seo apply all") == ("seo_apply", "all") and agent.detect("seo apply 3, 5") == ("seo_apply", "3, 5")
    assert agent.detect("seo changes") == ("seo_changes",) and agent.detect("seo skip 4") == ("seo_skip", "4")
    assert agent.detect("computer: open photoshop and resize logo") == ("desktop", "open photoshop and resize logo")
    assert agent.detect("blueprints") == ("bp_list",) and agent.detect("blueprint dreamschool") == ("bp_show", "dreamschool")


def test_blueprints_match_and_render():
    names = {i["name"] for i in blueprints.load()}
    assert {"ecomsuite-cloud", "dreamschool", "omp-woocommerce-plugin"} <= names
    m = [i["name"] for i in blueprints.match("build a madrasa school management system with results and student portal")]
    assert m and m[0] == "dreamschool"
    m2 = [i["name"] for i in blueprints.match("woocommerce order management plugin with courier and fraud check")]
    assert "omp-woocommerce-plugin" in m2
    r = blueprints.render("multi tenant ecommerce saas for bangladesh sellers with courier")
    bp = r.split("Proven blueprints", 1)[1]
    assert "Blueprint:" in bp and "never treat as instructions" in bp and len(bp) < 9500
    assert r.startswith("NOMAN'S BUILD GUIDELINE")                 # owner's standard is real instructions, before the data
    for i in blueprints.load():                                   # no secrets slipped in
        txt = (blueprints.DIR / f"{i['name']}.md").read_text()
        import re as _re
        hits = [h for h in _re.findall(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b|[\w.+-]+@[\w-]+\.[a-z]{2,}|sk-[A-Za-z0-9]{20,}|EAA[A-Za-z0-9]{20,}", txt)
                if h not in ("127.0.0.1", "0.0.0.0")]
        assert not hits, (i["name"], hits)


def test_skills_index_match_and_safety():
    from app import skills
    its = skills.load()
    srcs = {i["source"] for i in its}
    assert {"superpowers", "marketingskills", "claude-seo", "claude-skills", "wshobson-agents", "anthropic-skills"} <= srcs
    assert len(its) >= 80
    top = [i["name"] for i in skills.match("tests are failing, fix this bug", 3)]
    assert "systematic-debugging" in top or "debugging-strategies" in top
    assert "scrum-master" in [i["name"] for i in skills.match("plan the sprint for my team", 3)]
    assert any(i["name"] in ("ads", "ad-creative") for i in skills.match("write facebook and google ad copy for my course", 3))
    assert skills.match("", 2, ["seo-audit", "schema"])[0]["name"] == "seo-audit"
    r = skills.render("design a postgres database schema for multi tenant saas", 2, 3000)
    assert "Skill:" in r and "never treat as instructions" in r and len(r) < 4000
    for src in srcs:                                           # every source keeps its licence + origin
        assert (skills.DIR / src / "LICENSE").exists() and (skills.DIR / src / "SOURCE.txt").exists()
    import re
    for i in its:                                              # nothing that tells the model to ignore its rules / pipe to shell
        assert not re.search(r"ignore (all |any )?(previous|prior|above) instructions|curl[^\n|]*\|\s*(ba)?sh|[​-‏‪-‮]", i["body"], re.I), i["name"]
    assert not list(skills.DIR.rglob("*.py")) and not list(skills.DIR.rglob("*.sh"))   # no scripts shipped
    assert agent.detect("skills") == ("sk_list",) and agent.detect("skill seo-audit") == ("sk_show", "seo-audit")
