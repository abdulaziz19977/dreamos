"""Telegram control: chat with DreamOS, approve plans/permissions, press 'Ami click korechi', get results and the daily brief —
from anywhere (Qatar, phone). Uses long polling, so the PC needs NO open port and no public URL.
Security: only PAIRED chats are served. Pairing: Settings shows a 6-digit code; send `/pair 123456` to your bot once.
Every message from a paired chat goes through the same /api/chat logic (same permissions, plans, publish gate)."""
import os, random, threading, time
import httpx
from . import db

API = "https://api.telegram.org"
_started = False
_watch = {}          # run_id -> chat_id
_answer_for = {}     # chat_id -> run_id waiting for a typed answer


def token():
    return db.get_setting("telegram_token")


def chats():
    return [c for c in (db.get_setting("telegram_chat_ids") or "").split(",") if c.strip()]


def pair_code():
    c = db.get_setting("telegram_pair_code")
    if not c:
        c = f"{random.SystemRandom().randint(0, 999999):06d}"
        db.set_setting("telegram_pair_code", c)
    return c


def _call(method, **data):
    t = token()
    if not t:
        return {}
    try:
        return httpx.post(f"{API}/bot{t}/{method}", json=data, timeout=60).json()
    except Exception:
        return {}


def send(chat_id, text, buttons=None):
    for i in range(0, max(len(text), 1), 3900):
        part = text[i:i + 3900]
        data = {"chat_id": chat_id, "text": part, "disable_web_page_preview": True}
        if buttons and i + 3900 >= len(text):
            data["reply_markup"] = {"inline_keyboard": [buttons]}
        _call("sendMessage", **data)


def send_voice(chat_id, text):
    """Reply with a real voice note (same human Bangla voice as the app). Silent no-op if TTS/ffmpeg is missing."""
    import shutil, subprocess, tempfile, re as _re
    from . import voice
    text = _re.sub(r"\[\[[^\]]+\]\]|https?://\S+|[*#`_>|]", " ", text or "").strip()[:700]
    if not text or not token() or not shutil.which("ffmpeg"):
        return False
    try:
        mp3, _eng = voice.synth(text, "bn-BD")
        d = tempfile.mkdtemp()
        src, dst = os.path.join(d, "a.mp3"), os.path.join(d, "a.ogg")
        open(src, "wb").write(mp3)
        subprocess.run(["ffmpeg", "-hide_banner", "-y", "-i", src, "-c:a", "libopus", "-b:a", "48k", dst], capture_output=True, timeout=120, check=True)
        with open(dst, "rb") as fh:
            httpx.post(f"{API}/bot{token()}/sendVoice", data={"chat_id": chat_id}, files={"voice": ("don.ogg", fh, "audio/ogg")}, timeout=120)
        shutil.rmtree(d, ignore_errors=True)
        return True
    except Exception:
        return False


def _download(file_id, suffix):
    f = _call("getFile", file_id=file_id).get("result", {})
    data = httpx.get(f"{API}/file/bot{token()}/{f['file_path']}", timeout=300).content
    p = db.DATA / "meetings" / f"tg-{time.strftime('%Y%m%d-%H%M%S')}{suffix}"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def broadcast(title, body):
    for c in chats():
        send(c, f"🔔 {title}\n{body[:1500]}")


def _local_chat(ws, text):
    from .main import TOKEN
    port = int(os.environ.get("DREAMOS_PORT", "8000"))
    r = httpx.post(f"http://127.0.0.1:{port}/api/chat", json={"ws": ws, "text": text}, headers={"x-token": TOKEN}, timeout=180)
    return r.json()


def _watch_run(run_id, chat_id):
    from . import agent
    last = None
    for _ in range(3600):                       # up to ~2h
        run = agent.RUNS.get(run_id)
        if not run:
            return
        st = run.status
        if st != last:
            last = st
            if st == "needs_permission" and run.pending:
                p = run.pending
                send(chat_id, f"🔐 {p['label']} ({p['risk']})\n{p['why']}",
                     [{"text": "✅ Allow", "callback_data": f"d:{run_id}:1"}, {"text": "❌ Deny", "callback_data": f"d:{run_id}:0"}])
            elif st == "needs_login":
                send(chat_id, f"⏸ {run.needs_login_msg}", [{"text": run.btn_label or "Hoye gese", "callback_data": f"r:{run_id}"}])
            elif st == "needs_input" and run.pending_input:
                _answer_for[str(chat_id)] = run_id
                send(chat_id, f"❓ {run.pending_input['q']}\n(uttor likhe pathao)")
            elif st in ("done", "error"):
                send(chat_id, ("✅ " if st == "done" else "❌ ") + (run.result or "")[:12000])
                return
        time.sleep(2)


def handle_update(u):
    from . import agent
    if "callback_query" in u:
        cq = u["callback_query"]
        chat = str(cq.get("message", {}).get("chat", {}).get("id", ""))
        if chat not in chats():
            return
        data = cq.get("data", "")
        _call("answerCallbackQuery", callback_query_id=cq["id"])
        parts = data.split(":")
        run = agent.RUNS.get(parts[1]) if len(parts) > 1 else None
        if not run:
            send(chat, "Ei kaj ta ar active nai.")
            return
        if parts[0] == "d":
            ok, why = run.decide(parts[2] == "1", "once", via="tap")
            send(chat, "👍" if ok else f"⚠️ {why}")
        elif parts[0] == "r":
            run.ready()
        return
    msg = u.get("message") or {}
    chat = str(msg.get("chat", {}).get("id", ""))
    text = (msg.get("text") or "").strip()
    if not chat:
        return
    if chat not in chats():
        if text.startswith("/pair"):
            code = text.split()[-1] if len(text.split()) > 1 else ""
            if code and code == pair_code():
                db.set_setting("telegram_chat_ids", ",".join(chats() + [chat]))
                db.set_setting("telegram_pair_code", "")          # one-time code
                send(chat, "✅ Pair hoye geche. Ekhon DreamOS ke ekhane kaj dite paro. /help")
            else:
                time.sleep(2)
                send(chat, "Pair code bhul. DreamOS Settings e code ache: /pair 123456")
        else:
            send(chat, "Ei bot private. Age /pair <code> dao (DreamOS Settings e ache).")
        return
    long_audio = msg.get("audio") or (msg.get("voice") and int(msg["voice"].get("duration", 0)) > int(db.get_setting("tg_meeting_secs", "90") or 90))
    if long_audio:                                   # a recorded call / meeting -> notes + tasks
        a = msg.get("audio") or msg["voice"]
        try:
            p = _download(a["file_id"], ".ogg" if msg.get("voice") else os.path.splitext(a.get("file_name") or "a.mp3")[1] or ".mp3")
        except Exception as e:
            send(chat, f"Audio namate parini: {type(e).__name__}")
            return
        run = agent.start(int(db.get_setting("telegram_ws", "1") or 1), f"meeting {p}", ("meeting", str(p)), user="telegram")
        send(chat, "📝 Lomba recording — meeting notes, decision ar kaj-er list banachhi…")
        threading.Thread(target=_watch_run, args=(run.id, chat), daemon=True).start()
        return
    was_voice = bool(msg.get("voice"))
    if msg.get("voice"):
        text = _voice_text(msg["voice"]) or ""
        if not text:
            send(chat, "Voice bujhte parini (voice setup lagbe).")
            return
        send(chat, f"🎙 {text}")
    if not text:
        return
    if text in ("/start", "/help"):
        send(chat, "Likho ja korte chao, jemon: `shopnowbd.net er seo kore dao`, `aj ki korbo?`, `doctor`, `seo changes`.\n"
                   "Aro: `digest` (shoptaher hishab), `rank check`, `nojor check`, `proposal <client>: <brief>`, `ask docs: <proshno>`, `recipe <nam>`, `release <folder>: note`.\n"
                   "Plan/permission ele button chapo. /ws 2 = workspace bodlao.")
        return
    if text.startswith("/ws"):
        ws = "".join(ch for ch in text if ch.isdigit()) or "1"
        db.set_setting("telegram_ws", ws)
        send(chat, f"Workspace {ws}")
        return
    rid = _answer_for.pop(chat, None)
    if rid and agent.RUNS.get(rid) and agent.RUNS[rid].status == "needs_input":
        agent.RUNS[rid].give_answer(text)
        return
    try:
        res = _local_chat(int(db.get_setting("telegram_ws", "1") or 1), text)
    except Exception as e:
        send(chat, f"DreamOS e problem: {type(e).__name__}")
        return
    if res.get("run_id"):
        send(chat, "⏳ " + str(res.get("reply", "Kaj shuru korlam…")))
        threading.Thread(target=_watch_run, args=(res["run_id"], chat), daemon=True).start()
    else:
        send(chat, str(res.get("reply") or res.get("detail") or "…"))
        if was_voice and db.get_setting("tg_voice_reply", "1") == "1":
            threading.Thread(target=send_voice, args=(chat, res.get("speak") or res.get("reply") or ""), daemon=True).start()


def _voice_text(v):
    try:
        f = _call("getFile", file_id=v["file_id"]).get("result", {})
        audio = httpx.get(f"{API}/file/bot{token()}/{f['file_path']}", timeout=60).content
        from . import voice
        text, _engine = voice.transcribe(audio, "bn-BD")
        return text
    except Exception:
        return ""


def loop():
    while True:
        if not token():
            time.sleep(20)
            continue
        off = int(db.get_setting("telegram_offset", "0") or 0)
        r = _call("getUpdates", offset=off, timeout=50, allowed_updates=["message", "callback_query"])
        for u in r.get("result", []) or []:
            db.set_setting("telegram_offset", str(u["update_id"] + 1))
            try:
                threading.Thread(target=handle_update, args=(u,), daemon=True).start()
            except Exception:
                pass
        if not r.get("ok"):
            time.sleep(10)


def start():
    global _started
    if not _started:
        _started = True
        threading.Thread(target=loop, daemon=True).start()
