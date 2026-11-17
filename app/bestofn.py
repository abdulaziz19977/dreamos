"""Best-of-N with a judge — for the work that matters (proposals, ad copy, scripts, important replies), DreamOS writes N independent
drafts, then a judge model picks the strongest against the task, and optionally merges one good idea from the others. You pay for N
drafts + 1 judge call, so it is used on demand (`best 3: <task>`) and by `proposal` when setting `best_of_n` >= 2.

Drafts bypass the cache (fresh=True) and each gets a different angle so they are genuinely different. The judge sees the drafts in a
shuffled order (removes position bias) and its pick is mapped back. If the judge fails, the longest complete draft wins."""
import json
import random
import re

ANGLES = [
    "Take the most direct, no-fluff approach.",
    "Lead with the customer's outcome and emotion; make it vivid and specific.",
    "Be structured and thorough: cover every requirement, with concrete numbers/examples.",
    "Use a fresh, unexpected angle, but stay accurate and on-brief.",
    "Be concise and punchy; cut everything that does not sell or explain.",
]

JUDGE_SYS = ("You are a strict senior editor. You get a TASK and several candidate DRAFTS (labelled by number). Pick the single best one: "
             "meets every requirement, accurate (nothing invented), clear, persuasive, right language/tone. Reply with ONE JSON object only: "
             '{"best": <number>, "reason": "one short line", "steal": "optional: one concrete strength of another draft worth adding, or empty"}')


def _call(llm, ws_id, system, user, task, fresh=True):
    try:
        return llm(ws_id, system, user, task, fresh=fresh)
    except TypeError:                      # a plain llm(ws_id, sys, user, task) without the fresh kwarg (tests / wrappers)
        return llm(ws_id, system, user, task)


def generate(ws_id, system, user, task="write", n=3, llm=None, rng=None):
    """-> (best_text, info dict). info: {n, picked, reason, drafts}"""
    if llm is None:
        from . import agent
        llm = agent.llm
    n = max(1, min(int(n or 1), 5))
    rng = rng or random
    drafts = []
    for i in range(n):
        s = system if n == 1 else system + f"\n\nVARIANT {i + 1}/{n}: {ANGLES[i % len(ANGLES)]}"
        t = (_call(llm, ws_id, s, user, task) or "").strip()
        if t:
            drafts.append(t)
    if not drafts:
        return "", {"n": 0, "picked": None, "reason": "kono draft pelam na", "drafts": []}
    if len(drafts) == 1:
        return drafts[0], {"n": 1, "picked": 0, "reason": "ekta-i draft", "drafts": drafts}
    order = list(range(len(drafts)))
    rng.shuffle(order)                                       # judge sees them shuffled
    shown = "\n\n".join(f"=== DRAFT {k + 1} ===\n{drafts[i][:3500]}" for k, i in enumerate(order))
    pick, reason, steal = None, "", ""
    raw = ""
    try:
        from . import quality
        raw = quality.ask_strong(ws_id, JUDGE_SYS, f"TASK:\n{user[:2500]}\n\n{shown}", "strategy") or ""
    except Exception:
        raw = ""
    if not raw:
        raw = _call(llm, ws_id, JUDGE_SYS, f"TASK:\n{user[:2500]}\n\n{shown}", "judge") or ""
    try:
        m = re.search(r"\{.*\}", raw, re.S)
        d = json.loads(m.group(0))
        k = int(d.get("best")) - 1
        if 0 <= k < len(order):
            pick = order[k]
        reason, steal = str(d.get("reason", ""))[:200], str(d.get("steal", ""))[:300]
    except Exception:
        pick = None
    if pick is None:
        pick = max(range(len(drafts)), key=lambda i: len(drafts[i]))
        reason = "judge uttor dey ni — shobcheye puro draft nilam"
    best = drafts[pick]
    if steal.strip():
        merged = _call(llm, ws_id, "Improve the DRAFT by adding ONLY the named strength. Keep everything else identical. Return the full text only.",
                       f"DRAFT:\n{best}\n\nADD THIS STRENGTH (from another draft): {steal}", task)
        if merged and len(merged) > 0.7 * len(best):
            best = merged.strip()
            reason += " (+ onno draft-er ekta bhalo idea jora holo)"
    return best, {"n": len(drafts), "picked": pick + 1, "reason": reason, "drafts": drafts}


def run(ctx, n, task, llm=None):
    ws_id = getattr(ctx, "ws_id", 0)
    sys_ = ("You are Noman's expert writer at DreamLance IT. Do the task fully and well, ready to use. Match the language of the task (Banglish ok). "
            "Never invent facts or prices that were not given.")
    text, info = generate(ws_id, sys_, task, "write", n, llm)
    if not text:
        return "Kono draft banate parlam na — AI connect ache kina dekho."
    return (text + f"\n\n[[details]]\n🏆 {info['n']} ta draft theke #{info['picked']} bachha holo: {info['reason']}")


def detect(text):
    m = re.match(r"^\s*(?:best|bon|best of)\s*(\d)?\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("bestofn", int(m.group(1) or 3), m.group(2).strip())
    return None
