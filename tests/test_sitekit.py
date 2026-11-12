"""DreamOS Site Kit: AI plans the content, DreamOS renders a professional site from its own design system."""
import json
from pathlib import Path
from app import design, sitebuilder
from app.tools import sitecheck

SPEC = {"brand": "Rahim <Fashion>", "tagline": "Eid collection", "lang": "en", "palette": "rose", "font": "serif",
        "contact": {"phone": "01700000000", "whatsapp": "01700000000", "email": "a@b.com"},
        "pages": [{"slug": "index", "sections": [
            {"type": "hero", "title": "New Eid collection", "highlight": "Eid", "text": "Cotton panjabi", "cta": {"label": "Shop", "href": "#products"}, "visual": "shop"},
            {"type": "features", "title": "Why us", "items": [{"icon": "truck", "title": "Fast", "text": "2 days"}] * 3},
            {"type": "products", "title": "Popular", "items": [{"name": "Panjabi", "price": "1250", "text": "Soft"}]},
            {"type": "testimonials", "title": "Reviews", "items": [{"quote": "Great", "name": "Rina", "role": "Dhaka"}]},
            {"type": "faq", "title": "FAQ", "items": [{"q": "COD?", "a": "Yes"}]},
            {"type": "nonsense"}, {"type": "contact", "title": "Contact"}]}]}


def test_render_one_page_site_is_clean(tmp_path):
    pages = design.render_site(json.loads(json.dumps(SPEC)), tmp_path)
    assert pages == ["index.html"]
    issues, n = sitecheck.static_check(str(tmp_path))
    assert n == 1 and not issues, issues
    h = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Rahim &lt;Fashion&gt;" in h and "<Fashion>" not in h                   # escaped
    assert 'href="#products"' in h and ">Products<" in h and ">FAQ<" in h      # menu made from the sections
    assert "https://wa.me/8801700000000" in h and "SAMPLE reviews" in h and "৳ 1250" not in h and "$ 1250" in h
    assert (tmp_path / "assets/css/style.css").stat().st_size > 10000 and (tmp_path / "docs/site.json").is_file()


def test_multi_page_bangla(tmp_path):
    spec = {"brand": "রহিম", "lang": "bn", "palette": "nope", "pages": [
        {"slug": "index", "nav": "হোম", "sections": [{"type": "hero", "title": "ঈদ", "text": "x"}]},
        {"slug": "contact", "nav": "যোগাযোগ", "title": "যোগাযোগ", "sections": [{"type": "contact", "title": "কথা বলুন"}]}]}
    assert design.render_site(spec, tmp_path) == ["index.html", "contact.html"]
    c = (tmp_path / "contact.html").read_text(encoding="utf-8")
    assert 'lang="bn"' in c and "Hind+Siliguri" in c and 'href="contact.html" aria-current="page"' in c and "<h1>" in c
    assert not sitecheck.static_check(str(tmp_path))[0]


def test_build_plans_renders_reviews_and_revises(tmp_path, monkeypatch):
    calls = []
    def llm(ws, system, user, task="research", images=None):
        calls.append(task)
        if task == "vision":
            return '{"score": 6, "issues": ["hero text too long -> shorten"]}' if calls.count("vision") == 1 else '{"score": 9, "issues": []}'
        spec = json.loads(json.dumps(SPEC))
        if "CHANGE REQUEST" in user:
            spec["pages"][0]["sections"][0]["text"] = "Short"
        return json.dumps(spec)
    monkeypatch.setattr(sitebuilder, "screenshots", lambda t: [("desktop", b"jpg"), ("mobile", b"jpg")])
    class Ctx:
        ws_id = 0
        def log(self, m): pass
    rep = sitebuilder.build_website(Ctx(), tmp_path, "kapor dokan website", llm, {"name": "X"})
    assert "6/10" in rep and "9/10" in rep and "sample" in rep and (tmp_path / "docs/preview-desktop.jpg").is_file()
    assert json.loads((tmp_path / "docs/site.json").read_text(encoding="utf-8"))["pages"][0]["sections"][0]["text"] == "Short"
    assert calls.count("vision") == 2


def test_site_update_and_detect(tmp_path, monkeypatch):
    design.render_site(json.loads(json.dumps(SPEC)), tmp_path)
    def llm(ws, system, user, task="research", images=None):
        s = json.loads(user.split("CURRENT SPEC:\n", 1)[1]); s["palette"] = "emerald"; return json.dumps(s)
    monkeypatch.setattr(sitebuilder, "screenshots", lambda t: [])
    class Ctx:
        ws_id = 0
        def need(self, *a): return True
    out = sitebuilder.update(Ctx(), str(tmp_path), "green color", llm)
    assert "update holo" in out and "#059669" in (tmp_path / "index.html").read_text(encoding="utf-8")
    assert sitebuilder.detect(r"site update D:\Work\shop: hero lekha bodlao") == ("site_update", r"D:\Work\shop", "hero lekha bodlao")
    assert sitebuilder.detect("site update ~/x - phone 017") == ("site_update", "~/x", "phone 017")
