"""Marketing intelligence — two things Noman checks by hand today, now tracked over time:

1. Keyword rank tracker: watch where a site ranks on Google for given keywords, record the position every time it's checked, and show
   the trend (up / down / same) so you can see SEO actually working.
2. Competitor / page watch ("nojor"): snapshot a competitor's page (text + any prices/numbers on it), and on each re-check diff it so you
   get told when they change a price, launch something, or edit the page — including follower counts on a public social page.

Network fetch is pluggable (a `fetcher(url)->html`) so it runs on Noman's PC with httpx/browser and is unit-tested with mocks. Read-only:
it never posts, buys, or changes a competitor's site."""
import hashlib
import re
import time

from . import db

PRICE_RE = re.compile(r"(?:৳|Tk\.?|BDT|\$|₹|€|£)\s?\d[\d,]*(?:\.\d+)?|\b\d[\d,]{2,}(?:\.\d+)?\b")


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS rank_kw(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, site TEXT, keyword TEXT, ts REAL, UNIQUE(ws_id, site, keyword))")
    db.x("CREATE TABLE IF NOT EXISTS rank_hist(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, site TEXT, keyword TEXT, pos INTEGER, ts REAL)")
    db.x("CREATE TABLE IF NOT EXISTS pagewatch(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, url TEXT, label TEXT, last_hash TEXT, last_len INTEGER, last_prices TEXT, ts REAL, UNIQUE(ws_id, url))")
    db.x("CREATE TABLE IF NOT EXISTS pagewatch_hist(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, url TEXT, change TEXT, ts REAL)")


# ---------- shared fetch ----------
def _default_fetch(url):
    import httpx
    r = httpx.get(url, timeout=25, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 DreamOS/1.0"})
    return r.text


def _domain(site):
    s = re.sub(r"^https?://", "", (site or "").strip().lower()).split("/")[0]
    return s[4:] if s.startswith("www.") else s


# ---------- 1) keyword rank tracker ----------
def track(ws_id, site, keyword):
    ensure()
    site, keyword = _domain(site), (keyword or "").strip()
    if not site or not keyword:
        return "Site ar keyword duitoi dao: `rank track <site>: <keyword>`."
    db.x("INSERT OR IGNORE INTO rank_kw(ws_id, site, keyword, ts) VALUES(?,?,?,?)", (ws_id, site, keyword, time.time()))
    return f"✅ Track korbo: **{site}** — \"{keyword}\". `rank check` dile Google-e position mepe rakhbo, `rank {site}` e trend dekhabo."


def serp_position(html, site):
    """Find the first result position where `site`'s domain appears in a Google results page. -> int rank or None."""
    dom = _domain(site)
    # pull result URLs in order (google wraps them as /url?q= or plain https links in <a href>)
    hrefs = re.findall(r'href="(?:/url\?q=)?(https?://[^"&]+)', html or "")
    seen, pos = set(), 0
    for h in hrefs:
        d = _domain(h)
        if not d or d.endswith("google.com") or "gstatic" in d or "googleusercontent" in d:
            continue
        if d not in seen:
            seen.add(d)
            pos += 1
            if d == dom or d.endswith("." + dom) or dom.endswith("." + d):
                return pos
    return None


def check(ctx, fetcher=None):
    ensure()
    ws_id = getattr(ctx, "ws_id", 0)
    fetcher = fetcher or _default_fetch
    rows = db.q("SELECT site, keyword FROM rank_kw WHERE ws_id=?", (ws_id,))
    if not rows:
        return "Kono keyword track kora nei. `rank track <site>: <keyword>`."
    out, errs = [], 0
    for r in rows:
        try:
            html = fetcher("https://www.google.com/search?q=" + re.sub(r"\s+", "+", r["keyword"]) + "&num=50&hl=en")
            pos = serp_position(html, r["site"])
        except Exception:
            pos = None
            errs += 1
        db.x("INSERT INTO rank_hist(ws_id, site, keyword, pos, ts) VALUES(?,?,?,?,?)", (ws_id, r["site"], r["keyword"], pos or 0, time.time()))
        prev = db.q("SELECT pos FROM rank_hist WHERE ws_id=? AND site=? AND keyword=? AND pos>0 ORDER BY id DESC LIMIT 1 OFFSET 1",
                    (ws_id, r["site"], r["keyword"]), one=True)
        arrow = ""
        if pos and prev and prev["pos"]:
            arrow = " 🔼" if pos < prev["pos"] else (" 🔽" if pos > prev["pos"] else " ⏺")
        out.append(f"• \"{r['keyword']}\" → " + (f"#{pos}{arrow}" if pos else "top 50-e nei"))
    head = f"📊 Rank check ({len(rows)} keyword):\n"
    tail = ("\n\n⚠️ Google scrape block korle (sandbox / rate limit) kichu khali ashbe — Noman-er PC theke, ba browser diye cholbe."
            if errs else "")
    return head + "\n".join(out) + tail


def rank_report(ws_id, site):
    ensure()
    site = _domain(site)
    rows = db.q("SELECT DISTINCT keyword FROM rank_kw WHERE ws_id=? AND site=?", (ws_id, site))
    if not rows:
        return f"'{site}' er kono keyword track kora nei. `rank track {site}: <keyword>`."
    out = [f"📈 {site} — rank trend:"]
    for r in rows:
        hist = db.q("SELECT pos, ts FROM rank_hist WHERE ws_id=? AND site=? AND keyword=? ORDER BY id DESC LIMIT 5",
                    (ws_id, site, r["keyword"]))
        seq = " → ".join((f"#{h['pos']}" if h["pos"] else "–") for h in reversed(hist)) or "(ekhono check kora hoy ni)"
        out.append(f"• \"{r['keyword']}\": {seq}")
    return "\n".join(out) + "\n\n`rank check` dile notun maap nebe."


def untrack(ws_id, site):
    ensure()
    site = _domain(site)
    n = db.q("SELECT COUNT(*) c FROM rank_kw WHERE ws_id=? AND site=?", (ws_id, site), one=True)["c"]
    db.x("DELETE FROM rank_kw WHERE ws_id=? AND site=?", (ws_id, site))
    return f"'{site}' er {n} keyword track off korlam." if n else f"'{site}' track-e chilo na."


# ---------- 2) competitor / page watch ("nojor") ----------
def _snapshot(html):
    body = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html or "")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()
    prices = PRICE_RE.findall(text[:20000])
    h = hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]
    return h, len(text), sorted(set(prices))[:40]


def nojor_add(ctx, url, label="", fetcher=None):
    ensure()
    ws_id = getattr(ctx, "ws_id", 0)
    fetcher = fetcher or _default_fetch
    url = (url or "").strip()
    if not re.match(r"^https?://", url):
        url = "https://" + url
    try:
        h, ln, prices = _snapshot(fetcher(url))
    except Exception as ex:
        return f"'{url}' kholte parlam na: {str(ex)[:100]} (Noman-er PC theke cholbe)।"
    db.x("INSERT INTO pagewatch(ws_id, url, label, last_hash, last_len, last_prices, ts) VALUES(?,?,?,?,?,?,?) "
         "ON CONFLICT(ws_id, url) DO UPDATE SET label=excluded.label, last_hash=excluded.last_hash, last_len=excluded.last_len, last_prices=excluded.last_prices, ts=excluded.ts",
         (ws_id, url, label.strip(), h, ln, "\n".join(prices), time.time()))
    pr = (f", {len(prices)} ta price/number paisi" if prices else "")
    return f"👁 Nojor rakhlam: {label or url}{pr}. `nojor check` dile change dhorbo (price, notun content, follower count)।"


def nojor_check(ctx, fetcher=None):
    ensure()
    ws_id = getattr(ctx, "ws_id", 0)
    fetcher = fetcher or _default_fetch
    rows = db.q("SELECT * FROM pagewatch WHERE ws_id=?", (ws_id,))
    if not rows:
        return "Kono page-e nojor nei. `nojor <competitor-url> [: naam]`."
    changed, same, errs = [], 0, 0
    for r in rows:
        try:
            h, ln, prices = _snapshot(fetcher(r["url"]))
        except Exception:
            errs += 1
            continue
        name = r["label"] or r["url"]
        if h == r["last_hash"]:
            same += 1
            continue
        old_p = set((r["last_prices"] or "").split("\n")) - {""}
        new_p = set(prices)
        added, gone = sorted(new_p - old_p)[:8], sorted(old_p - new_p)[:8]
        bits = []
        if added:
            bits.append("notun number/price: " + ", ".join(added))
        if gone:
            bits.append("gayeb: " + ", ".join(gone))
        dl = ln - (r["last_len"] or 0)
        if not bits:
            bits.append(f"content poriborton (~{abs(dl)} akkhor {'beshi' if dl>0 else 'kom'})")
        msg = f"🔔 {name}: " + "; ".join(bits)
        changed.append(msg)
        db.x("INSERT INTO pagewatch_hist(ws_id, url, change, ts) VALUES(?,?,?,?)", (ws_id, r["url"], "; ".join(bits), time.time()))
        db.x("UPDATE pagewatch SET last_hash=?, last_len=?, last_prices=?, ts=? WHERE id=?",
             (h, ln, "\n".join(prices), time.time(), r["id"]))
    head = f"👁 Nojor check ({len(rows)} page): {len(changed)} change, {same} ekrokom" + (f", {errs} khola gelo na" if errs else "") + ".\n"
    return head + ("\n".join(changed) if changed else "Kono competitor change nei — shob same.")


def tick(notify, now=None):
    """Once a day: re-check every watched competitor page by itself and notify ONLY when something changed (price / content).
    Setting nojor_auto = 0 turns it off. Read-only fetches, same as `nojor check`."""
    now = now or time.time()
    if db.get_setting("nojor_auto", "1") == "0" or now - float(db.get_setting("nojor_last_tick", "0") or 0) < 20 * 3600:
        return 0
    db.set_setting("nojor_last_tick", str(now))
    ensure()
    n = 0
    for w in db.q("SELECT DISTINCT ws_id FROM pagewatch"):
        class _C:
            ws_id = w["ws_id"]
        out = nojor_check(_C())
        changes = [ln for ln in out.splitlines() if ln.startswith("🔔")]
        if changes:
            n += len(changes)
            try:
                notify("DreamOS — competitor bodleche", "\n".join(changes)[:900])
            except Exception:
                pass
    return n


def nojor_list(ws_id):
    ensure()
    rows = db.q("SELECT id, url, label, ts FROM pagewatch WHERE ws_id=? ORDER BY id", (ws_id,))
    if not rows:
        return "Kono page-e nojor nei. `nojor <url> [: naam]` diye competitor/price page add koro."
    out = ["👁 Nojor-e ache:"]
    for r in rows:
        out.append(f"#{r['id']} {r['label'] or r['url']}")
    return "\n".join(out) + "\n\n`nojor check` · `nojor del <#>`"


def nojor_del(ws_id, which):
    ensure()
    db.x("DELETE FROM pagewatch WHERE ws_id=? AND (id=? OR url=?)", (ws_id, (which if str(which).isdigit() else -1), which))
    return f"Nojor theke baad dilam: {which}."


def detect(text):
    m = re.match(r"^\s*rank\s+track\s+(\S+)\s*[:\-]\s*(.+)$", text, re.I)
    if m:
        return ("rank_track", m.group(1).strip(), m.group(2).strip())
    if re.match(r"^\s*rank\s+check\s*$", text, re.I):
        return ("rank_check",)
    m = re.match(r"^\s*rank\s+(?:untrack|stop|del)\s+(\S+)\s*$", text, re.I)
    if m:
        return ("rank_untrack", m.group(1).strip())
    m = re.match(r"^\s*(?:rank|ranks)\s+(\S+)\s*$", text, re.I)
    if m:
        return ("rank_report", m.group(1).strip())
    if re.match(r"^\s*nojor\s+check\s*$", text, re.I):
        return ("nojor_check",)
    m = re.match(r"^\s*nojor\s+(?:del|delete|remove|baad)\s+#?(\S+)\s*$", text, re.I)
    if m:
        return ("nojor_del", m.group(1).strip())
    if re.match(r"^\s*nojor(?:\s+list)?\s*$", text, re.I):
        return ("nojor_list",)
    m = re.match(r"^\s*nojor\s+(\S+)(?:\s*[:\-]\s*(.+))?\s*$", text, re.I)
    if m:
        return ("nojor_add", m.group(1).strip(), (m.group(2) or "").strip())
    return None
