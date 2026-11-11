"""Saver brain — near top-model quality at low cost.
Idea: the expensive model (Claude Opus / Fable, or any 'strong' model) never writes the long text. It only
 1) PLANS: a short blueprint (few hundred output tokens), and
 2) REVIEWS: reads the cheap model's draft and returns a short list of precise fixes.
A cheap cloud model (DeepSeek / Qwen / Kimi / Groq / Gemini Flash ...) writes the draft and applies the fixes.
Everyday chat and bulk work never touch the strong model (router excludes it in saver mode).
Strong spend has its own monthly cap (setting strong_budget, USD); when it runs out DreamOS keeps working with
cheap-model self-review only, and says so.
Settings: quality_mode auto|on|off, strong_provider auto|claude|openai, strong_model, strong_budget, price_strong "in,out" USD/1M."""
import json
import re
import time
from . import db, providers

DEFAULT_STRONG = {"claude": "claude-opus-5-5", "openai": ""}
DEFAULT_PRICE = {"claude": (4.0, 20.0)}      # rough USD per 1M tokens; set price_strong from the provider's price page


def strong_provider(ws_id=0):
    pref = db.get_setting("strong_provider", "auto")
    for p in ([pref] if pref in ("claude", "openai", "gemini", "cloud") else ["claude", "openai"]):
        if providers.available(p, ws_id):
            return p
    return None


def strong_model(p):
    return db.get_setting("strong_model", "") or DEFAULT_STRONG.get(p) or providers.model_name(p)


def cheap_providers(ws_id=0):
    sp = strong_provider(ws_id)
    return [p for p in providers.FALLBACK_ORDER if p != sp and providers.available(p, ws_id)]


def saver_on(ws_id=0):
    """Saver mode is active when there is a strong model AND at least one cheaper model to do the bulk work."""
    mode = db.get_setting("quality_mode", "auto")
    if mode == "off":
        return False
    return bool(strong_provider(ws_id)) and bool(cheap_providers(ws_id))


def budget():
    try:
        return float(db.get_setting("strong_budget", "5") or 5)
    except ValueError:
        return 5.0


def strong_spend(ws_id=None):
    start = time.time() - 30 * 86400
    r = db.q("SELECT COALESCE(SUM(cost),0) s FROM usage WHERE model LIKE 'strong:%' AND ts>?", (start,), one=True)
    return float(r["s"] or 0)


def _price(p):
    over = db.get_setting("price_strong", "")
    try:
        a, b = (float(x) for x in over.split(","))
        return a, b
    except Exception:
        return DEFAULT_PRICE.get(p) or providers.PROVIDERS[p]["price"]


def strong_ready(ws_id=0):
    p = strong_provider(ws_id)
    if not p or db.get_setting("quality_mode", "auto") == "off":
        return None
    if strong_spend() >= budget():
        return None
    return p, strong_model(p)


def ask_strong(ws_id, system, user, task="strategy"):
    """One call to the strong model, counted against strong_budget. Returns text or None (not available / over budget / failed)."""
    sr = strong_ready(ws_id)
    if not sr:
        return None
    p, model = sr
    try:
        text, it, ot = providers.call(p, system, [{"role": "user", "content": user}], ws_id, task, model=model)
    except Exception as e:
        db.set_setting("strong_last_error", f"{time.strftime('%d %b %H:%M')} {model}: {str(e)[:150]}")
        return None
    db.set_setting("strong_last_error", "")
    a, b = _price(p)
    db.x("INSERT INTO usage(ts,ws_id,model,in_tok,out_tok,cost) VALUES(?,?,?,?,?,?)",
         (time.time(), ws_id, f"strong:{p}:{model}"[:60], it, ot, (it * a + ot * b) / 1e6))
    return (text or "").strip() or None


PLAN_SYS = """You are the senior expert. Do NOT write the final text. Write a compact BLUEPRINT (max 220 words) a junior writer will follow:
structure / sections in order, the key points and angle for each, exact facts to use, and 3 mistakes to avoid. Bullet points only."""

REVIEW_SYS = """You are the senior reviewer. Compare the DRAFT with the TASK, the rules and the checklist. Reply with ONE JSON object only:
{"ok": true|false, "fixes": ["precise instruction: what to change, where, to what"]}
Max 6 fixes, most important first. Only real problems: wrong or invented facts, missing required parts, broken rules or limits,
weak hook/CTA, unclear language. If it is good enough, return {"ok": true, "fixes": []}."""

FIX_SYS = """Apply EVERY fix below to the draft. Keep everything else. Return the full corrected text only, no commentary."""


def _fixes(raw):
    m = re.search(r"\{.*\}", raw or "", re.S)
    try:
        j = json.loads(m.group(0))
        return bool(j.get("ok")), [str(f).strip() for f in j.get("fixes", []) if str(f).strip()][:6]
    except Exception:
        return True, []


def smart(ws_id, system, user, task="write", llm=None, checklist=""):
    """-> (text, info). llm(ws_id, system, user, task) is the cheap writer (agent.llm by default, which in saver mode never picks the strong model)."""
    if llm is None:
        from . import agent
        llm = agent.llm
    info = {"plan": False, "review": "none", "fixes": 0, "strong": False}
    strong = strong_ready(ws_id) is not None
    brief = f"TASK RULES:\n{system[:6000]}\n\nTASK:\n{user[:9000]}"
    plan = ask_strong(ws_id, PLAN_SYS, brief, "strategy") if strong else None
    if plan:
        info["plan"] = info["strong"] = True
    draft = (llm(ws_id, system + ("\n\nSENIOR EXPERT BLUEPRINT (follow it):\n" + plan if plan else ""), user, task) or "").strip()
    if not draft:
        return "", info
    review_in = f"{brief}\n\nCHECKLIST:\n{checklist or '(use the rules)'}\n\nDRAFT:\n{draft[:12000]}"
    raw = ask_strong(ws_id, REVIEW_SYS, review_in, "strategy") if strong else None
    if raw:
        info["review"], info["strong"] = "strong", True
    else:
        try:
            raw = llm(ws_id, REVIEW_SYS, review_in, "research")
            info["review"] = "self"
        except Exception:
            raw = None
    ok, fixes = _fixes(raw)
    if fixes and not ok:
        try:
            fixed = (llm(ws_id, system + "\n\n" + FIX_SYS, f"FIXES:\n- " + "\n- ".join(fixes) + f"\n\nDRAFT:\n{draft}", task) or "").strip()
            if len(fixed) > len(draft) * 0.4:
                draft, info["fixes"] = fixed, len(fixes)
        except Exception:
            pass
    return draft, info


def status(ws_id=0):
    sp = strong_provider(ws_id)
    cheap = cheap_providers(ws_id)
    lab = lambda p: providers.PROVIDERS[p]["label"]
    lines = ["🧠 Saver brain (kom khoroche top-model quality)"]
    if not sp:
        lines.append("• Strong model nai: Claude (ba OpenAI) key dile plan + review oi model kore, lekhar kaj cheap model kore.")
    else:
        lines.append(f"• Strong: {lab(sp)} — {strong_model(sp)} (shudhu plan + review, lomba lekha na)")
    lines.append("• Cheap writer: " + (", ".join(lab(p) for p in cheap) if cheap else "nai — Control center > Cloud AI te DeepSeek/Qwen/Groq slot add koro"))
    lines.append(f"• Mode: {'ON' if saver_on(ws_id) else 'OFF'} (setting: {db.get_setting('quality_mode', 'auto')})")
    lines.append(f"• Strong khoroch (30 din): ${strong_spend():.2f} / ${budget():.2f}" + ("  ⚠️ budget shesh, ekhon shudhu self-review" if strong_spend() >= budget() else ""))
    err = db.get_setting("strong_last_error", "")
    if err:
        lines.append(f"• ⚠️ Shesh strong call fail: {err} (model naam / key / credit dekho)")
    lines.append("Bodlate: `saver budget 10`, `saver model claude-fable-5-1`, `saver off`, `saver on`.  Bhalo uttor chaile: `deep: <proshno>`")
    return "\n".join(lines)


def command(arg):
    a = (arg or "").strip()
    m = re.match(r"^budget\s+(\d+(?:\.\d+)?)$", a, re.I)
    if m:
        db.set_setting("strong_budget", m.group(1))
        return f"✅ Strong model budget: ${m.group(1)} / mash.\n\n" + status()
    m = re.match(r"^model\s+([\w.\-/:]+)$", a, re.I)
    if m:
        db.set_setting("strong_model", m.group(1))
        return f"✅ Strong model: {m.group(1)}\n\n" + status()
    if a.lower() in ("on", "off", "auto"):
        db.set_setting("quality_mode", "auto" if a.lower() == "on" else a.lower())
        return status()
    return status()
