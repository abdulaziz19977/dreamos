"""Tasks (date/day-wise, Banglish parser, repeats, reminders) and Don (wake word, greeting -> mood -> date + today's tasks, Bangla voice)."""
import datetime as dt, time
from fastapi.testclient import TestClient
from app import db, tasks, persona, voice
import app.main as m

c = TestClient(m.app)
A = {"x-token": m.TOKEN}
WED = dt.date(2026, 11, 11)


def test_parser_banglish_dates_times_repeats():
    P = lambda s: tasks.parse_when(s, WED)[:3]
    assert P("kal bikal 4tay Rahim-er sathe meeting") == (dt.date(2026, 11, 12), "16:00", "")
    assert P("15 tarikh invoice pathate hobe")[0] == dt.date(2026, 11, 15)
    assert P("5 tarikh rent")[0] == dt.date(2026, 12, 5)                     # passed this month -> next month
    assert P("proti shukrobar report")[1:] == ("", "weekly:4") and P("proti shukrobar report")[0] == dt.date(2026, 11, 13)
    assert P("protidin sokal 9tay email")[1:] == ("09:00", "daily")
    assert P("agami shombar 10:30 am dentist") == (dt.date(2026, 11, 16), "10:30", "")
    assert P("porshu rat 9tay call") == (dt.date(2026, 11, 13), "21:00", "")
    assert P("20 Nov demo")[0] == dt.date(2026, 11, 20) and P("3 din por renew")[0] == dt.date(2026, 11, 14)
    assert P("next week launch")[0] == dt.date(2026, 11, 16) and P("১৫ তারিখ মিটিং")[0] == dt.date(2026, 11, 15)
    assert P("Logo design finish") == (None, "", "")
    d, tm, rep, rest = tasks.parse_when("15 tarikh client invoice pathate hobe, save kore rakho", WED)
    assert tasks.clean_title(rest) == "Client invoice pathate hobe"
    assert tasks.bangla_date(dt.date(2026, 4, 14)) == (1, "Boishakh", 1433) and tasks.bangla_date(WED) == (26, "Kartik", 1433)
    assert tasks.bangla_date(dt.date(2026, 11, 16))[:2] == (1, "Ogrohayon")


def test_add_list_done_repeat_move_delete():
    ws = db.x("INSERT INTO workspaces(name,created) VALUES('Task WS',0)")
    today = tasks.now().date()
    t, sp = tasks.handle(ws, ("task_add", "aj sondha 7tay family dinner"))
    assert "Family dinner" in t and "7:00 PM" in t and "সেভ" in sp
    t2 = tasks.add(ws, "protidin sokal 9tay email check")
    assert t2["repeat"] == "daily"
    old = db.x("INSERT INTO tasks(ws_id,title,due_date,created) VALUES(?,?,?,0)", (ws, "Purono kaj", (today - dt.timedelta(days=2)).isoformat()))
    rep = tasks.day_report(ws, today)
    assert "Family dinner" in rep and "Purono kaj" in rep and "baki" in rep
    assert "আজ" in tasks.day_report(ws, today, script=True)
    out, sp = tasks.handle(ws, ("task_done", t2["id"]))
    assert "Shabash" in out and db.q("SELECT COUNT(*) n FROM tasks WHERE ws_id=? AND title='Email check'", (ws,), one=True)["n"] == 2   # next one made
    out, _ = tasks.handle(ws, ("task_move", old, "shukrobar 4tay"))
    assert "Shukrobar" in out and tasks.get(old)["due_time"] == "16:00"
    assert "muche" in tasks.handle(ws, ("task_del", old))[0] and tasks.get(old) is None
    assert "pai ni" in tasks.handle(ws + 999, ("task_done", t2["id"]))[0]          # other project's task can't be touched
    assert "Samner" in tasks.week_report(ws + 500)


def test_reminder_15_minutes_before():
    ws = db.x("INSERT INTO workspaces(name,created) VALUES('Rem WS',0)")
    n = tasks.now()
    soon = (n + dt.timedelta(minutes=10)).strftime("%H:%M")
    later = (n + dt.timedelta(minutes=50)).strftime("%H:%M")
    if soon < n.strftime("%H:%M") or later < soon:          # near midnight: skip
        return
    a = db.x("INSERT INTO tasks(ws_id,title,due_date,due_time,created) VALUES(?,?,?,?,0)", (ws, "Client call", n.date().isoformat(), soon))
    db.x("INSERT INTO tasks(ws_id,title,due_date,due_time,created) VALUES(?,?,?,?,0)", (ws, "Later", n.date().isoformat(), later))
    got = [r["id"] for r in tasks.due_reminders(15)]
    assert a in got and all(tasks.get(i)["title"] != "Later" for i in got) and tasks.due_reminders(15) == []


def test_don_wake_greet_mood_brief_and_chat_api():
    assert persona.is_wake("ok Don") and persona.is_wake("hey don!") and persona.is_wake("Don") and persona.is_wake("ওকে ডন")
    assert not persona.is_wake("don't do that") and not persona.is_wake("ok done with it")
    assert persona.strip_name("Don, aj ki kaj?") == "aj ki kaj?"
    r = c.post("/api/chat", json={"ws": 1, "text": "ok Don"}, headers=A).json()
    assert r["model"] == "Don" and "Noman" in r["reply"] and "?" in r["reply"] and any("ঀ" <= ch <= "৿" for ch in r["speak"])
    tasks.add(1, "aj rat 11tay backup check")
    r = c.post("/api/chat", json={"ws": 1, "text": "valo, tomar ki khobor?"}, headers=A).json()
    assert tasks.day_line() in r["reply"] and "Backup check" in r["reply"]
    assert ("Ami-o bhalo" in r["reply"] or "Amar khobor" in r["reply"])
    assert "আজ" in r["speak"]
    r = c.post("/api/chat", json={"ws": 1, "text": "Don, aj ki kaj?"}, headers=A).json()
    assert r["task_type"] == "tasks" and "Backup check" in r["reply"]
    r = c.post("/api/chat", json={"ws": 1, "text": "kal 4tay Rahim meeting save kore rakho"}, headers=A).json()
    assert r["task_type"] == "tasks" and "Rahim meeting" in r["reply"]
    persona.STATE.clear()
    assert persona.followup(1, "valo") is None                       # no greeting -> not a follow-up
    st = c.get("/api/state?ws=1", headers=A).json()
    assert st["assistant"] == "Don"


def test_negative_mood_is_kind():
    persona.greet(1)
    t, sp = persona.followup(1, "valo na, khub tired")
    assert ("kharap laglo" in t or "bishram" in t) and "📅" in t


def test_tasks_api(monkeypatch):
    r = c.post("/api/tasks", json={"ws": 1, "text": "porshu sokal 10tay bank"}, headers=A).json()
    assert "Bank" in r["reply"]
    lst = c.get("/api/tasks?ws=1&scope=week", headers=A).json()
    tid = next(t["id"] for t in lst["items"] if t["title"] == "Bank")
    assert "Bank" in lst["lines"][str(tid)]
    assert "Shabash" in c.post(f"/api/tasks/{tid}", json={"ws": 1, "action": "done"}, headers=A).json()["reply"]
    assert c.post(f"/api/tasks/{tid}", json={"ws": 1, "action": "x"}, headers=A).status_code == 400


def test_banglish_spoken_in_bangla_script(monkeypatch):
    monkeypatch.setattr(voice, "_fast_ai", lambda t, ws=0: "আজ তোমার দুইটা কাজ আছে, প্রথমটা ক্লায়েন্ট মিটিং।")
    assert voice.to_bangla_script("Aj tomar duita kaj ache, prothomta client meeting.", 1).startswith("আজ")
    assert voice.to_bangla_script("আজ তোমার কাজ আছে", 1) == "আজ তোমার কাজ আছে"
    db.set_setting("tts_banglish", "0")
    assert voice.to_bangla_script("Aj tomar duita kaj ache, prothomta client meeting.", 1).startswith("Aj")
    db.set_setting("tts_banglish", "1")


def test_bangla_voice_without_ai_is_instant_local(monkeypatch):
    from app import banglish
    def boom(t, ws=0):
        raise RuntimeError("timeout")
    monkeypatch.setattr(voice, "_fast_ai", boom)
    out = voice.to_bangla_script("Shune bhalo laglo, kal tomar 3 ta kaj ache.", 1)
    assert out.startswith("শুনে ভালো লাগলো") and "৩" in out and "কাজ আছে" in out
    assert banglish.to_bangla("shopnowbd.net er jonno") == "shopnowbd.net এর জন্য"
    assert voice.EMOJI.sub("", "📅 Aj ☐ kaj") == " Aj  kaj"


def test_voice_bangla_script_sentences():
    ws = db.x("INSERT INTO workspaces(name,created) VALUES('Voice WS',0)")
    D = tasks.detect
    i = D("কাল বিকাল সাড়ে চারটায় রহিমের সাথে মিটিং সেভ করে রাখো")
    assert i[0] == "task_add"
    t = tasks.add(ws, i[1])
    assert t["title"] == "রহিমের সাথে মিটিং" and t["due_time"] == "16:30"
    t = tasks.add(ws, D("১৫ তারিখে ক্লায়েন্টের ইনভয়েস পাঠাতে হবে, মনে করিয়ে দিও")[1])
    assert t["due_date"].endswith("-15") and "ইনভয়েস" in t["title"]
    assert tasks.add(ws, "প্রতিদিন সকাল নয়টায় ইমেইল চেক")["repeat"] == "daily"
    assert D("শুক্রবার দুপুর দুইটায় জুমা রেখে দাও")[0] == "task_add"
    assert D("আজকে কী কী কাজ আছে")[0] == "task_day" and D("কালকে কী কাজ আছে")[0] == "task_day" and D("এই সপ্তাহের কাজ") == ("task_week",)
    assert D("তিন নম্বর কাজ শেষ") == ("task_done", 3) and D("টাস্ক ডিলিট ৪") == ("task_del", 4)
    assert tasks.normalize("kal sare char tay Karim meeting") == "kal 4:30 Karim meeting"
    assert tasks.normalize("পৌনে পাঁচটায়") == "4:45" and D("আমি ভালো আছি") is None and D("বিকালে কি করবা") is None


def test_review_carry_routines_and_daily_hello():
    from app import agent, routines
    ws = db.x("INSERT INTO workspaces(name,created) VALUES('Review WS',0)")
    a = tasks.add(ws, "aj 11tay report")
    b = tasks.add(ws, "aj rat 10tay backup")
    tasks.set_done(ws, a["id"])
    out, sp = tasks.handle(ws, ("task_review",))
    assert "Shesh 1" in out and "Baki 1" in out and "baki kal" in out and "আজ" in sp
    assert agent.detect("aj ki holo") == ("task_review",) and agent.detect("baki kal") == ("task_carry",)
    out, _ = tasks.handle(ws, ("task_carry",))
    assert "1 ta" in out and tasks.get(b["id"])["due_date"] == (tasks.now().date() + dt.timedelta(days=1)).isoformat()
    assert agent.detect("routines") == ("routines",) and agent.detect("routine on seo shopnowbd.net") == ("routine_on", "seo", "shopnowbd.net")
    assert "Site-er naam" in routines.turn_on(ws, "seo")
    assert "chalu" in routines.turn_on(ws, "seo", "shopnowbd.net")
    rows = db.q("SELECT * FROM workflows WHERE ws_id=?", (ws,))
    assert rows[0]["command"] == "seo plan shopnowbd.net" and rows[0]["schedule"] == "weekly mon 10:00"
    assert "chalu" in routines.turn_on(ws, "morning") and len(db.q("SELECT * FROM workflows WHERE ws_id=?", (ws,))) == 4
    assert "🟢 morning" in routines.listing(ws) and "3 ta job" in routines.turn_off(ws, "morning")
    assert agent.detect("aj ki holo") and agent.detect("brief") == ("brief",)          # morning/evening jobs resolve
    db.x("DELETE FROM settings WHERE key=?", (f"don_hello_ws{ws}",))
    r = c.get(f"/api/don/hello?ws={ws}", headers=A).json()
    assert r["model"] == "Don" and "Noman" in r["reply"] and r["speak"]
    assert c.get(f"/api/don/hello?ws={ws}", headers=A).json() == {}                 # only once a day
