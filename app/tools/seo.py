"""On-page SEO audit with plain HTTP + stdlib parsing (no extra dependency)."""
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
import httpx


class _P(HTMLParser):
    def __init__(s):
        super().__init__(); s.title = ""; s._t = False; s.meta = {}; s.h = {"h1": [], "h2": []}; s._h = None; s.imgs = 0; s.noalt = 0
        s.links = []; s.canon = None; s.ld = 0; s.robots = None; s.lang = None; s.og = set(); s.viewport = False; s.words = 0; s._skip = 0; s._ld = False
    def handle_starttag(s, tag, a):
        a = dict(a)
        if tag == "html": s.lang = a.get("lang")
        elif tag == "title": s._t = True
        elif tag == "meta":
            n = (a.get("name") or a.get("property") or "").lower()
            if n: s.meta[n] = a.get("content", "")
            if n == "viewport": s.viewport = True
            if n.startswith("og:"): s.og.add(n)
        elif tag in ("h1", "h2"): s._h = tag; s.h[tag].append("")
        elif tag == "img":
            s.imgs += 1
            if not (a.get("alt") or "").strip(): s.noalt += 1
        elif tag == "a" and a.get("href"): s.links.append(a["href"])
        elif tag == "link" and a.get("rel") == "canonical": s.canon = a.get("href")
        elif tag == "script":
            s._skip += 1
            if a.get("type") == "application/ld+json": s.ld += 1
        elif tag == "style": s._skip += 1
    def handle_endtag(s, tag):
        if tag == "title": s._t = False
        elif tag in ("h1", "h2"): s._h = None
        elif tag in ("script", "style") and s._skip: s._skip -= 1
    def handle_data(s, d):
        if s._t: s.title += d
        if s._h and s.h[s._h]: s.h[s._h][-1] += d
        if not s._skip: s.words += len(d.split())


def audit(url):
    if not url.startswith("http"):
        url = "https://" + url
    r = httpx.get(url, timeout=30, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 DreamOS-SEO"})
    p = _P(); p.feed(r.text)
    host = urlparse(str(r.url)).netloc
    internal = ext = 0
    for l in p.links:
        h = urlparse(urljoin(str(r.url), l)).netloc
        if not h or h == host: internal += 1
        else: ext += 1
    def get(path):
        try:
            x = httpx.get(urljoin(str(r.url), path), timeout=15, follow_redirects=True)
            return x.status_code, x.text[:2000]
        except Exception:
            return None, ""
    rc, rtxt = get("/robots.txt"); sc, _ = get("/sitemap.xml")
    title, desc = p.title.strip(), p.meta.get("description", "")
    issues = []
    if not title: issues.append("Title nai")
    elif not 25 <= len(title) <= 65: issues.append(f"Title length {len(title)} (ideal 30-60)")
    if not desc: issues.append("Meta description nai")
    elif not 70 <= len(desc) <= 165: issues.append(f"Meta description length {len(desc)} (ideal 120-160)")
    if len(p.h["h1"]) != 1: issues.append(f"H1 count {len(p.h['h1'])} (ekta-i thaka uchit)")
    if p.noalt: issues.append(f"{p.noalt}/{p.imgs} image e alt nai")
    if not p.canon: issues.append("Canonical tag nai")
    if not p.viewport: issues.append("Mobile viewport meta nai")
    if not p.lang: issues.append("<html lang> nai")
    if not p.ld: issues.append("Schema (JSON-LD) nai")
    if not p.og: issues.append("Open Graph tag nai (share preview)")
    if p.words < 300: issues.append(f"Content kom ({p.words} words)")
    if rc != 200: issues.append("robots.txt nai")
    if sc != 200: issues.append("sitemap.xml nai (default path e)")
    if "noindex" in (p.meta.get("robots", "")).lower(): issues.append("NOINDEX set — Google index korbe na!")
    if not str(r.url).startswith("https"): issues.append("HTTPS na")
    return {"url": str(r.url), "status": r.status_code, "bytes": len(r.content), "elapsed_s": round(r.elapsed.total_seconds(), 2), "title": title,
            "description": desc, "h1": p.h["h1"][:3], "h2_count": len(p.h["h2"]), "words": p.words, "images": p.imgs, "images_no_alt": p.noalt,
            "links_internal": internal, "links_external": ext, "canonical": p.canon, "lang": p.lang, "schema_blocks": p.ld,
            "og_tags": sorted(p.og), "robots_txt": rc, "sitemap": sc, "issues": issues}
