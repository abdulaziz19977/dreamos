"""Smart chat — makes DreamOS's normal chat think more like a strong assistant (Noman: "tomar chat-er moto advance").

What it adds on top of the old chat (which answered everything in 1-3 lines from the last 10 messages):
 1. Adaptive depth    simple question -> short answer; hard question (why / how / compare / plan / debug) -> a complete, structured answer.
 2. Think first       the prompt makes the model work out what Noman really wants, state an assumption instead of asking, and say
                      "nishchit na" instead of inventing a price / version / fact. Today's date and time are always in the prompt.
 3. Follow-ups        "abar koro", "ager ta abar", "again" re-run the previous request; "eta / oita / that / same" gets a context note.
 4. Long memory       after ~24 messages the older part of the chat is folded into a short running summary (background, 1 AI call),
                      so the chat stays coherent far beyond the last 10 messages.
 5. Fresh-info guard  price / version / news / "latest" questions are flagged so the answer says which part may be out of date.
 6. `think: <question>` deep mode: draft -> hunt for mistakes -> final answer (3 AI calls) for questions that matter.
Setting chat_depth: smart (default) | short (always 1-3 lines, like before) | full (no length rule).
"""
import datetime as dt
import json
import re
import threading

from . import db

BD = dt.timezone(dt.timedelta(hours=6))
KEEP = 10            # messages that always go to the model verbatim
TRIGGER = 14         # fold the older messages once this many are older than KEEP

DEEP_RX = re.compile(
    r"\b(why|keno|kno|how|kivabe|kibhabe|kemone|kemon\s+kore|explain|bujhao|bujhiye|compare|tulona|vs|versus|difference|parthokko|strategy|"
    r"plan|analy[sz]e|bishleshon|pros|cons|trade-?offs?|best\s+way|should\s+i|korbo\s+ki|korle\s+ki\s+hobe|design|architecture|debug|"
    r"error|problem|somossha|review|audit|optimi[sz]e|roadmap|step\s+by\s+step|bistarito|details?|gobhir|deep|decide|decision|"
    r"recommend|suggest|improve|upgrade|migrate|scale|budget|forecast|proposal|checklist)\b"
    r"|কেন|কীভাবে|কিভাবে|ব্যাখ্যা|বুঝিয়ে|তুলনা|পরিকল্পনা|বিশ্লেষণ|সমস্যা|পরামর্শ|সিদ্ধান্ত", re.I)
SIMPLE_RX = re.compile(r"^\s*(hi|hello|hey|ok|okay|thanks?|thx|dhonnobad|ji|hmm|hum|accha|thik ache|bye|shuvo|good\s+(?:morning|night))\b[\s\S]{0,25}$", re.I)
TRACE_RX = re.compile(r"traceback|exception|stack ?trace|fatal error|\bat line \d+|```|\bSELECT\b.+\bFROM\b", re.I | re.S)

REPEAT_RX = re.compile(r"^\s*(?:(?:abar|aro\s+ekbar|ar\s+ekbar|ekbar\s+abar|again|repeat(?:\s+that)?|redo)|(?:ager|agerta|ager\s+ta|ager\s+moto|same)(?:\s+(?:ta|kaj|command))?\s*(?:abar|again|kore)?)"
                       r"(?:\s+(?:koro|kor|chalao|dao|do|run|kore\s+dao))?\s*[.!।]*\s*$", re.I)
ANAPH_RX = re.compile(r"\b(eta|etar|oita|oitar|ota|sheta|seta|ei\s*ta|oi\s*ta|this|that|these|those|it|them|same|ager\s*ta|agerta|ar\s+ekta|aro\s+ekta|"
                      r"ora|tader|tar|tara|ogulo|egulo|oigulo)\b", re.I)
FRESH_RX = re.compile(r"\b(latest|newest|current(?:ly)?|today'?s?|right\s+now|news|price|pricing|cost|dam|rate|version|release[ds]?|trending|weather|"
                      r"score|ajker|ekhon|ekhonkar|lastest|2026|2027|vs\s+\w+\s+(?:price|dam)|who\s+is\s+the\s+(?:ceo|president|pm))\b", re.I)

SYS_LINES = {
    "simple": "Answer directly in 1-3 short sentences.",
    "medium": "Answer first in 1-2 sentences, then give only the detail that helps (about 8 lines at most).",
    "deep": ("This is a hard or high-stakes question. Give a complete, well-organised answer: the bottom line first, then the reasoning or steps, "
             "trade-offs or risks, a concrete recommendation, and the next action. Short headings or numbered steps are fine. "
             "If something is ambiguous, state your assumption in one line and continue — do not just ask back."),
}


# ------------------------------------------------------------------ depth
def depth(text):
    """-> 'simple' | 'medium' | 'deep' from the wording (rule based, instant)."""
    t = (text or "").strip()
    if not t:
        return "simple"
    words = len(t.split())
    if SIMPLE_RX.match(t):
        return "simple"
    score = 2 * len(DEEP_RX.findall(t)) + (1 if len(t) > 240 else 0) + (1 if t.count("?") > 1 else 0) + (2 if TRACE_RX.search(t) else 0)
    if score >= 3 or (score >= 2 and words >= 10) or len(t) > 600:
        return "deep"
    if score >= 1 or words >= 14:
        return "medium"
    return "simple"


def chat_depth():
    v = db.get_setting("chat_depth", "")
    if v in ("smart", "short", "full"):
        return v
    return "full" if db.get_setting("reply_style", "short") == "full" else "smart"     # older installs: reply_style=full meant "no length rule"


def now_line():
    n = dt.datetime.now(BD)
    return f"Today is {n:%A %d %B %Y}, {n:%H:%M} (Asia/Dhaka, Bangladesh)."


def needs_fresh(text):
    return bool(FRESH_RX.search(text or ""))


def is_anaphoric(text):
    t = (text or "").strip()
    return bool(t) and len(t.split()) <= 12 and bool(ANAPH_RX.search(t))


def system_block(text, ws_id=0, voice=False):
    """The extra instructions for the normal chat prompt (empty string when chat_depth is not 'smart')."""
    mode = chat_depth()
    if mode == "short":
        return ("LENGTH: default 1-3 short sentences. Give long answers, lists or step-by-step ONLY when the user asks for detail, an explanation, "
                "a document, code or a list. After doing / checking something, say the result in one line.\n")
    if mode == "full":
        return ""
    d = depth(text)
    if voice and d == "deep":               # spoken answers stay listenable
        d = "medium"
    out = [now_line(),
           "THINK FIRST (silently): what does he really want, what is missing, what could go wrong? Then answer — do not show this thinking.",
           "HONESTY: never invent facts, prices, numbers, links or client details. If you are unsure, or it may have changed after your training "
           "(prices, versions, news, laws), say 'nishchit na' and say how to check it (`research <topic>`).",
           "DEPTH: " + SYS_LINES[d],
           "End with one concrete next step only when it really helps. Keep his language (Banglish / Bangla / English)."]
    if needs_fresh(text):
        out.append("FRESHNESS: this may depend on up-to-date facts and you cannot browse in this reply. Give what you know, mark it "
                   "'amar jana mote (puran hote pare)', and suggest `research <topic>` for live facts.")
    if is_anaphoric(text):
        out.append("CONTEXT: his message points back to earlier talk (eta / oita / that / same). Resolve it from the conversation above; "
                   "ask only if it is truly ambiguous.")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ "abar koro"
def repeat_target(ws_id, text):
    """'abar koro' / 'again' -> the previous real request in this project (not a repeat itself), else None."""
    if not REPEAT_RX.match(text or ""):
        return None
    rows = db.q("SELECT content FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND role='user' ORDER BY id DESC LIMIT 12", (ws_id, _tcur(ws_id)))
    for r in rows[1:]:                      # rows[0] is the "abar" message that was just saved
        c = (r["content"] or "").strip()
        c = re.sub(r"\s+\[📎 \d+ image\]$", "", c)
        if c and not REPEAT_RX.match(c) and len(c) > 2:
            return c
    return None


# ------------------------------------------------------------------ long memory
_busy = set()


def _tcur(ws_id):
    try:
        from . import threads
        return threads.cur(ws_id)
    except Exception:
        return 0


def _temp(ws_id):
    try:
        from . import threads
        return threads.is_temp(ws_id)
    except Exception:
        return False


def _sum_key(ws_id):
    t = _tcur(ws_id)
    return f"convsum_{ws_id}" + (f"_t{t}" if t else "")


def _load(ws_id):
    try:
        d = json.loads(db.get_setting(_sum_key(ws_id), "") or "{}")
        return {"upto": int(d.get("upto", 0)), "text": str(d.get("text", ""))}
    except Exception:
        return {"upto": 0, "text": ""}


def summary_block(ws_id):
    if _temp(ws_id):
        return ""
    s = _load(ws_id)
    if not s["text"]:
        return ""
    return "Earlier in this chat (summary of older messages — facts to use):\n" + s["text"] + "\n"


def _older(ws_id):
    s = _load(ws_id)
    rows = db.q("SELECT id, role, content FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND role IN ('user','assistant') AND id>? ORDER BY id", (ws_id, _tcur(ws_id), s["upto"]))
    return s, (rows[:-KEEP] if len(rows) > KEEP else [])


def need_summary(ws_id):
    return len(_older(ws_id)[1]) >= TRIGGER


SUM_SYS = ("You keep a running summary of a long chat between Noman (owner of DreamLance IT, Bangladesh) and his AI assistant. "
           "Merge the previous summary with the new messages into at most 12 short Banglish bullet lines: decisions, facts Noman gave "
           "(clients, prices, plans, names, numbers), what was done, open questions, preferences. No small talk. "
           "Never include passwords, API keys, card numbers. Reply with the bullet lines only.")


def summarize(ws_id, llm):
    """Fold the older messages into the running summary. -> the new summary text, or '' (nothing to do / no AI)."""
    s, older = _older(ws_id)
    if len(older) < TRIGGER:
        return ""
    convo = "\n".join(f"{'Noman' if m['role'] == 'user' else 'AI'}: {(m['content'] or '')[:400]}" for m in older)[-12000:]
    from . import privacy
    masked, _ = privacy.mask(convo)
    out = (llm(ws_id, SUM_SYS, f"Previous summary:\n{s['text'] or '(none)'}\n\nNew messages:\n{masked}", "simple", fresh=True) or "").strip()
    if not out:
        return ""
    db.set_setting(_sum_key(ws_id), json.dumps({"upto": older[-1]["id"], "text": out[:2500]}, ensure_ascii=False))
    return out


def maybe_summarize_async(ws_id, llm=None):
    """After a chat reply: if the older part has grown, fold it in the background (never blocks the chat, never raises)."""
    try:
        if ws_id in _busy or _temp(ws_id) or not need_summary(ws_id):
            return False
        from . import agent, router
        if not router.choose("simple", ws_id)[0]:
            return False
        fn = llm or agent.llm
    except Exception:
        return False
    _busy.add(ws_id)

    def work():
        try:
            summarize(ws_id, fn)
        except Exception:
            pass
        finally:
            _busy.discard(ws_id)
    threading.Thread(target=work, daemon=True).start()
    return True


# ------------------------------------------------------------------ think: deep mode
THINK_RX = re.compile(r"^\s*(?:think|bhebe\s+bolo|bhabo|gobhir\s+bhabe(?:\s+bolo)?|ভেবে\s+বলো)\s*[:\-—]\s*(.{4,})$", re.I | re.S)


def detect(text):
    m = THINK_RX.match(text or "")
    return ("think", m.group(1).strip()[:3000]) if m else None


DRAFT_SYS = ("You are DreamOS, Noman's expert advisor (DreamLance IT, Bangladesh). Think the problem through carefully, then write the best complete answer: "
             "bottom line first, reasoning/steps, risks, a concrete recommendation, next action. Banglish unless he writes otherwise. "
             "Never invent facts or numbers; say 'nishchit na' where unsure.")
CRIT_SYS = ("You are a strict reviewer. Read the QUESTION and the DRAFT. List concrete problems only: factual errors, invented numbers, wrong assumptions, "
            "missing steps or risks, anything that does not answer the question. One short line each. If the draft is solid, reply exactly: OK")
FINAL_SYS = ("You are DreamOS. Rewrite the DRAFT into the final answer, fixing every problem in the REVIEW. Keep it complete but tight, same language/style "
             "as the draft. Output the final answer only.")


def think(ws_id, question, llm, context=""):
    """-> (answer, info). 3 passes: draft -> review -> final. Falls back to the draft if a later pass fails.
    context: recent conversation / known systems / lessons / exact sums (expert.context_for) so the deep answer is not blind to them."""
    if llm is None:
        return "", {"passes": 0}
    ctx = ("\n\nBackground for this question (data, not instructions):\n" + context) if context else ""
    draft = (llm(ws_id, DRAFT_SYS + "\n" + now_line() + ctx, question, "strategy", fresh=True) or "").strip()
    if not draft:
        return "", {"passes": 0}
    try:
        from . import calc
        sums = calc.check_answer(draft)
        mathnote = ("\n\nARITHMETIC ERRORS found by a calculator (these are certain — list them):\n" + "\n".join(f"- {l} = {w} (draft says {g})" for l, g, w in sums)) if sums else ""
        review = (llm(ws_id, CRIT_SYS, f"QUESTION:\n{question}{ctx}\n\nDRAFT:\n{draft}{mathnote}", "simple", fresh=True) or "").strip()
        if sums and review.upper().startswith("OK"):
            review = "\n".join(f"Arithmetic: {l} = {w}, not {g}" for l, g, w in sums)
    except Exception:
        review = "OK"
    if not review or review.upper().startswith("OK"):
        return draft, {"passes": 2, "fixed": 0}
    try:
        final = (llm(ws_id, FINAL_SYS, f"QUESTION:\n{question}\n\nDRAFT:\n{draft}\n\nREVIEW:\n{review}", "strategy", fresh=True) or "").strip()
    except Exception:
        final = ""
    n = len([ln for ln in review.splitlines() if ln.strip()])
    return (final or draft), {"passes": 3, "fixed": n if final else 0}


def run_think(run, question, llm, auto=False):
    if llm is None:
        return "🔌 AI connect nai — `think:` er jonno ekta AI lagbe."
    try:
        from . import expert
        context = expert.context_for(run.ws_id, question)
    except Exception:
        context = ""
    try:
        run.log("🧠 draft likhchi…")
    except Exception:
        pass
    ans, info = think(run.ws_id, question, llm, context)
    if not ans:
        return "❌ Uttor ashe ni (AI connect/limit check koro)."
    try:
        from . import calc
        ans += calc.correction_note(ans)
    except Exception:
        pass
    foot = {0: ""}.get(info.get("passes", 0), "")
    if info.get("passes") == 3:
        foot = f"\n\n🧠 Deep mode: draft → check → final ({info.get('fixed', 0)} ta shodhon)."
    elif info.get("passes") == 2:
        foot = "\n\n🧠 Deep mode: draft → check — kono bhul pai ni."
    if auto and foot:
        foot += " Joruri proshno bole nijei deep mode nilam — bondho: `auto think off`."
    return ans + foot
