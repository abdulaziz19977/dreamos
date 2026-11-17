"""Agent regression benchmark — does every command still go where it should after an update?

  benchmark            run the routing cases now, show failures + what changed since the last run
  benchmark history    last runs (version, pass rate, speed)

DreamOS understands hundreds of commands through one long chain of pattern checks; adding a new command can silently steal an old one.
This runs a fixed set of real commands through the same router (no AI, no network, nothing executed — it only asks "which action would
this be?") and compares with the previous run, so a broken command shows up right after the update instead of the day you need it.
Cases where plain chat must stay plain chat (expected = none) are included too."""
import json
import re
import time
from pathlib import Path

from . import db

# (text, expected intent kind or None for "ordinary chat — no command")
CASES = [
    ("digest", "digest"), ("fleet health", "fleet_health"), ("fleet updates shopnow", "fleet_updates"), ("fleet update shopnow plugins", "fleet_update"),
    ("baseline create shopnow", "baseline_create"), ("baseline check all", "baseline_check"), ("baseline accept shopnow", "baseline_accept"),
    ("plugin test /tmp/my-plugin", "plugintest"), ("plugin test /tmp/my-plugin on staging1", "plugintest_live"), ("plugintest site add staging1", "plugintest_site"),
    ("arabic food 10", "arabic"), ("arabic seen", "arabic_seen"), ("arabic reset", "arabic_reset"),
    ("invoice pdf Rahim: Logo 5000", "invoice_pdf"), ("invoice pdf DLIT-2026-001", "invoice_regen"), ("invoice mark DLIT-2026-001 paid", "invoice_mark"),
    ("reconcile ~/Downloads/bkash.csv", "reconcile"), ("changelog /tmp/repo", "changelog"), ("changelog /tmp/repo since v1.0.0", "changelog"),
    ("docs add /tmp/faq.pdf", "docs_add"), ("ask docs: what is the refund policy", "docs_ask"),
    ("recipe add morning: digest", "recipe_save"), ("rank track shop.com: panjabi", "rank_track"), ("nojor https://competitor.com", "nojor_add"),
    ("proposal Rahim: shop website", "proposal"), ("metric add sales 120", "metric_add"), ("anomalies", "anomalies"), ("lead score", "lead_score"),
    ("renewals", "renewals"), ("ab test: A 12/200, B 25/210", "ab_test"), ("best 3: write an ad", "bestofn"), ("bandit", "bandit"), ("cache", "cache"),
    ("siteguard scan shopnow", "sg_scan"), ("release /tmp/plug minor: new widget", "release"), ("licence add DreamCart Rahim 5000", "lic_add"),
    ("lead add Karim: wants demo", "lead_add"), ("quote Rahim 5000 for logo", "quote"), ("dashboard", "dashboard"), ("wp list", "wp_list"), ("q run", "q_run"),
    ("bujhao /tmp/project", "explain"),
    # must stay ordinary chat
    ("hello how are you", None), ("what is the capital of France", None), ("arabic is a language that I really want to learn properly someday", None),
    ("tell me a joke about cats", None), ("write a poem about rain", None),
]
EXTRA = [  # added in later versions: (text, kind). Kept separate so the base list stays comparable.
    ("export leads", "export"), ("export invoices csv", "export"), ("draft reply: apnar software-er dam koto?", "reply_draft"),
    ("draft reply whatsapp: license key pai nai", "reply_draft"), ("benchmark", "benchmark"), ("benchmark history", "benchmark_history"),
]


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS bench_hist(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, version TEXT, total INTEGER, passed INTEGER, ms REAL, fails TEXT)")


def version():
    try:
        return (Path(__file__).resolve().parent.parent / "packaging" / "VERSION").read_text().strip()
    except Exception:
        return "?"


def run_cases(detect, cases=None):
    """-> (results list[(text, expected, got, ok)], total_ms)"""
    res, t0 = [], time.time()
    for text, exp in (cases if cases is not None else CASES + EXTRA):
        try:
            it = detect(text)
            got = it[0] if it else None
        except Exception as ex:
            got = f"ERROR:{type(ex).__name__}"
        res.append((text, exp, got, got == exp))
    return res, (time.time() - t0) * 1000


def last_run():
    ensure()
    return db.q("SELECT * FROM bench_hist ORDER BY id DESC LIMIT 1", one=True)


def record(res, ms):
    ensure()
    fails = [{"t": t, "exp": e, "got": g} for t, e, g, ok in res if not ok]
    db.x("INSERT INTO bench_hist(ts,version,total,passed,ms,fails) VALUES(?,?,?,?,?,?)",
         (time.time(), version(), len(res), sum(1 for r in res if r[3]), ms, json.dumps(fails, ensure_ascii=False)))


def render(res, ms, prev):
    total, ok = len(res), sum(1 for r in res if r[3])
    out = [f"🧪 Routing benchmark v{version()} — {ok}/{total} thik ({100 * ok // max(total, 1)}%), {ms:.0f} ms"]
    bad = [r for r in res if not r[3]]
    for t, e, g, _ in bad[:15]:
        out.append(f"❌ `{t}` → {g or 'chat'} (howa uchit: {e or 'chat'})")
    if prev:
        pf = {f["t"] for f in json.loads(prev["fails"] or "[]")}
        now_bad = {r[0] for r in bad}
        new, fixed = sorted(now_bad - pf), sorted(pf - now_bad)
        if new:
            out.append(f"\n🔻 Notun bhanga (ager bar thik chilo, ekhon na): {len(new)} — " + "; ".join(f"`{x}`" for x in new[:8]))
        if fixed:
            out.append(f"🔺 Thik hoyeche: {len(fixed)}")
        out.append(f"(ager run: v{prev['version']}, {prev['passed']}/{prev['total']}, {prev['ms']:.0f} ms)")
        if prev["ms"] and ms > prev["ms"] * 2.5 and ms > 400:
            out.append("🐢 Router ager cheye onek slow — notun regex-e catastrophic backtracking thakte pare.")
    if not bad:
        out.append("✅ Shob command thik jaygay jachhe.")
    return "\n".join(out)


def run(ctx=None, detect=None):
    if detect is None:
        from . import agent
        detect = agent.detect
    prev = last_run()
    res, ms = run_cases(detect)
    record(res, ms)
    return render(res, ms, prev)


def history():
    ensure()
    rows = db.q("SELECT * FROM bench_hist ORDER BY id DESC LIMIT 10")
    if not rows:
        return "Ekhono benchmark chalano hoy ni. `benchmark` likho."
    return "🧪 Benchmark history:\n" + "\n".join(f"• {time.strftime('%d %b %H:%M', time.localtime(r['ts']))} v{r['version']}: {r['passed']}/{r['total']} · {r['ms']:.0f} ms" for r in rows)


def detect(text):
    if re.match(r"^\s*benchmark\s*$", text, re.I):
        return ("benchmark",)
    if re.match(r"^\s*benchmark\s+history\s*$", text, re.I):
        return ("benchmark_history",)
    return None
