"""Task manager — date/day-wise kaj, in plain Banglish / Bangla / English. Works with NO AI (own date parser), so it is instant.
 task: kal bikal 4tay Rahim-er sathe website meeting      -> saved for tomorrow 16:00
 "15 tarikh client invoice pathate hobe, save kore rakho"  -> saved for the 15th
 "protidin sokal 9tay email check" / "proti shukrobar report" / "protimash 5 tarikh bill"   -> repeating
 aj ki kaj / kal ki kaj / shukrobar ki kaj / 15 tarikh ki kaj / ei shoptaher kaj / tasks
 task done 3 · task delete 3 · task move 3 shukrobar
Reminders: 15 minutes before a timed task (Telegram + notifications). Daily brief lists today's tasks."""
import datetime as dt
import re
import time
from . import db

BD = dt.timezone(dt.timedelta(hours=6))
DAYS_BN = ["Shombar", "Mongolbar", "Budhbar", "Brihoshpotibar", "Shukrobar", "Shonibar", "Robibar"]
DAYS_BN_SCRIPT = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
MONTHS_BN_SCRIPT = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"]
BANGLA_MONTHS = ["Boishakh", "Joishtho", "Asharh", "Srabon", "Bhadro", "Ashwin", "Kartik", "Ogrohayon", "Poush", "Magh", "Falgun", "Choitro"]
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
EN_TO_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

WEEKDAY = [  # Monday = 0
    r"shombar|sombar|somobar|shomobar|monday|mon\b|সোমবার",
    r"mongolbar|mongol bar|mangalbar|tuesday|tue\b|মঙ্গলবার",
    r"budhbar|budhvar|budbar|wednesday|wed\b|বুধবার",
    r"brihoshpotibar|brihospotibar|bishudbar|bisudbar|bihoshpotibar|thursday|thu\b|বৃহস্পতিবার",
    r"shukrobar|sukrobar|shukkurbar|jummabar|friday|fri\b|শুক্রবার",
    r"shonibar|sonibar|saturday|sat\b|শনিবার",
    r"robibar|rabibar|sunday|sun\b|রবিবার",
]
MONTH_RX = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"


def now():
    return dt.datetime.now(BD)


def bangla_date(d):
    """Bangladesh (revised 2019) calendar: Boishakh starts 14 April; first 6 months 31 days, then 30; Falgun 29 (30 in a leap year)."""
    y = d.year if (d.month, d.day) >= (4, 14) else d.year - 1
    start = dt.date(y, 4, 14)
    n = (d - start).days
    leap = (y + 1) % 4 == 0 and ((y + 1) % 100 != 0 or (y + 1) % 400 == 0)
    lens = [31] * 6 + [30] * 4 + [30 if leap else 29, 30]
    for i, L in enumerate(lens):
        if n < L:
            return n + 1, BANGLA_MONTHS[i], y - 593
        n -= L
    return 30, BANGLA_MONTHS[11], y - 593


def day_line(d=None, script=False):
    d = d or now().date()
    bd, bm, by = bangla_date(d)
    if script:
        return f"আজ {DAYS_BN_SCRIPT[d.weekday()]}, {str(d.day).translate(EN_TO_BN_DIGITS)} {MONTHS_BN_SCRIPT[d.month - 1]} {str(d.year).translate(EN_TO_BN_DIGITS)}"
    return f"{DAYS_BN[d.weekday()]}, {d.day} {MONTHS_EN[d.month - 1]} {d.year} ({bd} {bm} {by})"


# ---------------- parsing ----------------
def _clean(t):
    return re.sub(r"\s+", " ", t.translate(BN_DIGITS)).strip()


def parse_when(text, today=None):
    """-> (date|None, 'HH:MM'|'' , repeat, text with the date/time words removed)."""
    today = today or now().date()
    t = " " + _clean(text) + " "
    low = t.lower()
    date, tm, rep = None, "", ""
    spans = []

    def take(m):
        spans.append(m.span())

    # repeats
    m = re.search(r"\b(protidin|proti din|roj|rojkar|daily|every ?day|প্রতিদিন)\b", low)
    if m:
        rep = "daily"; take(m)
    for i, rx in enumerate(WEEKDAY):
        m = re.search(rf"\b(proti|prottek|every|প্রতি)\s*({rx})", low)
        if m:
            rep = f"weekly:{i}"; take(m)
            date = today + dt.timedelta(days=(i - today.weekday()) % 7)
    m = re.search(r"\b(protimash|proti mash|every month|monthly|প্রতি মাসে)\s*(\d{1,2})?\s*(tarikh|tarik|তারিখ)?", low)
    if m:
        dd = int(m.group(2)) if m.group(2) else today.day
        rep = f"monthly:{dd}"; take(m)
        date = _month_day(today, dd)

    # absolute dates
    if not date:
        m = re.search(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b", low)
        if m:
            date = _safe(int(m.group(1)), int(m.group(2)), int(m.group(3))); take(m)
    if not date:
        m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*{MONTH_RX}\b", low) or re.search(rf"\b{MONTH_RX}\s*(\d{{1,2}})\b", low)
        if m:
            g = m.groups()
            day, mon = (int(g[0]), g[1]) if g[0].isdigit() else (int(g[1]), g[0])
            mi = [x.lower()[:3] for x in MONTHS_EN].index(mon[:3])
            date = _safe(today.year, mi + 1, day)
            if date and date < today:
                date = _safe(today.year + 1, mi + 1, day)
            take(m)
    if not date:
        m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", low)
        if m:
            y = int(m.group(3)) if m.group(3) else today.year
            y = y + 2000 if y < 100 else y
            date = _safe(y, int(m.group(2)), int(m.group(1)))
            if date and date < today and not m.group(3):
                date = _safe(y + 1, int(m.group(2)), int(m.group(1)))
            take(m)
    if not date:
        m = re.search(r"\b(\d{1,2})\s*(?:st|nd|rd|th)?\s*(tarikh|tarik|tarikhe|tarikhe|date|তারিখ|তারিখে)", low)
        if m:
            date = _month_day(today, int(m.group(1))); take(m)

    # relative dates
    if not date:
        for rx, add in ((r"\b(porshu|poroshu|porsu|day after tomorrow|পরশু)\b", 2), (r"\b(agamikal|agami kal|kalke|kal|tomorrow|আগামীকাল|কাল)\b", 1),
                        (r"\b(ajke|aj|today|tonight|আজকে|আজ)\b", 0)):
            m = re.search(rx, low)
            if m:
                date = today + dt.timedelta(days=add); take(m); break
    if not date:
        m = re.search(r"\b(\d{1,2})\s*(din|day|days|দিন)\s*(por|pore|after|later|পর)\b", low) or re.search(r"\bin\s*(\d{1,2})\s*(days?)\b", low)
        if m:
            date = today + dt.timedelta(days=int(m.group(1))); take(m)
    if not date:
        m = re.search(r"\b(\d)?\s*(shoptaho|soptaho|week|সপ্তাহ)\s*(por|pore|after|later|পর)\b", low)
        if m:
            date = today + dt.timedelta(weeks=int(m.group(1) or 1)); take(m)
    if not date:
        m = re.search(r"\b(next week|agami shoptah\w*|porer shoptah\w*|আগামী সপ্তাহে?)\b", low)
        if m:
            date = today + dt.timedelta(days=7 - today.weekday()); take(m)
    if not date:
        for i, rx in enumerate(WEEKDAY):
            m = re.search(rf"\b(?:(agami|next|ei|this|আগামী)\s*)?({rx})", low)
            if m:
                ahead = (i - today.weekday()) % 7
                if m.group(1) in ("agami", "next", "আগামী") and ahead == 0:
                    ahead = 7
                date = today + dt.timedelta(days=ahead); take(m); break

    # time of day
    period = ""
    m = re.search(r"\b(sokal|shokal|bhore|vore|morning|সকাল|ভোরে|সকালে)\b", low)
    if m:
        period = "am"; take(m)
    m2 = re.search(r"\b(dupur|noon|afternoon|দুপুর|দুপুরে)\b", low)
    if m2:
        period = "noon"; take(m2)
    m3 = re.search(r"\b(bikal|bikel|bekal|বিকাল|বিকেলে)\b", low)
    if m3:
        period = "pm"; take(m3)
    m4 = re.search(r"\b(sondha|shondha|sandhya|evening|সন্ধ্যা|সন্ধ্যায়)\b", low)
    if m4:
        period = "eve"; take(m4)
    m5 = re.search(r"\b(rat|raat|night|tonight|রাত|রাতে)\b", low)
    if m5:
        period = "night"; take(m5)
    m = (re.search(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm|a\.m\.|p\.m\.)?", low) or
         re.search(r"\b(\d{1,2})\s*(am|pm|a\.m\.|p\.m\.)", low) or
         re.search(r"\b(\d{1,2})\s*(?:ta|tay|tai|tar|ter|টা|টায়|টার)\b", low) or
         re.search(r"\bat\s+(\d{1,2})\b", low))
    if m:
        g = m.groups()
        h = int(g[0])
        mins = int(g[1]) if len(g) > 1 and g[1] and g[1].isdigit() else 0
        ap = next((x for x in g[1:] if x and not x.isdigit()), "")
        if ap.startswith("p") and h < 12:
            h += 12
        elif ap.startswith("a") and h == 12:
            h = 0
        elif not ap:
            if period in ("pm", "eve") and h < 12:
                h += 12
            elif period == "night":
                h = h + 12 if 6 <= h < 12 else (0 if h == 12 else h)
            elif period == "noon":
                h = h + 12 if h < 6 else h
            elif period == "am":
                h = 0 if h == 12 else h
            elif 1 <= h <= 7:
                h += 12                      # "4tay" with no period: office hours -> 4 PM
        if 0 <= h < 24 and 0 <= mins < 60:
            tm = f"{h:02d}:{mins:02d}"; take(m)
    elif period:
        tm = {"am": "09:00", "noon": "13:00", "pm": "16:00", "eve": "19:00", "night": "21:00"}[period]
    if tm and not date:
        date = today if tm > now().strftime("%H:%M") or today != now().date() else today + dt.timedelta(days=1)

    rest = t
    for a, b in sorted(spans, reverse=True):
        rest = rest[:a] + " " + rest[b:]
    return date, tm, rep, rest


def _safe(y, m, d):
    try:
        return dt.date(y, m, d)
    except ValueError:
        return None


def _month_day(today, dd):
    d = _safe(today.year, today.month, dd)
    if d and d >= today:
        return d
    m, y = (today.month % 12) + 1, today.year + (1 if today.month == 12 else 0)
    return _safe(y, m, dd) or _safe(y, m, 28)


CMD_WORDS = (r"\b(task|tasks|todo|to-do|kaj|kaaj|reminder|remind|add|save|rakho|rekhe|rekho|kore|koro|dao|dio|diyo|mone|koriye|koraiye|korabe|"
             r"likhe|note|please|plz|ache|e|te|er|ta|ti|amake|amar|jonno)\b")


def clean_title(rest):
    t = re.sub(r"^[\s:,\-–]+|[\s:,\-–.]+$", "", rest)
    t = re.sub(r"\b(save kore rakho|save koro|mone koriye dio|mone koriye diyo|remind koro|reminder dao|task e rakho|likhe rakho|add koro)\b", " ", t, flags=re.I)
    t = re.sub(r"^\s*(task|todo|kaj)\s*(add|save)?\s*[:\-]?\s*", "", t, flags=re.I)
    words = t.split()
    while words and re.fullmatch(CMD_WORDS, words[-1], re.I):       # trailing filler ("... e", "... rakho")
        words.pop()
    while words and re.fullmatch(r"(e|te|er|at|on|by|ei|this|next|agami|r)", words[0], re.I):
        words.pop(0)
    t = " ".join(words).strip(" ,.-:")
    return t[:1].upper() + t[1:] if t else ""


# ---------------- spoken Bangla (voice) -> the words the parser knows ----------------
_B = r"(?<![\u0980-\u09FF])"          # Bangla-safe word edges (\b breaks inside Bangla words)
_E = r"(?![\u0980-\u09FF])"
NUM_BN = {"এক": 1, "দুই": 2, "দু": 2, "তিন": 3, "চার": 4, "পাঁচ": 5, "ছয়": 6, "ছয়": 6, "সাত": 7, "আট": 8, "নয়": 9, "নয়": 9, "দশ": 10,
          "এগারো": 11, "এগার": 11, "বারো": 12, "বার": 12}
NUM_EN = {"ek": 1, "dui": 2, "du": 2, "tin": 3, "char": 4, "panch": 5, "pach": 5, "chhoy": 6, "choy": 6, "soy": 6, "sat": 7, "saat": 7, "at": 8, "aat": 8,
          "noy": 9, "dosh": 10, "egaro": 11, "baro": 12}
WORDS_BN = [  # longest first
    (r"সেভ করে রাখো|সেভ করে রাখ|সেভ করে রেখো|সেভ করো|সেভ কর|সেভ রাখো", "save kore rakho"), (r"মনে করিয়ে দিও|মনে করিয়ে দিবে|মনে করিয়ে দেবে|মনে করিয়ে দিবা|মনে করাবে|রিমাইন্ড করো", "mone koriye dio"),
    (r"লিখে রাখো|নোট করো", "likhe rakho"), (r"অ্যাড করে রাখো|অ্যাড করো|এড করো|যোগ করো|রেখে দাও|রাখো|রেখো", "add koro"), (r"হয়ে গেছে|হয়ে গেছে|শেষ হয়েছে|শেষ", "done"), (r"মুছে দাও|মুছে ফেলো|ডিলিট করো|ডিলিট", "delete"),
    (r"টাস্ক|টাক্স", "task"), (r"কাজের লিস্ট|কাজের তালিকা", "kaj list"), (r"কাজগুলো|কাজগুলা|কাজ", "kaj"), (r"কী কী|কি কি", "ki ki"), (r"কী|কি", "ki"), (r"আছে", "ache"),
    (r"নম্বর|নাম্বার", "number"), (r"এই সপ্তাহের|এই সপ্তাহে", "ei shoptaher"), (r"আগামী সপ্তাহে|আগামী সপ্তাহ", "next week"),
    (r"আজকের|আজকে|আজ", "aj"), (r"আগামীকাল|কালকের|কালকে|কাল", "kal"), (r"পরশু", "porshu"), (r"প্রতিদিন|রোজ", "protidin"), (r"প্রতি মাসে|প্রতিমাসে", "protimash"),
    (r"প্রতি", "proti"), (r"আগামী", "agami"), (r"তারিখে|তারিখ", "tarikh"), (r"দিন পর|দিন পরে", "din por"),
    (r"ভোরে|ভোর|সকালে|সকাল", "sokal"), (r"দুপুরে|দুপুর", "dupur"), (r"বিকালে|বিকেলে|বিকাল|বিকেল", "bikal"), (r"সন্ধ্যায়|সন্ধ্যায়|সন্ধ্যা", "sondha"), (r"রাতে|রাত", "rat"),
    (r"সোমবারে|সোমবার", "shombar"), (r"মঙ্গলবারে|মঙ্গলবার", "mongolbar"), (r"বুধবারে|বুধবার", "budhbar"), (r"বৃহস্পতিবারে|বৃহস্পতিবার", "brihoshpotibar"),
    (r"শুক্রবারে|শুক্রবার", "shukrobar"), (r"শনিবারে|শনিবার", "shonibar"), (r"রবিবারে|রবিবার", "robibar"),
    (r"জানুয়ারি|জানুয়ারি", "jan"), (r"ফেব্রুয়ারি|ফেব্রুয়ারি", "feb"), (r"মার্চ", "mar"), (r"এপ্রিল", "apr"), (r"মে", "may"), (r"জুন", "jun"), (r"জুলাই", "jul"),
    (r"আগস্ট|আগষ্ট", "aug"), (r"সেপ্টেম্বর", "sep"), (r"অক্টোবর", "oct"), (r"নভেম্বর", "nov"), (r"ডিসেম্বর", "dec"),
]


def normalize(text):
    """'কাল বিকাল সাড়ে চারটায় রহিমের সাথে মিটিং সেভ করে রাখো' -> 'kal bikal 4:30 রহিমের সাথে মিটিং save kore rakho'."""
    t = text.translate(BN_DIGITS)
    nb = "|".join(sorted(NUM_BN, key=len, reverse=True))
    def bn_time(m):
        h = NUM_BN[m.group(2)]
        add = {"সাড়ে": 30, "সাড়ে": 30, "সোয়া": 15, "সোয়া": 15, "পৌনে": -15}.get(m.group(1) or "", 0)
        if add < 0:
            h, mm = (h - 1) or 12, 45
        else:
            mm = add
        return f" {h}:{mm:02d} "
    t = re.sub(rf"{_B}(সাড়ে|সাড়ে|সোয়া|সোয়া|পৌনে)?\s*({nb})\s*টা(?:য়|য়|র|ই)?{_E}", bn_time, t)
    t = re.sub(rf"{_B}({nb})\s*(নম্বর|নাম্বার){_E}", lambda m: f" {NUM_BN[m.group(1)]} number ", t)
    t = re.sub(rf"{_B}({nb}){_E}(?=\s*(দিন|সপ্তাহ|তারিখ))", lambda m: str(NUM_BN[m.group(1)]), t)
    ne = "|".join(sorted(NUM_EN, key=len, reverse=True))
    def en_time(m):
        h = NUM_EN[m.group(2).lower()]
        add = {"sare": 30, "saare": 30, "soa": 15, "shoa": 15, "poune": -15, "pone": -15}.get((m.group(1) or "").lower(), 0)
        return f" {(h - 1) or 12}:45 " if add < 0 else f" {h}:{add:02d} "
    t = re.sub(rf"\b(sare|saare|soa|shoa|poune|pone)?\s*\b({ne})\s*(?:ta|tay|tai|tar)\b", en_time, t, flags=re.I)
    for rx, rep in WORDS_BN:
        t = re.sub(rf"{_B}(?:{rx}){_E}", f" {rep} ", t)
    return re.sub(r"\s+", " ", t).strip()


# ---------------- storage ----------------
def add(ws_id, text, today=None):
    text = normalize(text)
    date, tm, rep, rest = parse_when(text, today)
    title = clean_title(rest) or clean_title(text) or text.strip()
    tid = db.x("INSERT INTO tasks(ws_id,title,due_date,due_time,repeat,created) VALUES(?,?,?,?,?,?)",
               (ws_id, title[:300], date.isoformat() if date else "", tm, rep, time.time()))
    return get(tid)


def get(tid):
    return db.q("SELECT * FROM tasks WHERE id=?", (tid,), one=True)


def _fmt_time(tm):
    if not tm:
        return ""
    h, m = map(int, tm.split(":"))
    return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def _fmt_date(ds, today=None):
    if not ds:
        return "tarikh nai"
    d, today = dt.date.fromisoformat(ds), (today or now().date())
    rel = {0: "aj", 1: "kal", 2: "porshu", -1: "gotokal"}.get((d - today).days, "")
    return f"{DAYS_BN[d.weekday()]}, {d.day} {MONTHS_EN[d.month - 1][:3]}" + (f" ({rel})" if rel else "")


def line(t, today=None, show_date=True):
    rep = {"daily": " 🔁 protidin"}.get(t["repeat"], " 🔁 proti shoptahe" if t["repeat"].startswith("weekly") else " 🔁 protimash" if t["repeat"] else "")
    when = " · ".join(x for x in ((_fmt_date(t["due_date"], today) if show_date else ""), _fmt_time(t["due_time"])) if x)
    return f"{'✅' if t['done'] else '☐'} #{t['id']} {t['title']}" + (f" — {when}" if when else "") + rep


def for_day(ws_id, d):
    return db.q("SELECT * FROM tasks WHERE ws_id=? AND done=0 AND due_date=? ORDER BY due_time='' , due_time, id", (ws_id, d.isoformat()))


def overdue(ws_id, today=None):
    today = today or now().date()
    return db.q("SELECT * FROM tasks WHERE ws_id=? AND done=0 AND due_date!='' AND due_date<? ORDER BY due_date, due_time", (ws_id, today.isoformat()))


def upcoming(ws_id, days=7, today=None):
    today = today or now().date()
    return db.q("SELECT * FROM tasks WHERE ws_id=? AND done=0 AND due_date>=? AND due_date<=? ORDER BY due_date, due_time='', due_time",
                (ws_id, today.isoformat(), (today + dt.timedelta(days=days)).isoformat()))


def undated(ws_id):
    return db.q("SELECT * FROM tasks WHERE ws_id=? AND done=0 AND due_date='' ORDER BY id", (ws_id,))


def set_done(ws_id, tid, done=True):
    t = get(tid)
    if not t or t["ws_id"] != ws_id:
        return None
    db.x("UPDATE tasks SET done=?, done_at=? WHERE id=?", (1 if done else 0, time.time() if done else None, tid))
    if done and t["repeat"] and t["due_date"]:                 # repeating: schedule the next one
        d = dt.date.fromisoformat(t["due_date"])
        if t["repeat"] == "daily":
            nd = d + dt.timedelta(days=1)
        elif t["repeat"].startswith("weekly"):
            nd = d + dt.timedelta(days=7)
        else:
            nd = _month_day(d + dt.timedelta(days=1), int(t["repeat"].split(":")[1]))
        db.x("INSERT INTO tasks(ws_id,title,due_date,due_time,repeat,created) VALUES(?,?,?,?,?,?)",
             (ws_id, t["title"], nd.isoformat(), t["due_time"], t["repeat"], time.time()))
    return get(tid)


def delete(ws_id, tid):
    t = get(tid)
    if not t or t["ws_id"] != ws_id:
        return False
    db.x("DELETE FROM tasks WHERE id=?", (tid,))
    return True


def move(ws_id, tid, when_text):
    t = get(tid)
    if not t or t["ws_id"] != ws_id:
        return None
    d, tm, _, _ = parse_when(when_text)
    if not d and not tm:
        return None
    db.x("UPDATE tasks SET due_date=?, due_time=?, reminded=0 WHERE id=?", ((d.isoformat() if d else t["due_date"]), tm or t["due_time"], tid))
    return get(tid)


def day_report(ws_id, d=None, script=False):
    """Plain text of one day's tasks (+ overdue when it is today)."""
    today = now().date()
    d = d or today
    items = for_day(ws_id, d)
    od = overdue(ws_id) if d == today else []
    if script:
        if not items and not od:
            return "আজ কোনো কাজ সেভ করা নেই।" if d == today else "ওই দিন কোনো কাজ সেভ করা নেই।"
        parts = [f"{'আজ' if d == today else 'ওই দিন'} তোমার {str(len(items)).translate(EN_TO_BN_DIGITS)}টা কাজ আছে।"] if items else []
        for i, t in enumerate(items[:8], 1):
            parts.append(f"{str(i).translate(EN_TO_BN_DIGITS)}, {t['title']}" + (f", {_fmt_time(t['due_time'])}" if t["due_time"] else "") + "।")
        if od:
            parts.append(f"আর {str(len(od)).translate(EN_TO_BN_DIGITS)}টা কাজ আগের দিনের, এখনো বাকি।")
        return " ".join(parts)
    head = ("Aj" if d == today else _fmt_date(d.isoformat()))
    if not items and not od:
        return f"{head} kono kaj save kora nai. Kichu add korte bolo: `task: kal 4tay client meeting`"
    out = [f"📋 {head} {len(items)} ta kaj:"] if items else [f"📋 {head} notun kono kaj nai."]
    out += ["  " + line(t, show_date=False) for t in items]
    if od:
        out.append(f"\n⚠️ Ager {len(od)} ta kaj baki:")
        out += ["  " + line(t) for t in od[:10]]
    return "\n".join(out)


def week_report(ws_id, days=7):
    items = upcoming(ws_id, days)
    od, nd = overdue(ws_id), undated(ws_id)
    if not items and not od and not nd:
        return "Samner 7 dine kono kaj nai. `task: ...` diye add koro."
    out = []
    if od:
        out += [f"⚠️ Baki ({len(od)}):"] + ["  " + line(t) for t in od[:10]]
    cur = None
    for t in items:
        if t["due_date"] != cur:
            cur = t["due_date"]
            out.append(f"\n📅 {_fmt_date(cur)}")
        out.append("  " + line(t, show_date=False))
    if nd:
        out += ["\n🗂 Tarikh chara:"] + ["  " + line(t) for t in nd[:15]]
    return "\n".join(out).strip()


def due_reminders(minutes=15):
    """Tasks starting within `minutes` that have not been reminded yet (marks them)."""
    n = now()
    soon = (n + dt.timedelta(minutes=minutes)).strftime("%H:%M")
    rows = db.q("SELECT * FROM tasks WHERE done=0 AND reminded=0 AND due_date=? AND due_time!='' AND due_time<=?", (n.date().isoformat(), soon))
    for r in rows:
        db.x("UPDATE tasks SET reminded=1 WHERE id=?", (r["id"],))
    return rows


# ---------------- chat commands ----------------
LIST_RX = re.compile(r"^\s*(?:(?:aj|ajke|ajker|today|kal|kalke|kalker|tomorrow|porshu|ei shoptah\w*|this week|shoptaher|week)\b.*\b(?:kaj|task|tasks|ache|ki)\b|"
                     r"(?:tasks?|todo|kaj list|kajer list|pending kaj|amar kaj|ki ki kaj|.*\bki kaj\b.*|.*\bki ki kaj\b.*))\s*\??\s*$", re.I)


def detect(text):
    t = normalize(text.strip())
    low = t.lower()
    m = re.match(r"^\s*(?:task|kaj)\s+(done|shesh|complete|hoye geche|delete|remove|muche dao|undo)\s+#?(\d+)\s*$", low) or \
        re.match(r"^\s*(?:task|kaj)?\s*#?(\d+)\s*(?:number|no\.?)?\s*(?:kaj|task)?\s*(?:ta|ti)?\s*(done|shesh|hoye geche|complete|delete)\s*(?:koro|kore dao|dao)?\s*$", low)
    if m:
        g = m.groups()
        verb, num = (g[0], g[1]) if not g[0].isdigit() else (g[1], g[0])
        return ("task_del", int(num)) if verb in ("delete", "remove", "muche dao") else ("task_undo", int(num)) if verb == "undo" else ("task_done", int(num))
    m = re.match(r"^\s*(?:task|kaj)\s+(?:move|shoraw|sorao|bodlao)\s+#?(\d+)\s+(.+)$", low) or re.match(r"^\s*(?:task|kaj)\s+#?(\d+)\s+(.+?)\s+(?:e|te)?\s*(?:nao|shoraw|sorao|move koro)\s*$", low)
    if m:
        return ("task_move", int(m.group(1)), m.group(2))
    m = re.match(r"^\s*(?:task|todo|kaj|reminder)\s*(?:add|save)?\s*[:\-]\s*(.+)$", t, re.I | re.S)
    if m:
        return ("task_add", m.group(1).strip())
    if re.search(r"\b(save kore rakho|save koro|mone koriye dio|mone koriye diyo|remind koro|reminder dao|task e rakho|task hishebe rakho|kaj ta rakho|likhe rakho)\s*[.!]?\s*$", low):
        return ("task_add", t)
    if re.match(r"^\s*(aj ki holo|ajke ki holo|ajker review|day review|din shesh|diner shesh|end of day|aj ki ki korlam)\s*\??\s*$", low):
        return ("task_review",)
    if re.match(r"^\s*(baki kal|baki gula kal(?: e)?(?: nao| dao| shoraw)?|pending kal|baki kaj kal(?: e)? nao|carry over)\s*$", low):
        return ("task_carry",)
    if re.search(r"\b(add koro|add kore dao|add kore rakho|jog koro|rekhe dao|rakho|rekho)\s*[.!]?\s*$", low):
        d, tm, _, _ = parse_when(t)
        if d or tm:
            return ("task_add", t)
    if re.match(r"^\s*(?:aj|ajke)?\s*(?:ki ki |ki )?kaj (?:ki )?(?:ki )?ache\s*\??\s*$", low):
        return ("task_day", now().date().isoformat())
    if LIST_RX.match(t) and len(t) < 80 and not re.search(r"korte (paro|paren|pare)|can you|ki ki paro", low):
        if re.search(r"shoptah|week|7 din", low):
            return ("task_week",)
        if re.search(r"^\s*tasks?\s*$|todo|kaj list|kajer list|pending|amar kaj", low) and not re.search(r"\b(aj|kal|porshu|tarikh)\b", low):
            return ("task_week",)
        d, _, _, _ = parse_when(t)
        return ("task_day", (d or now().date()).isoformat())
    return None


def handle(ws_id, intent):
    """Chat command -> (text, speak in Bangla script)."""
    k = intent[0]
    E = lambda n: str(n).translate(EN_TO_BN_DIGITS)
    if k == "task_add":
        t = add(ws_id, intent[1])
        when = " · ".join(x for x in (_fmt_date(t["due_date"]) if t["due_date"] else "", _fmt_time(t["due_time"])) if x)
        extra = "" if t["due_date"] else f"\n(Tarikh pai ni, tai 'tarikh chara' list-e rakhlam. Tarikh dite: `task move {t['id']} kal`)"
        rem = "\n⏰ 15 minute age mone koriye dibo." if t["due_time"] else ""
        rp = {"daily": " Protidin repeat hobe.", "": ""}.get(t["repeat"], " Repeat hobe.")
        return (f"✅ Save korlam (#{t['id']}): {t['title']}" + (f" — {when}" if when else "") + rp + rem + extra,
                "ঠিক আছে, সেভ করে রাখলাম।" + (" সময়ের পনেরো মিনিট আগে মনে করিয়ে দেবো।" if t["due_time"] else ""))
    if k == "task_day":
        d = dt.date.fromisoformat(intent[1])
        lead = "" if d == now().date() else f"📅 {_fmt_date(intent[1])}\n"
        return lead + day_report(ws_id, d), day_report(ws_id, d, script=True)
    if k == "task_week":
        n = len(upcoming(ws_id))
        return week_report(ws_id), f"সামনের সাত দিনে {E(n)}টা কাজ আছে।" if n else "সামনের সাত দিনে কোনো কাজ নেই।"
    if k in ("task_done", "task_undo"):
        t = set_done(ws_id, intent[1], k == "task_done")
        if not t:
            return f"#{intent[1]} number kaj pai ni.", "ওই নম্বরের কাজ পাইনি।"
        if k == "task_undo":
            return f"↩️ #{t['id']} abar baki list-e: {t['title']}", "আবার বাকি লিস্টে রাখলাম।"
        left = len(for_day(ws_id, now().date()))
        return (f"✅ Shabash! #{t['id']} shesh: {t['title']}" + (" (porer bar-er ta-o rekhe dilam)" if t["repeat"] else "") + (f"\nAj ar {left} ta baki." if left else "\nAjker shob kaj shesh! 🎉"),
                "শাবাশ! কাজটা শেষ।" + (f" আজ আর {E(left)}টা বাকি।" if left else " আজকের সব কাজ শেষ!"))
    if k == "task_review":
        today = now().date()
        start = dt.datetime.combine(today, dt.time(0), BD).timestamp()
        done = db.q("SELECT * FROM tasks WHERE ws_id=? AND done=1 AND done_at>=? ORDER BY done_at", (ws_id, start))
        left = for_day(ws_id, today) + overdue(ws_id)
        nxt = for_day(ws_id, today + dt.timedelta(days=1))
        out = [f"🌙 Aj-er review ({day_line(today).split(' (')[0]})"]
        out += [f"\n✅ Shesh {len(done)} ta:"] + [f"  • {t['title']}" for t in done] if done else ["\nAj kono kaj tik dewa hoy ni."]
        if left:
            out += [f"\n⏳ Baki {len(left)} ta:"] + ["  " + line(t) for t in left[:12]] + ["→ Shob kal-e nite: `baki kal`"]
        out.append(f"\n📅 Kal {len(nxt)} ta kaj." if nxt else "\n📅 Kal-er jonno ekhono kichu save kora nai.")
        sp = f"আজ {E(len(done))}টা কাজ শেষ হয়েছে" + (f", {E(len(left))}টা বাকি" if left else "") + "। " + (f"কাল {E(len(nxt))}টা কাজ আছে।" if nxt else "")
        return "\n".join(out), sp
    if k == "task_carry":
        tom = (now().date() + dt.timedelta(days=1)).isoformat()
        rows = for_day(ws_id, now().date()) + overdue(ws_id)
        for t in rows:
            db.x("UPDATE tasks SET due_date=?, reminded=0 WHERE id=?", (tom, t["id"]))
        return (f"📅 {len(rows)} ta baki kaj kal-e shoralam." if rows else "Shoranor moto baki kaj nai. 👍"), (f"{E(len(rows))}টা কাজ কালকে সরিয়ে দিলাম।" if rows else "বাকি কাজ নেই।")
    if k == "task_del":
        ok = delete(ws_id, intent[1])
        return (f"🗑 #{intent[1]} muche dilam." if ok else f"#{intent[1]} number kaj pai ni."), ("মুছে দিলাম।" if ok else "ওই নম্বরের কাজ পাইনি।")
    if k == "task_move":
        t = move(ws_id, intent[1], intent[2])
        if not t:
            return "Kaj ba notun tarikh bujhi ni. Example: `task move 3 shukrobar 4tay`", "বুঝিনি, আরেকবার বলো।"
        return f"📅 #{t['id']} shoralam: {t['title']} — {_fmt_date(t['due_date'])} {_fmt_time(t['due_time'])}".rstrip(), "ঠিক আছে, সরিয়ে দিলাম।"
    return "?", ""


ANNOUNCE = []        # (ts, ws_id, text, speak) for the open DreamOS page to say out loud
