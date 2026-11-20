"""Chat threads, message edit (rewind) and incognito chat.

 * Every project (workspace) keeps its normal "Main chat" (thread 0) and any number of extra threads, each with its own history,
   its own rolling summary and its own "abar koro" target. Work memory (worklog) and memories stay shared across the whole project.
 * An INCOGNITO thread (temp=1) is not remembered: no auto-learned memory, no work-log entry, no summary, no reply cache, no memory recall.
   It is deleted for good when you leave it, delete it or restart DreamOS.
 * Edit & resend: `rewind(ws, msg_id)` removes that message and everything after it in the same thread and gives the text back to edit.

The active thread of a project is the setting thread_ws<ws>. A small SQLite trigger stamps `messages.thread` on every new message, so no
other code has to know about threads when it writes a message.

Commands (instant):  new chat [: title]  ·  incognito  ·  incognito off  ·  threads  ·  main chat
"""
import re
import time

from . import db

_ready = {}
ATTACH_RX = re.compile(r"\s+\[📎[^\]]*\]\s*$")


def ensure():
    key = str(db.DB_PATH)
    if _ready.get("k") == key:
        return
    db.x("CREATE TABLE IF NOT EXISTS threads(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, title TEXT DEFAULT '', "
         "temp INTEGER DEFAULT 0, ts REAL)")
    if "pinned" not in {r["name"] for r in db.q("PRAGMA table_info(threads)")}:
        db.x("ALTER TABLE threads ADD COLUMN pinned INTEGER DEFAULT 0")
    db.x("CREATE TABLE IF NOT EXISTS msg_branches(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, thread INTEGER, fork_prev INTEGER, seq INTEGER, "
         "data TEXT, ts REAL)")
    cols = {r["name"] for r in db.q("PRAGMA table_info(messages)")}
    if "thread" not in cols:
        db.x("ALTER TABLE messages ADD COLUMN thread INTEGER DEFAULT 0")
    db.x("CREATE TRIGGER IF NOT EXISTS msg_thread AFTER INSERT ON messages WHEN COALESCE(NEW.thread,0)=0 BEGIN "
         "UPDATE messages SET thread=COALESCE((SELECT CAST(value AS INTEGER) FROM settings WHERE key='thread_ws'||NEW.ws_id),0) WHERE id=NEW.id; END")
    _ready["k"] = key
    purge_temp()                                      # an incognito chat never survives a restart


def _setkey(ws_id):
    return f"thread_ws{int(ws_id)}"


def cur(ws_id):
    """Active thread id of a project (0 = main chat)."""
    ensure()
    try:
        t = int(db.get_setting(_setkey(ws_id), "0") or 0)
    except Exception:
        t = 0
    if t and not db.q("SELECT 1 FROM threads WHERE id=? AND ws_id=?", (t, int(ws_id)), one=True):
        return 0
    return t


def is_temp(ws_id):
    t = cur(ws_id)
    if not t:
        return False
    r = db.q("SELECT temp FROM threads WHERE id=?", (t,), one=True)
    return bool(r and r["temp"])


def temp_ids():
    ensure()
    return [r["id"] for r in db.q("SELECT id FROM threads WHERE temp=1")]


def purge_temp():
    ids = [r["id"] for r in db.q("SELECT id FROM threads WHERE temp=1")]
    for t in ids:
        _purge(t)


def _purge(tid):
    db.x("DELETE FROM msg_branches WHERE thread=?", (int(tid),))
    db.x("DELETE FROM settings WHERE key LIKE ?", (f"reply_style_t{int(tid)}",))
    db.x("DELETE FROM messages WHERE thread=?", (int(tid),))
    db.x("DELETE FROM threads WHERE id=?", (int(tid),))
    db.x("DELETE FROM settings WHERE key=?", (f"convsum_t{int(tid)}",))


def _leave(ws_id):
    """Called before the active thread changes: an incognito thread vanishes."""
    t = cur(ws_id)
    if t and is_temp(ws_id):
        _purge(t)


def new(ws_id, title="", temp=False):
    ensure()
    _leave(ws_id)
    tid = db.x("INSERT INTO threads(ws_id,title,temp,ts) VALUES(?,?,?,?)", (int(ws_id), (title or "").strip()[:60], 1 if temp else 0, time.time()))
    db.set_setting(_setkey(ws_id), str(tid))
    return tid


def switch(ws_id, tid):
    ensure()
    tid = int(tid or 0)
    if tid == cur(ws_id):
        return tid
    if tid and not db.q("SELECT 1 FROM threads WHERE id=? AND ws_id=?", (tid, int(ws_id)), one=True):
        return cur(ws_id)
    _leave(ws_id)
    db.set_setting(_setkey(ws_id), str(tid))
    return tid


def rename(tid, title):
    ensure()
    db.x("UPDATE threads SET title=? WHERE id=?", ((title or "").strip()[:60], int(tid)))


def delete(ws_id, tid):
    ensure()
    tid = int(tid)
    if not tid:
        return False
    if not db.q("SELECT 1 FROM threads WHERE id=? AND ws_id=?", (tid, int(ws_id)), one=True):
        return False
    if cur(ws_id) == tid:
        db.set_setting(_setkey(ws_id), "0")
    _purge(tid)
    return True


def listing(ws_id):
    ensure()
    out = [{"id": 0, "title": "Main chat", "temp": 0,
            "n": db.q("SELECT COUNT(*) n FROM messages WHERE ws_id=? AND COALESCE(thread,0)=0", (int(ws_id),), one=True)["n"], "ts": 0}]
    for r in db.q("SELECT t.*, (SELECT COUNT(*) FROM messages m WHERE m.thread=t.id) n FROM threads t WHERE t.ws_id=? "
                  "ORDER BY COALESCE(t.pinned,0) DESC, t.id DESC", (int(ws_id),)):
        out.append({"id": r["id"], "title": r["title"] or "Notun chat", "temp": r["temp"], "n": r["n"], "ts": r["ts"], "pinned": int(r["pinned"] or 0)})
    return out


def state(ws_id):
    return {"active": cur(ws_id), "temp": is_temp(ws_id), "list": listing(ws_id)}


def touch(ws_id, text):
    """Name a new thread after its first message."""
    t = cur(ws_id)
    if not t:
        return
    r = db.q("SELECT title, temp FROM threads WHERE id=?", (t,), one=True)
    if r and not r["title"]:
        title = ATTACH_RX.sub("", text or "").strip().replace("\n", " ")[:40]
        db.x("UPDATE threads SET title=? WHERE id=?", ("🕶️ " + title if r["temp"] else title, t))


def history(ws_id, limit=40):
    ensure()
    return db.q("SELECT * FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? ORDER BY id DESC LIMIT ?", (int(ws_id), cur(ws_id), limit))[::-1]


# ------------------------------------------------------------------ edit versions (branches)
# Editing a message keeps the old version. Every version of the conversation from the edited message on is a "branch" at that fork point
# (fork point = the message just before it). The live messages are the active branch; the others sit in msg_branches. ‹ 1/2 › swaps them.
def _tail(ws_id, th, mid):
    return db.q("SELECT role,content,model,task_type,cost,ts FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND id>=? ORDER BY id", (int(ws_id), int(th), int(mid)))


def _prev_id(ws_id, th, mid):
    r = db.q("SELECT MAX(id) p FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND id<?", (int(ws_id), int(th), int(mid)), one=True)
    return int(r["p"] or 0)


def _live_key(ws_id, th, prev):
    return f"brlive_{int(ws_id)}_{int(th)}_{int(prev)}"


def _live_seq(ws_id, th, prev):
    try:
        return int(db.get_setting(_live_key(ws_id, th, prev), "1") or 1)
    except Exception:
        return 1


def _is_temp_thread(th):
    r = db.q("SELECT temp FROM threads WHERE id=?", (int(th),), one=True) if th else None
    return bool(r and r["temp"])


def _drop_nested(ws_id, th, from_id):
    for r in db.q("SELECT DISTINCT fork_prev FROM msg_branches WHERE ws_id=? AND thread=? AND fork_prev>=?", (int(ws_id), int(th), int(from_id))):
        db.x("DELETE FROM settings WHERE key=?", (_live_key(ws_id, th, r["fork_prev"]),))
    db.x("DELETE FROM msg_branches WHERE ws_id=? AND thread=? AND fork_prev>=?", (int(ws_id), int(th), int(from_id)))


def _save_branch(ws_id, th, mid):
    """Store the messages from `mid` on as a branch (never for an incognito chat) and make the next live version a new number."""
    import json
    if _is_temp_thread(th):
        return
    tail = _tail(ws_id, th, mid)
    if not tail:
        return
    prev = _prev_id(ws_id, th, mid)
    seq = _live_seq(ws_id, th, prev)
    _drop_nested(ws_id, th, mid)
    db.x("INSERT INTO msg_branches(ws_id,thread,fork_prev,seq,data,ts) VALUES(?,?,?,?,?,?)", (int(ws_id), int(th), prev, seq, json.dumps(tail, ensure_ascii=False), time.time()))
    top = db.q("SELECT MAX(seq) s FROM msg_branches WHERE ws_id=? AND thread=? AND fork_prev=?", (int(ws_id), int(th), prev), one=True)["s"] or seq
    db.set_setting(_live_key(ws_id, th, prev), str(max(top, seq) + 1))
    over = db.q("SELECT id FROM msg_branches WHERE ws_id=? AND thread=? AND fork_prev=? ORDER BY seq DESC", (int(ws_id), int(th), prev))
    for r in over[9:]:                                                 # at most 10 versions per message
        db.x("DELETE FROM msg_branches WHERE id=?", (r["id"],))


def branches(ws_id):
    """-> {user_msg_id: {"i": position of the live version, "n": versions, "prev": fork point}} for the open chat."""
    ensure()
    th = cur(ws_id)
    out = {}
    for r in db.q("SELECT fork_prev, COUNT(*) c FROM msg_branches WHERE ws_id=? AND thread=? GROUP BY fork_prev", (int(ws_id), th)):
        u = db.q("SELECT id, role FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND id>? ORDER BY id LIMIT 1", (int(ws_id), th, r["fork_prev"]), one=True)
        if not u or u["role"] != "user":
            continue
        seqs = sorted([x["seq"] for x in db.q("SELECT seq FROM msg_branches WHERE ws_id=? AND thread=? AND fork_prev=?", (int(ws_id), th, r["fork_prev"]))]
                      + [_live_seq(ws_id, th, r["fork_prev"])])
        out[u["id"]] = {"i": seqs.index(_live_seq(ws_id, th, r["fork_prev"])) + 1, "n": len(seqs), "prev": r["fork_prev"]}
    return out


def switch_branch(ws_id, msg_id, step):
    """Swap the live version of the conversation from this user message with the previous (-1) / next (+1) version. -> True / False."""
    import json
    ensure()
    th = cur(ws_id)
    m = db.q("SELECT * FROM messages WHERE id=? AND ws_id=?", (int(msg_id), int(ws_id)), one=True)
    if not m or m["role"] != "user" or int(m["thread"] or 0) != th or _is_temp_thread(th):
        return False
    prev = _prev_id(ws_id, th, m["id"])
    rows = {r["seq"]: r for r in db.q("SELECT * FROM msg_branches WHERE ws_id=? AND thread=? AND fork_prev=?", (int(ws_id), th, prev))}
    live = _live_seq(ws_id, th, prev)
    order = sorted(list(rows) + [live])
    i = order.index(live) + (1 if step > 0 else -1)
    if not rows or i < 0 or i >= len(order):
        return False
    target = rows[order[i]]
    tail = _tail(ws_id, th, m["id"])
    db.x("INSERT INTO msg_branches(ws_id,thread,fork_prev,seq,data,ts) VALUES(?,?,?,?,?,?)", (int(ws_id), th, prev, live, json.dumps(tail, ensure_ascii=False), time.time()))
    db.x("DELETE FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND id>=?", (int(ws_id), th, m["id"]))
    for x in json.loads(target["data"]):
        db.x("INSERT INTO messages(ws_id,role,content,model,task_type,cost,ts,thread) VALUES(?,?,?,?,?,?,?,?)",
             (int(ws_id), x["role"], x["content"], x.get("model"), x.get("task_type"), x.get("cost") or 0, x.get("ts") or time.time(), th))
    db.x("DELETE FROM msg_branches WHERE id=?", (target["id"],))
    for r in db.q("SELECT DISTINCT fork_prev FROM msg_branches WHERE ws_id=? AND thread=? AND fork_prev>?", (int(ws_id), th, prev)):
        db.x("DELETE FROM settings WHERE key=?", (_live_key(ws_id, th, r["fork_prev"]),))
    db.x("DELETE FROM msg_branches WHERE ws_id=? AND thread=? AND fork_prev>?", (int(ws_id), th, prev))
    db.set_setting(_live_key(ws_id, th, prev), str(order[i]))
    key = f"convsum_{int(ws_id)}" + (f"_t{th}" if th else "")
    db.x("DELETE FROM settings WHERE key=?", (key,))
    return True


# ------------------------------------------------------------------ pin + search
def pin(ws_id, tid, on=True):
    ensure()
    r = db.q("SELECT temp FROM threads WHERE id=? AND ws_id=?", (int(tid), int(ws_id)), one=True) if tid else None
    if not r or r["temp"]:
        return False
    db.x("UPDATE threads SET pinned=? WHERE id=?", (1 if on else 0, int(tid)))
    return True


MARKS = re.compile(r"\s*\[\[(?:chips|path|file|link|open|details)[^\]]*\]\]")


def _plain(text):
    return re.sub(r"\s+", " ", MARKS.sub(" ", ATTACH_RX.sub("", text or ""))).strip()


def search(ws_id, q, limit=30):
    """Find text in this project's chats (never inside an incognito chat). -> [{msg_id, thread, title, role, snippet, ts}]"""
    ensure()
    q = (q or "").strip()
    if len(q) < 2:
        return []
    like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    titles = {0: "Main chat", **{r["id"]: r["title"] or "Notun chat" for r in db.q("SELECT id,title FROM threads WHERE ws_id=? AND temp=0", (int(ws_id),))}}
    out = []
    for r in db.q("SELECT id, role, content, ts, COALESCE(thread,0) th FROM messages WHERE ws_id=? AND content LIKE ? ESCAPE '\\' "
                  "AND COALESCE(thread,0) NOT IN (SELECT id FROM threads WHERE temp=1) ORDER BY id DESC LIMIT ?", (int(ws_id), like, int(limit) * 3)):
        text = _plain(r["content"])
        i = text.lower().find(q.lower())
        if i < 0:
            continue
        a = max(0, i - 50)
        out.append({"msg_id": r["id"], "thread": r["th"], "title": titles.get(r["th"], "Notun chat"), "role": r["role"], "ts": r["ts"],
                    "snippet": ("…" if a else "") + text[a:i + len(q) + 80] + ("…" if i + len(q) + 80 < len(text) else "")})
        if len(out) >= limit:
            break
    return out


def window(ws_id, msg_id, n=40):
    """Open the chat that holds this message and return the messages around it."""
    ensure()
    m = db.q("SELECT id, COALESCE(thread,0) th FROM messages WHERE id=? AND ws_id=?", (int(msg_id), int(ws_id)), one=True)
    if not m or _is_temp_thread(m["th"]):
        return None
    switch(ws_id, m["th"])
    before = db.q("SELECT * FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND id<=? ORDER BY id DESC LIMIT ?", (int(ws_id), m["th"], m["id"], n // 2 + 1))[::-1]
    after = db.q("SELECT * FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND id>? ORDER BY id LIMIT ?", (int(ws_id), m["th"], m["id"], n // 2))
    return before + after


# ------------------------------------------------------------------ edit & resend
def rewind(ws_id, msg_id):
    """Delete this USER message and everything after it in the same thread. -> {"text": original text, "deleted": n} or None."""
    ensure()
    m = db.q("SELECT * FROM messages WHERE id=? AND ws_id=?", (int(msg_id), int(ws_id)), one=True)
    if not m or m["role"] != "user":
        return None
    th = int(m["thread"] or 0)
    n = db.q("SELECT COUNT(*) n FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND id>=?", (int(ws_id), th, m["id"]), one=True)["n"]
    _save_branch(ws_id, th, m["id"])                          # the old version is kept: switch back with the ‹ 1/2 › arrows
    db.x("DELETE FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND id>=?", (int(ws_id), th, m["id"]))
    key = f"convsum_{int(ws_id)}" + (f"_t{th}" if th else "")
    try:
        import json
        s = json.loads(db.get_setting(key, "") or "{}")
        if int(s.get("upto", 0)) >= m["id"]:                 # the summary covered text that no longer exists -> rebuild later
            db.x("DELETE FROM settings WHERE key=?", (key,))
    except Exception:
        pass
    return {"text": ATTACH_RX.sub("", m["content"] or "").strip(), "deleted": n}


# ------------------------------------------------------------------ commands
NEW_RX = re.compile(r"^\s*(?:new|notun|natun|start)\s+(?:chat|thread|conversation)\s*(?:[:\-—]\s*(.{1,60}))?\s*[.!]*\s*$", re.I)
INC_RX = re.compile(r"^\s*(?:incognito|temp(?:orary)?|gopon|private)\s*(?:chat|mode)?\s*(?:on)?\s*[.!]*\s*$", re.I)
INC_OFF_RX = re.compile(r"^\s*(?:incognito|temp(?:orary)?|gopon|private)\s*(?:chat|mode)?\s*(?:off|end|shesh|bondho)\s*[.!]*\s*$|"
                        r"^\s*(?:main|normal)\s+chat(?:-?e)?\s*(?:e\s+(?:jao|fero))?\s*[.!]*\s*$", re.I)
PIN_RX = re.compile(r"^\s*(?:pin|unpin)\s+(?:this\s+)?(?:chat|thread)\s*[.!]*\s*$", re.I)
SEARCH_RX = re.compile(r"^\s*(?:search|find|khuj(?:o)?)\s+chats?\s*[:\-—]\s*(.{2,80})$|^\s*chat\s+(?:search|khuj(?:o)?)\s*[:\-—]\s*(.{2,80})$", re.I)
LIST_RX = re.compile(r"^\s*(?:threads?|chat\s+list|shob\s+chat|all\s+chats?)\s*[.!?]*\s*$", re.I)


def detect(text):
    t = (text or "").strip()
    if len(t) > 90:
        return None
    if PIN_RX.match(t):
        return ("thread_unpin",) if t.lower().startswith("unpin") else ("thread_pin",)
    ms = SEARCH_RX.match(t)
    if ms:
        return ("thread_search", (ms.group(1) or ms.group(2)).strip())
    if INC_OFF_RX.match(t):
        return ("thread_main",)
    if INC_RX.match(t):
        return ("thread_incognito",)
    m = NEW_RX.match(t)
    if m:
        return ("thread_new", (m.group(1) or "").strip())
    if LIST_RX.match(t):
        return ("thread_list",)
    return None


def handle(ws_id, it, user=None):
    k = it[0]
    if k in ("thread_pin", "thread_unpin"):
        t = cur(ws_id)
        if not t:
            return "📌 Main chat shobshomoy sobar upore thake — pin lagbe na. Ekta notun chat khule `pin chat` bolo."
        if not pin(ws_id, t, k == "thread_pin"):
            return "Incognito chat pin kora jay na."
        return "📌 Chat pin holo — sidebar-er upore thakbe." if k == "thread_pin" else "📍 Pin tule nilam."
    if k == "thread_search":
        rs = search(ws_id, it[1], 12)
        if not rs:
            return f"“{it[1]}” kono chat-e pai ni (incognito chat-e khujlam na)."
        return f"🔎 “{it[1]}” — {len(rs)} ta jaygay:\n" + "\n".join(f"• [{r['title']}] {'tumi' if r['role'] == 'user' else 'AI'}: {r['snippet']}" for r in rs)
    if k == "thread_new":
        new(ws_id, it[1] if len(it) > 1 else "")
        return "🆕 Notun chat shuru (ei project-er ager chat theke alada). Ager chat-e ferte sidebar/`threads` dekho."
    if k == "thread_incognito":
        new(ws_id, "", temp=True)
        return ("🕶️ Incognito chat on. Ei chat-e memory save hobe na, work-log hobe na, summary/cache hobe na. "
                "`incognito off` bolle ba chat chhere gele sob muche jabe.")
    if k == "thread_main":
        was = is_temp(ws_id)
        switch(ws_id, 0)
        return "↩️ Main chat-e ferot elam." + (" Incognito chat muche felechi." if was else "")
    rows = listing(ws_id)
    a = cur(ws_id)
    return "💬 Ei project-er chat gulo:\n" + "\n".join(f"{'👉' if r['id'] == a else '•'} {'🕶️ ' if r['temp'] else ''}{r['title']} ({r['n']} msg)" for r in rows)
