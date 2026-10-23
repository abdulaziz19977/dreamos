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
    for k in ["action", "code", "ads", "research", "strategy", "report", "image", "video"]:
        if re.search(KEYWORDS[k], t):
            return k
    return "simple" if len(t) < 80 else "write"


def feedback_bonus(task_type, provider):
    r = db.q("SELECT AVG(score) a, COUNT(*) n FROM feedback WHERE task_type=? AND model=?", (task_type, provider), one=True)
    if r and r["n"] >= 3 and r["a"] is not None:
        return r["a"]  # -1..+1
    return 0.0


def choose(task_type, ws_id):
    """Return (provider|None, reason). None => demo mode (nothing connected)."""
    over_budget = False
    ws = db.q("SELECT monthly_budget FROM workspaces WHERE id=?", (ws_id,), one=True)
    if ws and db.month_spend(ws_id) >= ws["monthly_budget"]:
        over_budget = True
    order = PREFS.get(task_type, PREFS["write"])
    cands = [p for p in order if providers.available(p)]
    if not cands:
        return None, f"কোনো provider connected নেই → demo mode (task: {task_type}; ideal: {order[0]})"
    if over_budget:
        cheap = [p for p in ["local", "gemini", "openai", "claude"] if p in cands]
        return cheap[0], "monthly budget শেষ → সবচেয়ে সস্তা model"
    # preference rank, nudged by learned feedback
    scored = []
    for i, p in enumerate(cands):
        scored.append((i - feedback_bonus(task_type, p) * 1.5, p))
    scored.sort()
    best = scored[0][1]
    why = f"task={task_type}; preference+feedback অনুযায়ী {providers.PROVIDERS[best]['label']}"
    return best, why
