"""Arabic (Gulf dialect) content engine for Noman's Reels / short videos.

  arabic <topic> [N]      N (default 10, max 30) new Gulf-Arabic words/phrases about the topic. Each one: an emoji, the Arabic WITH
                          ḥarakāt, a simple pronunciation (digits only for the two hard sounds: 3 = ع, 7 = ح), the English meaning,
                          and a one-line Reel caption idea. Words you already used are never repeated (tracked across 30–60 videos).
  arabic seen             how many words are already used / the latest ones
  arabic reset            forget the used-list (start fresh)
  arabic starter          start with the built-in checked starter set (no AI needed)

With an AI key the words come from the model (told: Gulf/Khaleeji dialect, no repeats). Without one, the built-in starter set is used.
Always have a native speaker glance at AI-made Arabic before you post — dialects vary and I can't hear it."""
import re
import time
from pathlib import Path

from . import db

HARAKAT = "ًٌٍَُِّْٰ"
_ARABIC_RX = re.compile(r"[؀-ۿ]")
_DIGIT_FIX = {"2": "", "4": "th", "5": "kh", "6": "t", "8": "gh", "9": "s"}     # only 3 (ع) and 7 (ح) stay as digits

# (emoji, Arabic with ḥarakāt, pronunciation, English, topic)
STARTER = [
    ("👋", "هَلَا", "hala", "Hello (Gulf greeting)", "greetings"),
    ("🤝", "مَرْحَبًا", "mar7aba", "Welcome / hello", "greetings"),
    ("🙂", "شْلُونَك؟", "shlonak?", "How are you? (to a man)", "greetings"),
    ("🗣️", "شَخْبَارَك؟", "shakhbarak?", "What's your news? (How are things?)", "greetings"),
    ("👍", "زَيْن", "zain", "Good / fine", "daily"),
    ("🙏", "شُكْرًا", "shukran", "Thank you", "daily"),
    ("🤲", "عَفْوًا", "3afwan", "You're welcome / excuse me", "daily"),
    ("🕌", "إِنْ شَاءَ اللّٰه", "in shaa Allah", "God willing", "daily"),
    ("🚀", "يَلَّا", "yalla", "Let's go! / Come on!", "daily"),
    ("✅", "خَلَاص", "khalaas", "Done / enough / that's it", "daily"),
    ("👌", "طَيِّب", "tayyib", "OK / alright / good", "daily"),
    ("⏰", "الْحِين", "el7een", "Now (Gulf)", "time"),
    ("🙋", "أَبْغَى", "abgha", "I want (Gulf)", "daily"),
    ("❓", "وِشْ", "wish", "What? (Najdi/Saudi)", "questions"),
    ("🤔", "لِيش", "leish", "Why?", "questions"),
    ("📍", "وَيْن", "wain", "Where?", "questions"),
    ("🫶", "حَبِيبِي", "7abibi", "My dear (to a man)", "friends"),
    ("🧑‍🤝‍🧑", "صَدِيق", "sadeeq", "Friend", "friends"),
    ("🧑‍🤝‍🧑", "رَفِيج", "rafeej", "Buddy / mate (Gulf)", "friends"),
    ("🍬", "حِلْو", "7ilw", "Sweet / nice", "food"),
    ("☕", "قَهْوَة", "gahwa", "Coffee (Gulf pronounces the q as g)", "food"),
    ("🌴", "تَمْر", "tamr", "Dates (the fruit)", "food"),
    ("💧", "مَيّ", "mai", "Water (Gulf)", "food"),
    ("🍚", "أَكْل", "akl", "Food", "food"),
    ("🏠", "بَيْت", "bait", "House / home", "places"),
    ("🚗", "سَيَّارَة", "sayyara", "Car", "places"),
    ("🕌", "مَسْجِد", "masjid", "Mosque", "places"),
    ("🛍️", "سُوق", "soog", "Market / souq (Gulf g sound)", "places"),
    ("🔥", "حَارّ", "7aarr", "Hot", "weather"),
    ("❄️", "بَارِد", "baarid", "Cold", "weather"),
    ("☀️", "شَمْس", "shams", "Sun", "weather"),
    ("😅", "مُشْكِلَة", "mushkila", "Problem", "daily"),
    ("🙌", "مَا فِي مُشْكِلَة", "maa fi mushkila", "No problem", "daily"),
    ("💼", "شُغْل", "shughl", "Work / job", "work"),
    ("📞", "تَعَال", "ta3aal", "Come here / come", "daily"),
    ("🚶", "رُوح", "rooh", "Go (command, to a man)", "daily"),
    ("😴", "تَعْبَان", "ta3baan", "Tired", "feelings"),
    ("😊", "مَبْسُوط", "mabsoot", "Happy", "feelings"),
    ("💰", "فُلُوس", "fuloos", "Money", "work"),
    ("📱", "جَوَّال", "jawwaal", "Mobile phone (Gulf)", "work"),
]


# ------------------------------------------------------------------ storage (no-repeat tracker)
def ensure():
    db.x("CREATE TABLE IF NOT EXISTS arabic_seen(ws_id INTEGER, k TEXT, ar TEXT, roman TEXT, en TEXT, topic TEXT, ts REAL, PRIMARY KEY(ws_id,k))")


def strip_harakat(s):
    s = "".join(ch for ch in (s or "") if ch not in HARAKAT)
    s = re.sub("[إأآ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ـ", "")
    s = re.sub(r"[؟?!.,،\s]+", " ", s)
    return s.strip()


def key_of(ar):
    return strip_harakat(ar)


def seen_keys(ws_id):
    ensure()
    return {r["k"] for r in db.q("SELECT k FROM arabic_seen WHERE ws_id=?", (ws_id,))}


def mark(ws_id, items, topic=""):
    ensure()
    for it in items:
        db.x("INSERT OR IGNORE INTO arabic_seen(ws_id,k,ar,roman,en,topic,ts) VALUES(?,?,?,?,?,?,?)",
             (ws_id, key_of(it["ar"]), it["ar"], it["roman"], it["en"], topic, time.time()))


def seen_text(ws_id):
    ensure()
    rows = db.q("SELECT * FROM arabic_seen WHERE ws_id=? ORDER BY ts DESC", (ws_id,))
    if not rows:
        return "Ekhono kono Arabic word use hoy ni. `arabic <topic> 10` diye shuru koro."
    last = "\n".join(f"{r['ar']} — {r['roman']} — {r['en']}" for r in rows[:12])
    return f"🗂️ Ekhon porjonto {len(rows)} ta word use hoyeche (repeat hobe na). Shesh gulo:\n{last}"


def reset(ws_id):
    ensure()
    n = db.q("SELECT COUNT(*) n FROM arabic_seen WHERE ws_id=?", (ws_id,), one=True)["n"]
    db.x("DELETE FROM arabic_seen WHERE ws_id=?", (ws_id,))
    return f"🧹 Used-list khali kora holo ({n} ta word bhule gelam). Ekhon theke abar sob word notun."


# ------------------------------------------------------------------ cleaning / validation
def fix_roman(r):
    """Keep only digits 3 and 7 for ع and ح; convert other chat-digits to letters so the style stays consistent."""
    r = (r or "").strip()
    r = re.sub(r"[2456 89]", lambda m: _DIGIT_FIX.get(m.group(0), m.group(0)), r)
    r = re.sub(r"[^A-Za-z0-9'?!\- ]", "", r)
    return re.sub(r"\s+", " ", r).strip().lower()


def has_harakat(ar):
    return any(ch in HARAKAT for ch in ar or "")


def clean_item(it):
    """-> normalised dict or None when unusable."""
    if not isinstance(it, dict):
        return None
    ar = str(it.get("ar") or it.get("arabic") or "").strip()
    en = str(it.get("en") or it.get("english") or it.get("meaning") or "").strip()
    roman = fix_roman(str(it.get("roman") or it.get("pron") or it.get("pronunciation") or ""))
    if not ar or not en or not roman or not _ARABIC_RX.search(ar) or re.search(r"[A-Za-z]", ar):
        return None
    if not has_harakat(ar):
        return None                                  # ḥarakāt are required — a bare word is not what Noman asked for
    emoji = str(it.get("emoji") or "").strip()[:8] or "🔹"
    reel = str(it.get("reel") or it.get("caption") or "").strip()
    return {"emoji": emoji, "ar": ar, "roman": roman, "en": en[:100], "reel": reel[:160]}


def parse_json_items(text):
    import json
    m = re.search(r"\[.*\]", text or "", re.S)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
    except Exception:
        return []
    return [x for x in (clean_item(i) for i in arr) if x]


def default_reel(it, topic):
    return f"Aj-er Gulf Arabic: {it['ar']} ({it['en']}) — comment-e bolo tumi kothay ei word use korba! 👇"


# ------------------------------------------------------------------ generation
SYS = ("You write Gulf (Khaleeji) Arabic vocabulary for short social videos for Bangladeshi learners. Use natural Gulf/Emirati/Saudi "
       "everyday dialect, not Modern Standard Arabic, unless the word is the same. Reply with ONLY a JSON array. Each element: "
       '{"emoji":"one emoji","ar":"Arabic WITH full ḥarakāt (fatḥa, kasra, ḍamma, sukūn, shadda)","roman":"easy pronunciation in English letters; '
       'use ONLY the digit 3 for ع and 7 for ح, never 2 5 6 8 9 — write kh, gh, sh, th, aa, ee, oo with letters","en":"short English meaning",'
       '"reel":"one-line Reel caption idea in simple English"}. Short, useful, everyday words/phrases. No duplicates.')


def _starter_pool(topic, seen):
    pool = [s for s in STARTER if key_of(s[1]) not in seen]
    t = (topic or "").lower().strip()
    pref = [s for s in pool if t and (t in s[4] or t in s[3].lower())]
    rest = [s for s in pool if s not in pref]
    return [{"emoji": e, "ar": a, "roman": r, "en": en, "reel": ""} for e, a, r, en, _ in pref + rest]


def generate(ws_id, topic, n=10, llm=None, use_ai=True):
    """-> (items, notes). Never returns a word already in the used-list."""
    n = max(1, min(int(n or 10), 30))
    seen = seen_keys(ws_id)
    items, notes = [], []
    if use_ai and llm:
        avoid = list(seen)[-120:]
        for attempt in range(2):
            need = n - len(items)
            if need <= 0:
                break
            usr = (f"Topic: {topic or 'everyday life'}\nGive {need + 3} different Gulf Arabic words or short phrases.\n"
                   + (f"Do NOT use any of these (already used): {', '.join(avoid + [i['ar'] for i in items])}\n" if avoid or items else ""))
            try:
                raw = llm(ws_id, SYS, usr, "write") or ""
            except Exception:
                raw = ""
            got = parse_json_items(raw)
            if not got:
                notes.append("AI-r uttor parse hoy ni" if attempt == 0 else "")
                continue
            for it in got:
                k = key_of(it["ar"])
                if k in seen or any(key_of(x["ar"]) == k for x in items):
                    continue
                items.append(it)
                if len(items) >= n:
                    break
    items = items[:n]
    if len(items) < n:
        have = {key_of(x["ar"]) for x in items}
        for it in _starter_pool(topic, seen):
            if len(items) >= n:
                break
            if key_of(it["ar"]) not in have:
                items.append(it)
                have.add(key_of(it["ar"]))
        if any(i["reel"] == "" for i in items):
            notes.append("starter set theke bhorti kora hoyeche (AI na thakle / kom pele)")
    for it in items:
        if not it["reel"]:
            it["reel"] = default_reel(it, topic)
    return items, [x for x in notes if x]


def render(topic, items, notes=()):
    out = [f"🗣️ Gulf Arabic — {topic or 'everyday'} ({len(items)} ta notun word)\n"]
    for i, it in enumerate(items, 1):
        out.append(f"{i}. {it['emoji']} {it['ar']}\n   🔊 {it['roman']}\n   🇬🇧 {it['en']}\n   🎬 {it['reel']}")
    out.append("\n(3 = ع, 7 = ح)")
    out += [f"ℹ️ {n}" for n in notes]
    out.append("⚠️ AI-made Arabic post-er age kono native Gulf speaker-ke ekbar dekhiye nao.")
    return "\n".join(out)


def _out_dir(ws_id):
    d = db.DATA / f"ws{ws_id}" / "arabic"
    d.mkdir(parents=True, exist_ok=True)
    return d


def run(ctx, topic, n, llm, use_ai=True):
    items, notes = generate(ctx.ws_id, topic, n, llm, use_ai)
    if not items:
        return "Sob built-in word-i use hoye geche. `arabic reset` dao ba AI key connect koro (notun word anbe)."
    mark(ctx.ws_id, items, topic)
    slug = re.sub(r"[^a-z0-9]+", "-", (topic or "arabic").lower()).strip("-") or "arabic"
    f = _out_dir(ctx.ws_id) / f"arabic-{slug}-{time.strftime('%Y%m%d-%H%M%S')}.md"
    text = render(topic, items, notes)
    f.write_text(text, encoding="utf-8")
    return text + f"\n\n[[details]]\n[[path:{f}]]"


# ------------------------------------------------------------------ Reel pack
HASHTAGS = ["#gulfarabic", "#learnarabic", "#arabiclanguage", "#arabicwords", "#qatar", "#dubai", "#abroadlife", "#probashi", "#banglaarabic", "#reelsbangladesh"]


def reel_pack(topic, items):
    """One ready-to-post Reel package from the chosen words: hook, on-screen text per word, voice-over, caption, hashtags."""
    tp = (topic or "everyday").strip()
    n = len(items)
    hook = f"{n} ta Gulf Arabic word — {tp} niye, 30 second-e shikho! 🔥"
    scenes = [f"🎬 Scene 0 (0-3s): text \"{hook}\" — nijer mukh/voice-e hook"]
    for i, it in enumerate(items, 1):
        scenes.append(f"🎬 Scene {i}: screen-e boro {it['ar']} → niche {it['roman']} → {it['en']}   (voice: \"{it['roman']} — mane {it['en']}\")")
    scenes.append("🎬 Last scene: \"Aro shikhte follow koro, save kore rakho!\" + pura list ek screen-e")
    voice = " ".join([f"Ajker {tp}-er {n} ta Arabic word."] + [f"{i}. {it['roman']} — {it['en']}." for i, it in enumerate(items, 1)] + ["Follow koro, aro shikhbo."])
    caption = (f"🗣️ Gulf Arabic — {tp}\n" + "\n".join(f"{it['emoji']} {it['ar']} = {it['roman']} ({it['en']})" for it in items)
               + "\n\n💾 Save koro, bondhu-ke share koro. Kon word-ta notun chhilo? Comment-e bolo 👇")
    tags = " ".join(HASHTAGS[:8] + [f"#{re.sub(r'[^a-z0-9]', '', tp.lower())}"] if re.sub(r"[^a-z0-9]", "", tp.lower()) else HASHTAGS[:8])
    return {"hook": hook, "scenes": scenes, "voice": voice, "caption": caption, "tags": tags}


def render_reel(topic, items, notes=()):
    k = reel_pack(topic, items)
    out = [f"🎞️ Reel pack — Gulf Arabic: {topic or 'everyday'} ({len(items)} ta notun word)\n", "🪝 HOOK\n" + k["hook"], "\n🎬 SCENES"] + k["scenes"]
    out += ["\n🎙️ VOICE-OVER\n" + k["voice"], "\n📝 CAPTION\n" + k["caption"], "\n#️⃣ HASHTAGS\n" + k["tags"], "\n(3 = ع, 7 = ح)"]
    out += [f"ℹ️ {x}" for x in notes]
    out.append("⚠️ AI-made Arabic post-er age kono native Gulf speaker-ke ekbar dekhiye nao.")
    return "\n".join(out)


def run_reel(ctx, topic, n, llm, use_ai=True):
    items, notes = generate(ctx.ws_id, topic, max(3, min(int(n or 5), 8)), llm, use_ai)
    if not items:
        return "Sob built-in word-i use hoye geche. `arabic reset` dao ba AI key connect koro (notun word anbe)."
    mark(ctx.ws_id, items, topic)
    slug = re.sub(r"[^a-z0-9]+", "-", (topic or "arabic").lower()).strip("-") or "arabic"
    f = _out_dir(ctx.ws_id) / f"reel-{slug}-{time.strftime('%Y%m%d-%H%M%S')}.md"
    text = render_reel(topic, items, notes)
    f.write_text(text, encoding="utf-8")
    return text + f"\n\n[[details]]\n[[path:{f}]]"


def detect(text):
    t = text.strip()
    if re.match(r"^arabic\s+seen\s*$", t, re.I):
        return ("arabic_seen",)
    if re.match(r"^arabic\s+reset\s*$", t, re.I):
        return ("arabic_reset",)
    m = re.match(r"^arabic\s+reel(?:\s+(.*?))?\s*(?:[x×]\s*)?(\d)?\s*$", t, re.I)
    if m:
        topic = (m.group(1) or "").strip()
        if len(topic) > 40 or len(topic.split()) > 4:
            return None
        return ("arabic_reel", topic, int(m.group(2) or 5), True)
    m = re.match(r"^arabic\s+starter(?:\s+(\d{1,2}))?\s*$", t, re.I)
    if m:
        return ("arabic", "", int(m.group(1) or 10), False)
    m = re.match(r"^arabic(?:\s+words?)?\s*(.*?)\s*(?:[x×]\s*)?(\d{1,2})?\s*$", t, re.I)
    if m and re.match(r"^arabic\b", t, re.I) and not re.match(r"^arabic\s+(seen|reset|starter|reel)", t, re.I):
        topic = (m.group(1) or "").strip()
        if len(topic) > 40 or len(topic.split()) > 4:      # a long sentence about Arabic is a normal question, not this command
            return None
        n = int(m.group(2)) if m.group(2) else 10
        return ("arabic", topic, n, True)
    return None
