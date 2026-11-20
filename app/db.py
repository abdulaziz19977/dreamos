"""SQLite storage: workspaces, messages, memory, feedback, approvals, usage, cache, settings."""
import os, sqlite3, time, json, hashlib, threading
from pathlib import Path

DATA = Path(os.environ.get("DREAMOS_DATA") or Path(__file__).resolve().parent.parent / "data")
DATA.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / "dreamos.db"
_lock = threading.Lock()


def conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, brand_voice TEXT DEFAULT '',
  rules TEXT DEFAULT '', monthly_budget REAL DEFAULT 20, created REAL);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, role TEXT, content TEXT,
  model TEXT, task_type TEXT, cost REAL DEFAULT 0, ts REAL);
CREATE TABLE IF NOT EXISTS memories(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, kind TEXT, text TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS feedback(
  id INTEGER PRIMARY KEY AUTOINCREMENT, msg_id INTEGER, task_type TEXT, model TEXT, score INTEGER, ts REAL);
CREATE TABLE IF NOT EXISTS approvals(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, action TEXT, detail TEXT,
  status TEXT DEFAULT 'pending', ts REAL);
CREATE TABLE IF NOT EXISTS usage(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, ws_id INTEGER, model TEXT, in_tok INTEGER, out_tok INTEGER, cost REAL);
CREATE TABLE IF NOT EXISTS cache(hash TEXT PRIMARY KEY, response TEXT, model TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS grants(
  id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT, level TEXT, target TEXT DEFAULT '', expires REAL, used INTEGER DEFAULT 0, ts REAL);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, run_id TEXT, tool TEXT, scope TEXT, target TEXT, ok INTEGER, detail TEXT);
CREATE TABLE IF NOT EXISTS notes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, title TEXT, body TEXT, read INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS workflows(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, name TEXT, command TEXT, schedule TEXT, last_run REAL DEFAULT 0, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, role TEXT DEFAULT 'operator', token_hash TEXT, workspaces TEXT DEFAULT '*', created REAL);
CREATE TABLE IF NOT EXISTS runs(
  id TEXT PRIMARY KEY, ts REAL, ws_id INTEGER, user TEXT, text TEXT, status TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS connectors(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER DEFAULT 0, name TEXT, preset TEXT, base_url TEXT, auth_type TEXT,
  secret_json TEXT DEFAULT '{}', created REAL, UNIQUE(ws_id, name));
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, title TEXT, due_date TEXT DEFAULT '', due_time TEXT DEFAULT '',
  repeat TEXT DEFAULT '', done INTEGER DEFAULT 0, done_at REAL, reminded INTEGER DEFAULT 0, notes TEXT DEFAULT '', created REAL);
CREATE INDEX IF NOT EXISTS tasks_due ON tasks(ws_id, done, due_date);
CREATE TABLE IF NOT EXISTS cmdcount(norm TEXT, ws_id INTEGER, n INTEGER DEFAULT 0, PRIMARY KEY(norm, ws_id));
"""

DEFAULT_WORKSPACES = [      # a fresh install starts with one project; you add your own (and client) projects
    ("DreamLance IT", "Professional, clear, solution-focused. Tech agency voice.", "", 30),
]
PROJECT_COLS = (("kind", "TEXT DEFAULT 'own'"), ("client", "TEXT DEFAULT ''"), ("folder", "TEXT DEFAULT ''"),
                ("notes", "TEXT DEFAULT ''"), ("archived", "INTEGER DEFAULT 0"))


def init():
    with _lock, conn() as c:
        c.executescript(SCHEMA)
        try:
            c.execute("ALTER TABLE memories ADD COLUMN emb TEXT")  # semantic-recall vector (JSON), filled lazily
        except Exception:
            pass
        have = {r[1] for r in c.execute("PRAGMA table_info(workspaces)").fetchall()}
        for col, typ in PROJECT_COLS:          # workspaces are "projects" now (own or client)
            if col not in have:
                c.execute(f"ALTER TABLE workspaces ADD COLUMN {col} {typ}")
        if c.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0] == 0:
            for n, v, r, b in DEFAULT_WORKSPACES:
                c.execute("INSERT INTO workspaces(name,brand_voice,rules,monthly_budget,created) VALUES(?,?,?,?,?)",
                          (n, v, r, b, time.time()))
    try:
        from . import threads
        threads.ensure()
    except Exception:
        pass
    try:
        from . import vault
        vault.migrate()          # encrypt plaintext secrets from older versions
    except Exception:
        pass


def q(sql, args=(), one=False):
    with _lock, conn() as c:
        rows = c.execute(sql, args).fetchall()
    rows = [dict(r) for r in rows]
    return (rows[0] if rows else None) if one else rows


def x(sql, args=()):
    with _lock, conn() as c:
        cur = c.execute(sql, args)
        return cur.lastrowid


def get_setting(key, default=""):
    r = q("SELECT value FROM settings WHERE key=?", (key,), one=True)
    if not r:
        return default
    from . import vault
    v = vault.dec(r["value"]) if vault.is_secret(key) else r["value"]
    return v if v != "" or not vault.is_secret(key) else default


def set_setting(key, value):
    from . import vault
    if vault.is_secret(key):
        value = vault.enc(value)
    x("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def cache_key(ws_id, text, task_type):
    return hashlib.sha256(f"{ws_id}|{task_type}|{text.strip().lower()}".encode()).hexdigest()


def month_spend(ws_id):
    start = time.time() - 30 * 86400
    r = q("SELECT COALESCE(SUM(cost),0) s FROM usage WHERE ws_id=? AND ts>?", (ws_id, start), one=True)
    return r["s"]


def get_setting_ws(ws_id, key, default=""):
    """Per-workspace value (client's own Woo/Meta keys) with fallback to the global value."""
    v = get_setting(f"ws{ws_id}:{key}") if ws_id else ""
    return v or get_setting(key, default)


def set_setting_ws(ws_id, key, value):
    set_setting(f"ws{ws_id}:{key}", value)
