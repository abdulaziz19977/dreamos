"""Plain-language questions about YOUR systems go to the agent, which looks before it answers (1.0.105).

Before, "EcomSuite-e gato mash-e koto order?" or "DreamSchool-er login keno kaj korche na?" was answered by the chat from memory — the database, the logs
and the code were never opened unless you typed the exact command (`db ask …`, `logs …`). Now such a message starts an agent job that can, by itself:
  find the code (system_find) → read the logs (read_logs) → query the real data (db_query, you approve the SQL) → scan for bugs (bug_scan) → calculate (calc)
and answers with file:line and real numbers as proof.
When it happens: the message names one of your systems (Atlas) or a database connector, AND asks about data (koto / total / report …), a problem
(error / slow / kaj korche na / bug …) or where / how something works (kothay / kivabe / kon file …).
Setting auto_investigate = 0 turns it off (then only the explicit commands do this). Incognito chats are never routed. Needs an AI with tool calling.
Honest limits: an agent job takes longer and costs more AI calls than a chat answer; the word rules can miss a question (ask again with the system's name)
or catch one that only needed a chat answer."""
import re

from . import db

DATA = re.compile(r"\b(koto(?:gula|ta|jon)?|kotogulo|how\s+many|total|mot|count|sum|average|gor|report|list\s+(?:of|dao)|top\s+\d+|shobcheye\s+beshi|sales?|bikri|order|revenue|"
                  r"income|due|baki|student|user|customer|kotojon|ajke|gotokal|gato\s+(?:mash|shoptah)|last\s+(?:month|week)|this\s+(?:month|week)|ei\s+mash)\b"
                  r"|কত|মোট|বিক্রি|অর্ডার", re.I)
PROBLEM = re.compile(r"\b(error|bug|crash|slow|dhire|kaj\s+kor(?:che|ce)\s+na|cholche\s+na|hocche\s+na|hoy\s+na|fail(?:ed|ing)?|problem|shomosya|somossa|broken|bhenge|"
                     r"500|404|blank|white\s+screen|exception|timeout|keno)\b|সমস্যা|কাজ করছে না|কেন", re.I)
WHERE = re.compile(r"\b(kothay|kotha\s+theke|where|kon\s+file|which\s+file|kivabe\s+kaj|kibhabe\s+kaj|how\s+does|ke\s+hishab|kon\s+jaygay|kon\s+table|flow|logic)\b|কোথায়|কীভাবে", re.I)


def enabled():
    return db.get_setting("auto_investigate", "1") != "0"


def target(ws_id, text):
    """-> (kind, name, path) of the system / database the message is about, or None."""
    try:
        from . import atlas
        hit = atlas.mentioned(ws_id, text, 1)
        if hit:
            return ("system", hit[0]["name"], hit[0]["path"])
    except Exception:
        pass
    try:
        low = (text or "").lower()
        for r in db.q("SELECT name FROM connectors WHERE ws_id IN (?,0) AND preset IN ('mysql','postgres','sqlite')", (ws_id,)):
            n = r["name"].lower()
            core = re.sub(r"^db[-_]", "", n)
            if re.search(r"(?<![\w-])" + re.escape(n) + r"(?![A-Za-z0-9_])", low) or (len(core) >= 4 and re.search(r"(?<![\w-])" + re.escape(core) + r"(?![A-Za-z0-9_])", low)):
                return ("database", r["name"], "")
    except Exception:
        pass
    return None


def should(ws_id, text):
    """-> target tuple when this message should become an investigation, else None."""
    t = (text or "").strip()
    if not enabled() or len(t) < 12 or len(t) > 3000:
        return None
    tg = target(ws_id, t)
    if not tg:
        return None
    if not (DATA.search(t) or PROBLEM.search(t) or WHERE.search(t)):
        return None
    try:
        from . import agentcore
        if not agentcore.native_ready(ws_id):
            return None
    except Exception:
        return None
    return tg


GOAL = ("{text}\n\n[DreamOS: this question is about the owner's own {kind} `{name}`. Do not answer from memory — check first with your tools "
        "({tools}), then answer in his language with the proof (file:line, the SQL you ran and its numbers, the log lines). If you could not check "
        "something, say so plainly.]")


def run(ctx, text, kind, name, path):
    from . import agentcore
    tools = "my_systems, system_find, read_logs, bug_scan, db_schema, db_query, calc" if kind == "system" else "db_schema, db_query, calc"
    goal = GOAL.format(text=text, kind=kind, name=name, tools=tools)
    try:
        ctx.log(f"🔍 {name} khuje dekhchi (code / log / data)…")
    except Exception:
        pass
    return agentcore.run(ctx, goal, path or None, mode="general")
