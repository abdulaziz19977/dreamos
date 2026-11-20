"""Don — Noman's assistant with a name and a human, friendly way of talking.
 "ok Don" / "hey Don" / "Don"   -> "Shuprobhat Noman! Tumi kemon acho?"
 his answer ("valo, tomar ki khobor?") -> a warm reply + today's date (English + Bangla calendar) + today's tasks, overdue ones, tomorrow.
Instant (no AI needed). Every reply also carries a Bangla-script version for the voice, so the neural Bangla voice sounds natural.
Name / voice: Settings (assistant_name, tts_voice_bn). Don never pretends to be a human if asked — it is Noman's AI assistant."""
import random
import re
import time
from . import db, tasks

STATE = {}          # ws -> {"step": "greeted", "ts": ...}
WINDOW = 600


def name():
    return (db.get_setting("assistant_name", "Don") or "Don").strip()[:30]


def owner():
    from . import profile
    return profile.owner()


def _name_rx():
    n = re.escape(name().lower())
    alias = "|ডন" if name().lower() == "don" else ""
    return rf"(?:{n}{alias})"


def is_wake(text):
    return bool(re.match(rf"^\s*(?:ok(?:ay)?|okey|hey|hi|hello|hlw|oi|o|ওকে|হেই|হাই|হ্যালো)?\s*[,!]?\s*{_name_rx()}\s*(?:bhai|vai)?\s*[!.?,]*\s*$", text.strip().lower()))


def strip_name(text):
    """'Don, aj ki kaj?' -> 'aj ki kaj?'"""
    m = re.match(rf"^\s*(?:ok(?:ay)?|hey|hi|oi)?\s*,?\s*{_name_rx()}\s*[,:!\-]\s*(.+)$", text, re.I | re.S)
    return m.group(1).strip() if m else text


def _part_of_day(h):
    if 4 <= h < 12:
        return ("Shuprobhat", "শুভ সকাল")
    if 12 <= h < 16:
        return ("Shubho dupur", "শুভ দুপুর")
    if 16 <= h < 19:
        return ("Shubho bikal", "শুভ বিকাল")
    return ("Shubho shondha" if h < 21 else "Eto rate-o kaj?", "শুভ সন্ধ্যা" if h < 21 else "এত রাতেও কাজ?")


def greet(ws_id):
    n = owner()
    pod, pod_bn = _part_of_day(tasks.now().hour)
    choices = [
        (f"{pod} {n}! Tumi kemon acho?", f"{pod_bn} {n}! তুমি কেমন আছো?"),
        (f"Hi {n}! Kemon acho tumi?", f"হাই {n}! কেমন আছো তুমি?"),
        (f"Ji {n}, ami ekhane. Kemon acho?", f"জি {n}, আমি এখানে। কেমন আছো?"),
        (f"Assalamu alaikum {n}! Shob thik? Kemon acho?", f"আসসালামু আলাইকুম {n}! সব ঠিক? কেমন আছো?"),
    ]
    STATE[ws_id] = {"step": "greeted", "ts": time.time()}
    return random.choice(choices)


POS = r"\b(valo|bhalo|bhalo achi|valo achi|alhamdulillah|alhamdulilah|fine|good|great|onek valo|khub valo|thik achi|bindas|ভালো|আলহামদুলিল্লাহ)\b"
NEG = r"\b(valo na|bhalo na|kharap|mon kharap|tired|klanto|osustho|sick|jor|matha betha|tension|chinta|stress|beshi kaj|ঘুম|খারাপ|ক্লান্ত|অসুস্থ)\b"
ASK_BACK = r"(tomar|tmr|tumi|apnar|your|you)\s*(ki|kemon|kmn|khobor|kobor|how)|ki khobor|kmn acho|kemon acho|how are you|তোমার কী খবর|তুমি কেমন"


def in_conversation(ws_id):
    s = STATE.get(ws_id)
    return bool(s) and time.time() - s["ts"] < WINDOW


def followup(ws_id, text):
    """His reply to the greeting -> (text, speak) or None if this is not that reply."""
    s = STATE.get(ws_id)
    if not s or time.time() - s["ts"] > WINDOW or len(text) > 160:
        return None
    low = text.lower()
    mood_words = re.search(POS, low) or re.search(NEG, low) or re.search(ASK_BACK, low)
    if not (mood_words or len(text.split()) <= 4):
        return None
    if not mood_words:                          # a short COMMAND ("pc check", "install: vlc") is not a reply to "kemon acho"
        try:
            from . import agent, chatweb, workmemory, talk
            if agent.detect(text) or chatweb.explicit(text) or workmemory.detect(text) or talk.detect(text):
                return None
        except Exception:
            pass
    STATE.pop(ws_id, None)
    n = owner()
    if re.search(NEG, low):
        mood = random.choice([
            (f"Shune kharap laglo, {n}. Aj beshi chap nio na, joruri kaj gula age shesh kori, baki ta ami guchiye rakhbo.",
             f"শুনে খারাপ লাগলো, {n}। আজ বেশি চাপ নিও না, জরুরি কাজগুলো আগে শেষ করি, বাকিটা আমি গুছিয়ে রাখবো।"),
            (f"Ektu bishram nio {n}. Pani khao, ekta break nao. Ami pashe achi, chhoto chhoto kore kori.",
             f"একটু বিশ্রাম নিও {n}। পানি খাও, একটা ব্রেক নাও। আমি পাশে আছি, ছোট ছোট করে করি।"),
        ])
    elif re.search(POS, low):
        mood = random.choice([("Shune bhalo laglo!", "শুনে ভালো লাগলো!"), (f"Alhamdulillah, {n}!", f"আলহামদুলিল্লাহ, {n}!"), ("Darun!", "দারুণ!")])
    else:
        mood = ("Accha.", "আচ্ছা।")
    back = ("", "")
    if re.search(ASK_BACK, low):
        back = random.choice([(" Ami-o bhalo achi, tomar kaj gula guchiye rekhechi.", " আমিও ভালো আছি, তোমার কাজগুলো গুছিয়ে রেখেছি।"),
                              (" Amar khobor bhalo, tomar jonno ready.", " আমার খবর ভালো, তোমার জন্য রেডি।")])
    return day_brief(ws_id, mood[0] + back[0], mood[1] + back[1])


def day_brief(ws_id, lead="", lead_bn=""):
    today = tasks.now().date()
    text = (lead + "\n\n" if lead else "") + f"📅 Aj {tasks.day_line(today)}\n\n" + tasks.day_report(ws_id, today)
    try:
        from . import recall
        fl = recall.followup_line(ws_id, today)
        if fl:
            text += f"\n\n💭 {fl}"
    except Exception:
        pass
    nxt = tasks.for_day(ws_id, today.fromordinal(today.toordinal() + 1))
    if nxt:
        text += f"\n\nKal-er jonno {len(nxt)} ta kaj save kora ache."
    if tasks.for_day(ws_id, today) or tasks.overdue(ws_id):
        text += "\n\nNotun kaj bolle save kore rakhbo, jemon: `task: kal 4tay client meeting`"
    speak = (lead_bn + " " if lead_bn else "") + tasks.day_line(today, script=True) + "। " + tasks.day_report(ws_id, today, script=True)
    if nxt:
        speak += f" কালকের জন্য {str(len(nxt)).translate(tasks.EN_TO_BN_DIGITS)}টা কাজ সেভ করা আছে।"
    return text, speak


def hello_once(ws_id):
    """First time DreamOS is opened each day: Don greets by himself. -> (text, speak) or None."""
    key = f"don_hello_ws{ws_id}"
    today = tasks.now().date().isoformat()
    if db.get_setting(key) == today or db.get_setting("don_auto_hello", "1") != "1":
        return None
    db.set_setting(key, today)
    return greet(ws_id)


def prompt_block():
    """Persona for the normal AI chat."""
    return (f"Your name is {name()}. You are {owner()}'s personal assistant: talk like a warm, friendly human colleague — natural short sentences, "
            f"'tumi' form, use his name now and then, a little humour when it fits, no robotic lists in casual talk. "
            f"Language: casual chat in Banglish like he writes; but when he asks for Bangla / বাংলা ('Bangla te', 'Banglay'), or writes in Bangla script, "
            f"or the text is for customers/social media in Bangla, write in proper Bangla script (বাংলা). "
            f"If he asks whether you are human, say honestly that you are his AI assistant {name()}.\n")
