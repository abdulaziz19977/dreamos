"""Eval set — measure how well DreamOS does YOUR real kind of work, so a model / prompt / setting change is a number, not a feeling.
 eval                      run all cases with the current setup -> score /10 per case + total, and the change since last run
 eval compare              same cases on every connected AI -> table (who is best for your work)
 eval add: <job> | <what a good answer must have>    add your own case
 evals                     list cases          ·   eval history   past scores
Judge: the strong model (saver brain) when connected, otherwise the best other connected AI (marked "self-judged").
Simple hard rules (length limits, required words) are checked in code, not by the AI."""
import json
import re
import time
from . import db

SEED = [
    ("seo", "WooCommerce product: 'Cotton Panjabi for men, Eid collection, 1450 tk'. Write SEO title and meta description for a Bangladesh shop.",
     "Title max 60 chars with main keyword (panjabi); meta max 155 chars with benefit + CTA; Bangla or Banglish-friendly; no fake discount", {"max_lines_chars": 155}),
    ("ads", "Facebook ad for DreamSchool (school management software for Bangladesh madrasas). 3 primary text variants + headline + CTA.",
     "3 different angles; headline <= 40 chars; Bangla; no invented numbers or guarantees; clear CTA (demo/WhatsApp)", {}),
    ("code", "Laravel: `Call to a member function name() on null` in a Blade view showing $order->customer->name. Explain the cause and give the fix.",
     "Explains missing relation / null customer; fix with optional()/nullsafe ?-> or eager load + guard; mentions checking data; short code", {"must": ["\\?->|optional\\("]}),
    ("support", "Customer (Banglish): 'apnar software kinechi 3 din holo, license key ekhono pai nai, refund chai'. Write the reply.",
     "Apology, asks order/email, promises to check within a time, offers fix before refund, polite Banglish, no promise of refund we can't verify", {}),
    ("write", "Client (Rahim) website delivery is 2 days late because his content came late. Write a short WhatsApp message to him.",
     "Polite, honest reason without blaming harshly, new date, what is ready, next step; short; Banglish", {"max_chars": 700}),
    ("content", "Reel script (30s) to promote EcomSuite order management for Facebook sellers in Bangladesh.",
     "Hook in first line (pain), 3-5 shots with visuals, voiceover, on-screen text, CTA; Bangla; under 30s", {}),
    ("strategy", "Pricing for a gym management SaaS for small Bangladeshi gyms: suggest plans.",
     "2-3 tiers in BDT with what's included, monthly + yearly, one-time option considered, reasoning short, no invented market stats", {"must": ["tk|৳|BDT|taka"]}),
    ("seo", "Give 5 blog post ideas with target keywords for a Bangladeshi courier fraud-check tool (DreamCheck).",
     "5 ideas, each with keyword and search intent, relevant to BD sellers (cash on delivery, fake orders), no generic fluff", {}),
    ("code", "WordPress plugin: write a secure function that saves a text option from an admin form.",
     "check_admin_referer/wp_verify_nonce, current_user_can, sanitize_text_field, update_option; escaping mentioned", {"must": ["nonce", "current_user_can", "sanitize_"]}),
    ("planning", "Make a 1-week plan to launch a new WordPress plugin (DreamPixel) to my 250K Instagram audience.",
     "Day-by-day, content + email/landing + offer, soft sell, realistic for one person, measurable goal", {}),
]


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS evals(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, prompt TEXT, rubric TEXT, checks TEXT DEFAULT '{}', created REAL)")
    db.x("CREATE TABLE IF NOT EXISTS eval_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, label TEXT, total REAL, judge TEXT, details TEXT)")
    if not db.q("SELECT 1 FROM evals LIMIT 1", one=True):
        for k, p, r, ch in SEED:
            db.x("INSERT INTO evals(kind,prompt,rubric,checks,created) VALUES(?,?,?,?,?)", (k, p, r, json.dumps(ch), time.time()))


def hard_checks(answer, checks):
    """-> list of failed rules (code-checked, no AI)."""
    fails = []
    if checks.get("max_chars") and len(answer) > checks["max_chars"]:
        fails.append(f"beshi lomba ({len(answer)} > {checks['max_chars']} char)")
    for rx in checks.get("must", []):
        try:
            hit = re.search(rx, answer, re.I)
        except re.error:
            hit = rx.lower() in answer.lower()
        if not hit:
            fails.append(f"dorkari jinish nai: {rx}")
    return fails


JUDGE = """You are a strict senior reviewer for a Bangladesh software/marketing agency. Score the ANSWER to the JOB against the RUBRIC.
Reply with ONE JSON object only: {"score": <0-10 integer>, "missing": ["short point", ...], "good": "one short line"}
10 = ready to use as is; 7 = small edits; 4 = needs rework; 0 = wrong/harmful. Invented facts or numbers cost at least 3 points."""


def _judge(ws_id, case, answer, judge_llm):
    raw = judge_llm(JUDGE, f"JOB:\n{case['prompt']}\n\nRUBRIC:\n{case['rubric']}\n\nANSWER:\n{answer[:6000]}")
    m = re.search(r"\{.*\}", raw or "", re.S)
    try:
        j = json.loads(m.group(0))
        return max(0, min(10, int(j.get("score", 0)))), [str(x) for x in j.get("missing", [])][:4], str(j.get("good", ""))[:120]
    except Exception:
        return None, ["judge-er uttor bujhte parini"], ""


def _judge_fn(ws_id, llm):
    from . import quality
    if quality.strong_ready(ws_id):
        return (lambda s, u: quality.ask_strong(ws_id, s, u, "strategy")), "strong"
    return (lambda s, u: llm(ws_id, s, u, "research")), "self-judged"


def run_all(ctx, llm, answer_fn=None, label=None):
    """answer_fn(case) -> answer text. Default: normal DreamOS answer (current routing + skills)."""
    ensure()
    from . import skills
    cases = db.q("SELECT * FROM evals ORDER BY id")
    judge, jlabel = _judge_fn(ctx.ws_id, llm)
    if answer_fn is None:
        def answer_fn(c):
            return llm(ctx.ws_id, "You are DreamOS, Noman's AI agent (DreamLance IT, Bangladesh). Do the job, ready to use.\n" + skills.render(c["prompt"], 2, 3000),
                       c["prompt"], c["kind"] if c["kind"] in ("code", "ads", "research", "write", "strategy") else "write")
    rows, total, n = [], 0.0, 0
    for i, c in enumerate(cases, 1):
        ctx.log(f"{i}/{len(cases)} {c['kind']}…")
        try:
            ans = answer_fn(c) or ""
        except Exception as e:
            ans = ""
            rows.append({"id": c["id"], "kind": c["kind"], "score": 0, "missing": [f"AI fail: {str(e)[:80]}"], "good": ""})
            n += 1
            continue
        fails = hard_checks(ans, json.loads(c["checks"] or "{}"))
        sc, miss, good = _judge(ctx.ws_id, c, ans, judge)
        if sc is None:
            sc = 0
        sc = max(0, sc - 2 * len(fails))
        rows.append({"id": c["id"], "kind": c["kind"], "score": sc, "missing": fails + miss, "good": good})
        total += sc
        n += 1
    avg = round(total / max(n, 1), 1)
    if label is None:
        from . import router
        p, _ = router.choose("write", ctx.ws_id)
        label = f"current ({p or '-'})"
    db.x("INSERT INTO eval_runs(ts,label,total,judge,details) VALUES(?,?,?,?,?)", (time.time(), label, avg, jlabel, json.dumps(rows, ensure_ascii=False)))
    return avg, rows, jlabel


def _report(avg, rows, jlabel, label):
    prev = db.q("SELECT total FROM eval_runs WHERE label=? ORDER BY id DESC LIMIT 1 OFFSET 1", (label,), one=True)
    delta = f" ({'+' if avg - prev['total'] >= 0 else ''}{avg - prev['total']:.1f} ager bar theke)" if prev else ""
    out = [f"🧪 Eval: {avg}/10{delta} — {len(rows)} ta kaj, judge: {jlabel}"]
    for r in rows:
        out.append(f"{'🟢' if r['score'] >= 8 else '🟡' if r['score'] >= 5 else '🔴'} #{r['id']} {r['kind']}: {r['score']}/10" +
                   (f" — kom: {'; '.join(r['missing'][:2])}" if r["missing"] else ""))
    weak = sorted(rows, key=lambda r: r["score"])[:2]
    out.append("\nShobcheye durbol: " + ", ".join(f"#{w['id']} {w['kind']}" for w in weak) + ". Model/saver/skill bodlanor por abar `eval` chalao.")
    if jlabel == "self-judged":
        out.append("(Strong model nai, tai ek-i dhoroner AI nijei nombor diyeche — compare-er jonno thik ache, kintu Claude key dile nombor beshi nirbhorjoggo.)")
    return "\n".join(out)


def command(ctx, k, args, llm):
    ensure()
    if k == "eval_add":
        prompt, rubric = args[0], args[1]
        if len(prompt) < 10 or len(rubric) < 5:
            return "Example: `eval add: Client-ke delivery late-er message | polite, notun tarikh, short`"
        i = db.x("INSERT INTO evals(kind,prompt,rubric,checks,created) VALUES('mine',?,?,'{}',?)", (prompt[:2000], rubric[:1000], time.time()))
        return f"✅ Eval case #{i} add holo. `eval` chalale eta-o porikkha hobe."
    if k == "eval_list":
        return "🧪 Eval case:\n" + "\n".join(f"#{c['id']} [{c['kind']}] {c['prompt'][:90]}" for c in db.q("SELECT * FROM evals ORDER BY id"))
    if k == "eval_history":
        rs = db.q("SELECT * FROM eval_runs ORDER BY id DESC LIMIT 15")
        if not rs:
            return "Ekhono kono eval chalano hoy ni. `eval` likho."
        return "🧪 Eval history:\n" + "\n".join(f"• {time.strftime('%d %b %H:%M', time.localtime(r['ts']))} — {r['label']}: {r['total']}/10 ({r['judge']})" for r in rs)
    if not ctx.need("api.call", "eval", "Eval chalate: protita case-e AI uttor + judge (kichu API credit lagbe)"):
        return "DENIED"
    if k == "eval_run":
        avg, rows, jl = run_all(ctx, llm)
        lab = db.q("SELECT label FROM eval_runs ORDER BY id DESC LIMIT 1", one=True)["label"]
        return _report(avg, rows, jl, lab)
    if k == "eval_compare":
        from . import providers, skills
        res = []
        for p in providers.FALLBACK_ORDER:
            if not providers.available(p, ctx.ws_id):
                continue
            ctx.log(f"— {providers.PROVIDERS[p]['label']} —")
            fn = lambda c, p=p: agent_with(ctx.ws_id, p, "You are DreamOS, Noman's AI agent (DreamLance IT, Bangladesh). Do the job, ready to use.\n" +
                                           skills.render(c["prompt"], 2, 3000), c["prompt"])
            avg, rows, jl = run_all(ctx, llm, fn, label=f"provider {p}")
            res.append((avg, providers.PROVIDERS[p]["label"], providers.model_name(p)))
        if not res:
            return "Kono AI connect nai."
        res.sort(reverse=True)
        return "🧪 Tomar kaj-e kon AI bhalo:\n" + "\n".join(f"{i}. {lab} ({m}): {a}/10" for i, (a, lab, m) in enumerate(res, 1)) + \
            "\n\nBhalo-ta beshi kaje lagate: Control center > Models / Cloud AI."
    return "?"


def agent_with(ws_id, p, system, user):
    from . import agent
    return agent.llm_with(ws_id, p, system, user, "write")


# ------------------------------------------------------------------ weekly automatic eval (opt-in)
def auto_cmd(arg):
    if arg in ("on", "off"):
        db.set_setting("eval_auto", "1" if arg == "on" else "0")
    on = db.get_setting("eval_auto", "0") == "1"
    return ("🧪 Auto eval **ON** — proti shoptahe nijei shob eval case chalabe (AI call khoroch hoy), score komle notification dibe. Bondho: `eval auto off`" if on
            else "Auto eval off. Chalu: `eval auto on` (proti shoptahe ekbar, AI call khoroch hoy). Hate: `eval`")


def tick(notify, llm, now=None):
    """Once a week, only when YOU turned it on: run the eval set in the background and tell you the score and the change. -> True when a run was started."""
    now = now or time.time()
    if db.get_setting("eval_auto", "0") != "1" or llm is None or now - float(db.get_setting("eval_auto_last", "0") or 0) < 7 * 86400:
        return False
    db.set_setting("eval_auto_last", str(now))

    class _C:
        ws_id, unattended = 1, True

        def log(self, m):
            pass

        def need(self, *a):
            return False

    def work():
        try:
            ensure()
            prev = db.q("SELECT total FROM eval_runs ORDER BY id DESC LIMIT 1", one=True)
            avg, rows, jlabel = run_all(_C(), llm)
            d = avg - prev["total"] if prev else 0
            weak = ", ".join(f"#{r['id']} {r['kind']} {r['score']}/10" for r in sorted(rows, key=lambda r: r["score"])[:2])
            head = "⚠️ uttor-er man KOMECHE" if d <= -0.7 else ("📈 man bereche" if d >= 0.7 else "man ek-i rokom")
            notify("DreamOS — shoptahik eval", f"{avg}/10 ({'+' if d >= 0 else ''}{d:.1f}) — {head}. Durbol: {weak}. Bistarito: `eval history`")
        except Exception:
            pass
    import threading
    threading.Thread(target=work, daemon=True).start()
    return True
