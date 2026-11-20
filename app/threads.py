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
    for r in db.q("SELECT t.*, (SELECT COUNT(*) FROM messages m WHERE m.thread=t.id) n FROM threads t WHERE t.ws_id=? ORDER BY t.id DESC", (int(ws_id),)):
        out.append({"id": r["id"], "title": r["title"] or "Notun chat", "temp": r["temp"], "n": r["n"], "ts": r["ts"]})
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


# ------------------------------------------------------------------ edit & resend
def rewind(ws_id, msg_id):
    """Delete this USER message and everything after it in the same thread. -> {"text": original text, "deleted": n} or None."""
    ensure()
    m = db.q("SELECT * FROM messages WHERE id=? AND ws_id=?", (int(msg_id), int(ws_id)), one=True)
    if not m or m["role"] != "user":
        return None
    th = int(m["thread"] or 0)
    n = db.q("SELECT COUNT(*) n FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND id>=?", (int(ws_id), th, m["id"]), one=True)["n"]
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
LIST_RX = re.compile(r"^\s*(?:threads?|chat\s+list|shob\s+chat|all\s+chats?)\s*[.!?]*\s*$", re.I)


def detect(text):
    t = (text or "").strip()
    if len(t) > 90:
        return None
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


def handle(ws_id, it):
    k = it[0]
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
