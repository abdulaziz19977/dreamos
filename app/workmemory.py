"""Work memory — DreamOS remembers WHAT WAS DONE, in every chat (Noman: "ager kaj gulo ekdom mone rakhbe").

Three things that were missing before:
 1. A work ledger: every finished job (build, audit, report, fix, deploy, export …) is written as one compact entry —
    date, project, what Noman asked, outcome headline, files/links produced. Rule based (no AI call, free, instant).
    Old jobs already in the runs table are imported automatically the first time.
 2. Auto-recall: every normal chat gets the newest work of that project + older entries that match the question,
    as facts in the prompt. So "oi site ta ki korechilam?" or "invoice-er kaj kothay chhilo?" is answered from the log.
 3. Commands (instant, no AI):  worklog [today|week|N|<keyword>]   ·   worklog all <keyword> (every project)
                                chat search <keyword>              (find an old message in this project)
Secrets are masked before anything is stored. Nothing here sends or changes anything.
"""
import json
import re
import time
import datetime as dt

from . import db

BD = dt.timezone(dt.timedelta(hours=6))
STOP = set("the and for you are with that this have from your what when which will kaj kore korte hobe holo ache nai ami tumi amar tomar eta oita "
           "ekta kono kichu theke jonno shathe niye aro abar ager koro dao dekho bolo ki ke kobe keno kivabe ja je ta er te ke-o".split())
PATH_RX = re.compile(r"\[\[path:([^\]\n]+)\]\]")
URL_RX = re.compile(r"https?://[^\s)\]>\"']+")
TOKEN_RX = re.compile(r"\[\[[^\]]*\]\]")
_ready = {"v": False}


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS worklog(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, ts REAL, run_id TEXT UNIQUE, request TEXT, "
         "status TEXT, headline TEXT, detail TEXT, paths TEXT, kind TEXT)")
    if not _ready["v"]:
        _ready["v"] = True
        try:
            backfill()
        except Exception:
            pass


def words(t):
    return {w for w in re.findall(r"\w{3,}", (t or "").lower()) if w not in STOP}


def headline(result):
    """First meaningful line of a result, without [[tokens]]."""
    for ln in TOKEN_RX.sub("", result or "").splitlines():
        ln = ln.strip(" \t#*>-")
        if len(ln) >= 4:
            return ln[:200]
    return ""


def _clean(result):
    return re.sub(r"\n{3,}", "\n\n", TOKEN_RX.sub("", result or "")).strip()


def record(ws_id, run_id, request, status, result, kind="", ts=None):
    """Write one finished job into the ledger. Never raises. -> True if a new entry was written."""
    try:
        ensure()
        if not (request or "").strip():
            return False
        from . import privacy
        paths = [p.strip() for p in PATH_RX.findall(result or "")][:4] + URL_RX.findall(result or "")[:3]
        head, _ = privacy.mask(headline(result))
        det, _ = privacy.mask(_clean(result)[:700])
        req, _ = privacy.mask((request or "").strip()[:300])
        n0 = db.q("SELECT COUNT(*) n FROM worklog", one=True)["n"]
        db.x("INSERT OR IGNORE INTO worklog(ws_id,ts,run_id,request,status,headline,detail,paths,kind) VALUES(?,?,?,?,?,?,?,?,?)",
             (int(ws_id), ts or time.time(), run_id or f"x{time.time_ns()}", req, status or "done", head, det, json.dumps(paths, ensure_ascii=False), kind))
        return db.q("SELECT COUNT(*) n FROM worklog", one=True)["n"] > n0
    except Exception:
        return False


def backfill():
    """Import jobs that ran before the ledger existed (runs table). Safe to call any time."""
    n = 0
    for r in db.q("SELECT * FROM runs WHERE status IN ('done','error') ORDER BY ts"):
        if db.q("SELECT 1 FROM worklog WHERE run_id=?", (r["id"],), one=True):
            continue
        if record(r["ws_id"], r["id"], r["text"], r["status"], r["result"] or "", ts=r["ts"]):
            n += 1
    return n


def _rows(ws_id=None, since=None, limit=50):
    ensure()
    sql, a = "SELECT w.*, COALESCE(p.name,'?') AS pname FROM worklog w LEFT JOIN workspaces p ON p.id=w.ws_id WHERE 1=1", []
    if ws_id:
        sql += " AND w.ws_id=?"
        a.append(int(ws_id))
    if since:
        sql += " AND w.ts>=?"
        a.append(since)
    return db.q(sql + " ORDER BY w.ts DESC LIMIT ?", tuple(a + [limit]))


def recent(ws_id, n=5):
    return _rows(ws_id, limit=n)


def search(ws_id, query, limit=6, all_ws=False):
    """Entries whose request/headline/detail share words with the query (newest breaks ties)."""
    q = words(query)
    if not q:
        return []
    out, now = [], time.time()
    for r in _rows(None if all_ws else ws_id, limit=400):
        hay = words(r["request"]) | words(r["headline"]) | words(r["detail"]) | words(r["paths"])
        ov = len(q & hay) + len(q & words(r["request"]))
        if ov:
            out.append((ov + max(0.0, 1 - (now - r["ts"]) / (60 * 86400)), r))
    out.sort(key=lambda x: -x[0])
    return [r for _, r in out[:limit]]


def _day(ts):
    return dt.datetime.fromtimestamp(ts, BD).strftime("%d %b")


def line(r, with_project=False, detail=False):
    ico = "✅" if r["status"] == "done" else "❌"
    try:
        paths = json.loads(r["paths"] or "[]")
    except Exception:
        paths = []
    s = f"{_day(r['ts'])} {ico} {r['request'][:90]}" + (f" [{r['pname']}]" if with_project else "")
    if r["headline"] and r["headline"] != r["request"]:
        s += f" → {r['headline'][:120]}"
    if paths:
        s += f" ({paths[0][-70:]})"
    if detail and r["detail"]:
        s += "\n    " + r["detail"][:300].replace("\n", " ")
    return s


RECALL_RX = re.compile(r"\b(ager\s+(?:bar|kaj|kora|chat)|last\s+time|earlier|previous(?:ly)?|ki\s+ki\s+(?:kaj|kora)|kora\s+hoyeche|korechilam|korechhilam|"
                       r"korchilam|banalam|banaichilam|baniyechilam|we\s+(?:did|made|built)|did\s+we|ei\s+project(?:e)?|ekhon\s+porjonto|history|mone\s+ache|mone\s+poRe)\b", re.I)


def prompt_block(ws_id, text, limit_chars=1600):
    """Facts about earlier work for the chat prompt: newest of this project + matching older ones (more when he is asking about the past)."""
    try:
        recall = bool(RECALL_RX.search(text or ""))
        rows = recent(ws_id, 8 if recall else 4)
        seen = {r["id"] for r in rows}
        for r in search(ws_id, text, 8 if recall else 3):
            if r["id"] not in seen:
                rows.append(r)
                seen.add(r["id"])
        if not rows:
            return ""
        out, size = [], 0
        for r in rows:
            ln = "- " + line(r, detail=recall)
            if size + len(ln) > limit_chars:
                break
            out.append(ln)
            size += len(ln)
        return ("Work done earlier in this project (DreamOS's own log — facts; use them when asked what was done before, "
                "and do not repeat work that is already done):\n" + "\n".join(out) + "\n")
    except Exception:
        return ""


# ------------------------------------------------------------------ commands
WORKLOG_RX = re.compile(
    r"^\s*(?:work\s*-?\s*log|kaj(?:-?er)?\s+(?:history|log|list)|(?:amra|ami|amader)?\s*(?:ager|ekhon\s+porjonto)\s+(?:ki\s+ki\s+)?kaj(?:\s+(?:korechi|koreci|korlam|hoyeche))?|"
    r"ki\s+ki\s+kaj\s+(?:hoyeche|hoyechilo|korechi|korlam|kora\s+hoyeche)|ei\s+project(?:-?e)?\s+ki\s+ki\s+(?:hoyeche|kora\s+hoyeche))\s*(.*?)\s*[?.!।]*\s*$", re.I)
CHATSEARCH_RX = re.compile(r"^\s*(?:chat\s+(?:search|khoj|find)|purano\s+(?:chat|kotha)\s+khoj|search\s+chat|khoj\s+chat)\s*[:\-]?\s*(.{2,100}?)\s*$", re.I)


def detect(text):
    t = (text or "").strip()
    if len(t) > 140:
        return None
    m = CHATSEARCH_RX.match(t)
    if m:
        return ("chatsearch", m.group(1).strip())
    m = WORKLOG_RX.match(t)
    if m:
        return ("worklog", (m.group(1) or "").strip())
    return None


def worklog(ws_id, arg=""):
    arg = (arg or "").strip()
    all_ws = False
    m = re.match(r"^(?:all|shob|sob)\b\s*(.*)$", arg, re.I)
    if m:
        all_ws, arg = True, m.group(1).strip()
    now = dt.datetime.now(BD)
    since, limit, kw = None, 15, ""
    if re.match(r"^(today|aj|ajker)$", arg, re.I):
        since = dt.datetime.combine(now.date(), dt.time(0), BD).timestamp()
    elif re.match(r"^(week|shoptah|7\s*din)$", arg, re.I):
        since = time.time() - 7 * 86400
    elif re.match(r"^\d{1,3}$", arg):
        limit = min(int(arg), 60)
    elif arg:
        kw = arg
    if kw:
        rows = search(ws_id, kw, 20, all_ws)
    else:
        rows = _rows(None if all_ws else ws_id, since, limit)
    if not rows:
        return ("Kono kaj-er record nei" + (f" ('{kw}' diye)" if kw else "") + ". Kono kaj shesh hole nijei ekhane jomay.") if not all_ws or kw else "Kono kaj-er record nei."
    head = "🗂️ Kaj-er history" + (" (shob project)" if all_ws else "") + (f" — '{kw}'" if kw else "") + f" · {len(rows)} ta:"
    return head + "\n" + "\n".join(line(r, with_project=all_ws) for r in rows) + "\n\n`worklog today` · `worklog week` · `worklog <keyword>` · `worklog all <keyword>`"


def chat_search(ws_id, query):
    ws = [w for w in re.findall(r"\w{2,}", (query or "").lower()) if w not in STOP][:5]
    if not ws:
        return "Ki khujbo? `chat search invoice`"
    sql = "SELECT id, role, content, ts FROM messages WHERE ws_id=? AND role IN ('user','assistant')" + "".join(" AND LOWER(content) LIKE ?" for _ in ws)
    rows = db.q(sql + " ORDER BY id DESC LIMIT 12", tuple([int(ws_id)] + [f"%{w}%" for w in ws]))
    if not rows:
        return f"'{query}' diye ei project-er chat-e kichu pai ni."
    out = [f"🔎 Chat search '{query}' — {len(rows)} ta (notun age):"]
    for r in rows:
        c = re.sub(r"\s+", " ", TOKEN_RX.sub("", r["content"] or ""))
        i = c.lower().find(ws[0])
        snip = c[max(0, i - 40): i + 110]
        out.append(f"{_day(r['ts'])} {'👤' if r['role'] == 'user' else '🤖'} …{snip}…")
    return "\n".join(out)
