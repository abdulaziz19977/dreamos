"""Phase 3: WhatsApp drafts (wa.me, you send), Chatwoot send only after approval, meeting notes -> tasks, Telegram long voice -> meeting,
voice replies, recording upload, PWA icons."""
import base64, json
from urllib.parse import unquote
from fastapi.testclient import TestClient
from app import db, agent, meeting, tasks, telegram, clients
from app.tools import whatsapp, inbox, connect
import app.main as m

c = TestClient(m.app)
A = {"x-token": m.TOKEN}


class Ctx:
    ws_id = 1
    def __init__(self, allow=True): self.allow, self.asked = allow, []
    def need(self, scope, target, why):
        self.asked.append((scope, why)); return self.allow
    def log(self, m): pass


def test_whatsapp_number_and_draft_link():
    assert whatsapp.norm_number("01712-345678") == "8801712345678" and whatsapp.norm_number("+974 5555 1234") == "97455551234"
    assert whatsapp.norm_number("abc") == ""
    llm = lambda ws, s, u, t="write": "Assalamu alaikum Rahim bhai, website-ta 2 din por deliver korbo. Dhonnobad!"
    out = whatsapp.draft(Ctx(), "01712345678", "delivery 2 din late", llm)
    assert "[[link:https://wa.me/8801712345678?text=" in out and "Send chapbe" in out
    assert "Rahim bhai" in unquote(out.split("text=")[1].split("|")[0])
    print(clients.client_add(1, "Karim Traders | phone: 01811111111"))
    assert "8801811111111" in whatsapp.draft(Ctx(), "karim traders", "invoice reminder", llm)
    clients.client_add(1, "No Phone Ltd")
    assert "phone number save kora nai" in whatsapp.draft(Ctx(), "No Phone Ltd", "hi", llm)
    assert agent.detect("whatsapp 01712345678: delivery late hobe") == ("whatsapp", "01712345678", "delivery late hobe")
    assert agent.detect("inbox send 12") == ("inbox_send", "12")


def test_chatwoot_send_needs_approval_and_clean_draft(monkeypatch):
    connect.add(1, "chatwoot", "chatwoot", "https://help.example.com", {"token": "cw-secret-token-123", "account_id": "7"})
    sent = []
    monkeypatch.setattr(inbox, "_req", lambda row, method, path, params=None, body=None: sent.append((method, path, body)) or ({}, {}))
    inbox._DRAFTS[(1, 12)] = "Category: order\nDraft reply: Apnar order kal deliver hobe.\nEscalate: no\nMissing info: -"
    cx = Ctx(allow=False)
    assert inbox.send(cx, 12).startswith("DENIED") and sent == [] and cx.asked[0][0] == "message.send" and "kal deliver" in cx.asked[0][1]
    assert inbox.send(Ctx(), 12).startswith("✅") and sent[0][2] == {"content": "Apnar order kal deliver hobe.", "message_type": "outgoing", "private": False}
    inbox._DRAFTS[(1, 13)] = "Draft reply: price [CONFIRM: package] taka"
    assert "pathabo na" in inbox.send(Ctx(), 13) and len(sent) == 1
    db.x("DELETE FROM connectors WHERE name='chatwoot'")


def test_meeting_notes_make_tasks_and_file(monkeypatch, tmp_path):
    ws = db.x("INSERT INTO workspaces(name,folder,created) VALUES('Meet WS',?,0)", (str(tmp_path),))
    rec = db.DATA / "meetings" / "rec-test.webm"
    rec.parent.mkdir(parents=True, exist_ok=True); rec.write_bytes(b"x" * 5000)
    monkeypatch.setattr(meeting, "transcribe_file", lambda p, ws_id=0, log=None: ("[00:01] Rahim: website 5 page, phone 01712345678\n[00:30] Noman: kal 4tay design pathabo", "whisper"))
    seen = []
    def llm(ws_id, s, u, t="write"):
        seen.append(u)
        return json.dumps({"title": "Rahim website call", "summary": "5 page site.", "decisions": ["5 page"],
                           "actions": [{"task": "Design pathano", "who": "Noman", "when": "kal 4tay"}, {"task": "Content pathano", "who": "Rahim", "when": ""}],
                           "open_questions": [], "followup_message": "Rahim bhai, kal 4tay design pathabo."})
    cx = Ctx()
    cx.ws_id = ws
    out = meeting.run(cx, str(rec), llm)
    assert "01712345678" not in seen[0]                                    # masked before the AI
    assert "1 ta kaj task-e rakhlam" in out and "Rahim: Content pathano" in out and "Design pathano" in out
    t = db.q("SELECT * FROM tasks WHERE ws_id=?", (ws,), one=True)
    assert t["title"] == "Design pathano" and t["due_time"] == "16:00"
    md = next((tmp_path / "meetings").glob("*.md"))
    assert "## Decisions" in md.read_text() and (md.with_suffix(".webm")).exists() and not rec.exists() and cx.asked == []
    assert "pai ni" in meeting.run(Ctx(), str(tmp_path / "nope.mp3"), llm)
    assert agent.detect("meeting ~/Downloads/call.m4a") == ("meeting", "~/Downloads/call.m4a")


def test_meeting_upload_starts_run(monkeypatch):
    started = {}
    class R: id = "run123"
    monkeypatch.setattr(agent, "start", lambda ws, text, intent, user=None: started.update(intent=intent) or R())
    r = c.post("/api/meeting", json={"ws": 1, "b64": base64.b64encode(b"a" * 5000).decode(), "mime": "audio/webm"}, headers=A).json()
    assert r["run_id"] == "run123" and started["intent"][0] == "meeting" and started["intent"][1].endswith(".webm")
    assert c.post("/api/meeting", json={"ws": 1, "b64": "aaaa"}, headers=A).status_code == 400


def test_telegram_long_voice_meeting_and_voice_reply(monkeypatch, tmp_path):
    db.set_setting("telegram_token", "1:ABC"); db.set_setting("telegram_chat_ids", "77")
    sent, started, voiced = [], {}, []
    monkeypatch.setattr(telegram, "send", lambda chat, text, buttons=None: sent.append(text))
    monkeypatch.setattr(telegram, "_download", lambda fid, suf: tmp_path / ("x" + suf))
    class R: id = "r1"
    monkeypatch.setattr(agent, "start", lambda ws, text, intent, user=None: started.update(intent=intent) or R())
    monkeypatch.setattr(telegram, "_watch_run", lambda rid, chat: None)
    telegram.handle_update({"message": {"chat": {"id": 77}, "voice": {"file_id": "f1", "duration": 300}}})
    assert started["intent"][0] == "meeting" and "meeting notes" in sent[-1]
    monkeypatch.setattr(telegram, "_voice_text", lambda v: "aj ki kaj")
    monkeypatch.setattr(telegram, "_local_chat", lambda ws, text: {"reply": "Aj 1 ta kaj", "speak": "আজ একটা কাজ"})
    monkeypatch.setattr(telegram, "send_voice", lambda chat, text: voiced.append(text))
    import threading
    monkeypatch.setattr(threading, "Thread", lambda target, args=(), daemon=None: type("T", (), {"start": lambda self: target(*args)})())
    telegram.handle_update({"message": {"chat": {"id": 77}, "voice": {"file_id": "f2", "duration": 5}}})
    assert sent[-1] == "Aj 1 ta kaj" and voiced == ["আজ একটা কাজ"]
    db.x("DELETE FROM settings WHERE key LIKE 'telegram_%'")


def test_pwa_icons_and_sw():
    man = c.get("/manifest.webmanifest").json()
    assert any(i["sizes"] == "512x512" for i in man["icons"]) and c.get("/static/icon-192.png").status_code == 200
    assert "notificationclick" in c.get("/sw.js").text
