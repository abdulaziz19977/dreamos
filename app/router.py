"""Task classifier + model router. Learns from 👍/👎 feedback and respects per-workspace budgets."""
import re
from . import db, providers

KEYWORDS = {
    "action": r"\b(publish|post kor|delete|deploy|send|pathao|mushe|live kor|taka pathao|boost)\b|publish|deploy|delete",
    "code": r"\b(code|plugin|php|python|laravel|wordpress|woocommerce|api|bug|fix|function|sql|html|css|javascript|react|saas|app banao|website banao|theme)\b",
    "ads": r"\b(ad|ads|meta ad|facebook ad|campaign|creative|audience|funnel|copy|headline|reel|script)\b|বিজ্ঞাপন",
    "research": r"\b(research|competitor|market|compare|trend|khuje|browse|search)\b",
    "strategy": r"\b(plan|strategy|roadmap|architecture|pricing|proposal|brief)\b",
    "report": r"\b(report|sell|sales|order|stock|summary|aj koita|ajker obosta)\b",
    "image": r"\b(image|banner|poster|thumbnail|logo|photo)\b",
    "video": r"\b(video|reel edit|shorts|animation)\b",
    "write": r"\b(reply|likho|likhe|follow ?up|description|caption|email|notes?|message|draft|repurpose|content)\b",
}

# preference order per task type (first available + best feedback wins)
PREFS = {
    "code": ["claude", "openai", "gemini", "local"],
    "ads": ["claude", "gemini", "openai", "local"],
    "strategy": ["claude", "gemini", "openai", "local"],
    "research": ["claude", "gemini", "openai", "local"],
    "report": ["gemini", "local", "openai", "claude"],
    "image": ["gemini", "openai", "claude", "local"],
    "video": ["gemini", "openai", "claude", "local"],
    "action": ["claude", "gemini", "openai", "local"],
    "simple": ["local", "gemini", "openai", "claude"],
    "write": ["claude", "gemini", "openai", "local"],
}


def classify(text: str) -> str:
    t = text.lower()
    for k in ["action", "code", "ads", "research", "strategy", "report", "image", "video", "write"]:
        if re.search(KEYWORDS[k], t):
            return k
    return "simple" if len(t) < 80 else "write"


def classify_smart(text: str, ws_id=0) -> str:
    """Keyword classify first; if 'router_ai'=1 and the text is long/ambiguous, ask the cheapest model (costs a few tokens)."""
    base = classify(text)
    if db.get_setting("router_ai", "0") != "1" or base not in ("write", "simple") or len(text) < 60:
        return base
    for p in ("local", "cloud", "gemini", "openai", "claude"):
        if providers.available(p, ws_id):
            try:
                out, it, ot = providers.call(p, "Classify the user's request into ONE word from: code, ads, research, strategy, report, image, video, write, simple. "
                                             "Reply with that single word only.", [{"role": "user", "content": text[:600]}], ws_id)
                w = out.strip().lower().split()[0].strip(".,'\"")
                db.x("INSERT INTO usage(ts,ws_id,model,in_tok,out_tok,cost) VALUES(?,?,?,?,?,?)",
                     (__import__("time").time(), ws_id, p, it, ot, providers.est_cost(p, it, ot)))
                if w in PREFS:
                    return w
            except Exception:
                pass
            break
    return base


def feedback_bonus(task_type, provider):
    r = db.q("SELECT AVG(score) a, COUNT(*) n FROM feedback WHERE task_type=? AND model=?", (task_type, provider), one=True)
    if r and r["n"] >= 3 and r["a"] is not None:
        return r["a"]  # -1..+1
    return 0.0


def choose(task_type, ws_id, need_vision=False):
    """Return (provider|None, reason). None => demo mode (nothing connected)."""
    over_budget = False
    ws = db.q("SELECT monthly_budget FROM workspaces WHERE id=?", (ws_id,), one=True)
    if ws and db.month_spend(ws_id) >= ws["monthly_budget"]:
        over_budget = True
    order = list(PREFS.get(task_type, PREFS["write"]))
    if "cloud" not in order:   # open cloud model (Kimi/DeepSeek/Qwen via OpenAI-compatible API): after Claude by default, first if cloud_first=1
        if db.get_setting("cloud_first", "0") == "1" and task_type != "action":
            order.insert(0, "cloud")
        else:
            order.insert(order.index("claude") + 1 if "claude" in order else 0, "cloud")
    if "cloud" in order and "gemini" in order and db.get_setting("cloud_first", "0") != "1":
        # free stack: Gemini writes the best Bangla, so it goes before the free cloud slots — except code when a coding slot
        # (Z.ai GLM) is connected: then the free coder works first and Gemini's free quota is kept for chat
        try:
            from . import cloudslots
            ss = cloudslots.slots(ws_id)       # only DreamOS-known presets (free stack, Muse …): their roles decide; your own custom model keeps its place
            free = bool(ss) and all("roles" in cloudslots.PRESETS.get(x.get("preset") or "", {}) and cloudslots.PRESETS[x["preset"]]["roles"] for x in ss)
            coder = task_type == "code" and any(cloudslots.role(s, "code") <= 1 for s in cloudslots.slots(ws_id))
        except Exception:
            free, coder = False, False
        ci, gi = order.index("cloud"), order.index("gemini")
        if not free:
            pass                                    # your own (paid) cloud model keeps its place: after Claude, before Gemini
        elif coder and ci > gi:
            order.remove("cloud"); order.insert(order.index("gemini"), "cloud")
        elif not coder and ci < gi:
            order.remove("cloud"); order.insert(order.index("gemini") + 1, "cloud")
    cands = [p for p in order if providers.available(p, ws_id) and (not need_vision or providers.vision(p))]
    cands = providers.healthy_first(cands)
    main = db.get_setting("main_provider", "auto")      # top-bar "Main AI": you picked one AI for everything
    if main in cands and not over_budget and not providers.is_busy(main):
        return main, f"task={task_type}; tumi Main AI hishebe {providers.PROVIDERS[main]['label']} bechhe niyechho"
    if len(cands) > 1:      # saver brain: the strong (expensive) model only plans + reviews, never the everyday work
        try:
            from . import quality
            if quality.saver_on(ws_id):
                sp = quality.strong_provider(ws_id)
                rest = [p for p in cands if p != sp]
                cands = rest or cands
        except Exception:
            pass
    if "local" in cands and len(cands) > 1 and providers.local_is_slow():
        cands = [p for p in cands if p != "local"] + ["local"]     # slow CPU-only local model: use it only as a backup
    if not cands:
        return None, f"কোনো provider connected নেই → demo mode (task: {task_type}; ideal: {order[0]})"
    if over_budget:
        cheap = [p for p in ["local", "cloud", "gemini", "openai", "claude"] if p in cands]
        return cheap[0], "monthly budget শেষ → সবচেয়ে সস্তা model"
    # preference rank, nudged by learned feedback
    scored = []
    for i, p in enumerate(cands):
        scored.append((i - feedback_bonus(task_type, p) * 1.5, p))
    scored.sort()
    best = scored[0][1]
    why = f"task={task_type}; preference+feedback অনুযায়ী {providers.PROVIDERS[best]['label']}"
    try:
        from . import bandit
        if bandit.enabled() and len(scored) > 1 and task_type not in bandit.NEVER:
            pick = bandit.pick(task_type, [p for _, p in scored])
            if pick and pick != best:
                best, why = pick, f"task={task_type}; bandit: shikha onujayi shosta+bhalo {providers.PROVIDERS[pick]['label']}"
    except Exception:
        pass
    return best, why
