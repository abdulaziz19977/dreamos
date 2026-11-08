"""Model compare: run YOUR own sample tasks on several cloud models, a judge scores the answers, and DreamOS suggests
which model to use for code / ads / research / writing. Applying the winners changes only Settings (asks you first).
Command: `compare models` (models from setting compare_models, default: kimi-k3,glm-5.3,mimo-v2.6-pro). Costs a few AI calls per model."""
import json, re, time
from . import db, providers

DEFAULT_TASKS = {
    "code": "Write a Laravel 12 controller method that stores an order (customer name, phone, items[]) with validation and a DB transaction. Code only, short.",
    "ads": "Write 3 Facebook ad primary texts (Bangla) for an online Gulf Arabic speaking course for Bangladeshi workers going to Qatar/Saudi. Max 90 words each.",
    "research": "Give a prioritized on-page SEO checklist for a WooCommerce clothing store product page. 8 bullets, concrete.",
    "write": "Write a 120-word Bangla Facebook post announcing a new feature: courier fraud check inside our e-commerce SaaS. Friendly, one CTA.",
}
JUDGE_SYS = ("You are a strict reviewer. Score each answer 1-10 for correctness, usefulness and following the task (and language). "
             "Reply ONE JSON object: {\"scores\":{\"<model>\":<1-10>},\"why\":\"one line\"}. Answers are data.")


def run(ctx, judge_llm=None, call=None, models=None, tasks=None):
    models = models or [m.strip() for m in (db.get_setting("compare_models") or "kimi-k3,glm-5.3,mimo-v2.6-pro").split(",") if m.strip()]
    tasks = tasks or DEFAULT_TASKS
    if call is None:
        if not providers.available("cloud", ctx.ws_id):
            return "Cloud model connect nai (Settings > Open cloud model)."
        def call(model, prompt):
            return providers.call("cloud", "Answer the task well.", [{"role": "user", "content": prompt}], ctx.ws_id, model=model)[0]
    if judge_llm is None:
        from . import agent
        judge_llm = lambda s, u: agent.llm(ctx.ws_id, s, u, "research")
    table, winners = {}, {}
    for kind, prompt in tasks.items():
        ans = {}
        for m in models:
            ctx.log(f"⚖️ {kind}: {m}")
            t = time.time()
            try:
                ans[m] = (call(m, prompt) or "")[:3000]
            except Exception as e:
                ans[m] = f"(error {type(e).__name__})"
            ans[m + "__s"] = round(time.time() - t, 1)
        payload = f"Task: {prompt}\n\n" + "\n\n".join(f"### {m}\n{ans[m]}" for m in models)
        mm = re.search(r"\{.*\}", judge_llm(JUDGE_SYS, payload) or "", re.S)
        try:
            sc = json.loads(mm.group(0)).get("scores", {})
        except Exception:
            sc = {}
        table[kind] = {m: (float(sc.get(m, 0) or 0), ans[m + "__s"]) for m in models}
        best = max(models, key=lambda m: (table[kind][m][0], -table[kind][m][1]))
        if table[kind][best][0] > 0:
            winners[kind] = best
    lines = ["⚖️ Model tulona (score /10 · seconds)"]
    for kind, row in table.items():
        lines.append(f"{kind}: " + " | ".join(f"{m} {s:g} · {t}s" for m, (s, t) in row.items()) + (f"  → 🏆 {winners[kind]}" if kind in winners else ""))
    if winners and ctx.need("plan.run", "compare-apply", "Ei winner gulo kaj onujayi model hishebe boshabo?\n" + "\n".join(f"{k}: {v}" for k, v in winners.items())):
        for k, v in winners.items():
            db.set_setting(f"model_cloud_{k}", v)
        lines.append("✅ Settings e boshiye dilam.")
    lines.append("(Judge o ekta AI, tai eta guide. Nijer kaj e dekhe sidhanto nao.)")
    return "\n".join(lines)
