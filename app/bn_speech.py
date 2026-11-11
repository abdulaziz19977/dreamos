"""Make Bangla text sound like a Bangladeshi speaking it before it goes to the voice.
The voice reads Latin bits ("10:00 PM", "$30", "#2", "3 ta") with an English accent and reads digits stiffly, so here:
  10:00 PM -> রাত দশটা     4:30 -> সাড়ে চারটা     ৪টায় / 4tay -> চারটায়     3 ta kaj -> তিনটা কাজ
  2026 -> দুই হাজার ছাব্বিশ     $30 -> ত্রিশ ডলার     ৳500 -> পাঁচশো টাকা     50% -> পঞ্চাশ পার্সেন্ট     #2 -> দুই নম্বর
and symbols (— · → / ☐) become natural pauses. Pure local, instant."""
import re

ONES = ("শূন্য এক দুই তিন চার পাঁচ ছয় সাত আট নয় দশ এগারো বারো তেরো চৌদ্দ পনেরো ষোলো সতেরো আঠারো উনিশ বিশ একুশ বাইশ তেইশ চব্বিশ "
        "পঁচিশ ছাব্বিশ সাতাশ আটাশ ঊনত্রিশ ত্রিশ একত্রিশ বত্রিশ তেত্রিশ চৌত্রিশ পঁয়ত্রিশ ছত্রিশ সাঁইত্রিশ আটত্রিশ ঊনচল্লিশ চল্লিশ একচল্লিশ বিয়াল্লিশ "
        "তেতাল্লিশ চুয়াল্লিশ পঁয়তাল্লিশ ছেচল্লিশ সাতচল্লিশ আটচল্লিশ ঊনপঞ্চাশ পঞ্চাশ একান্ন বাহান্ন তিপ্পান্ন চুয়ান্ন পঞ্চান্ন ছাপ্পান্ন সাতান্ন আটান্ন "
        "ঊনষাট ষাট একষট্টি বাষট্টি তেষট্টি চৌষট্টি পঁয়ষট্টি ছেষট্টি সাতষট্টি আটষট্টি ঊনসত্তর সত্তর একাত্তর বাহাত্তর তিয়াত্তর চুয়াত্তর পঁচাত্তর "
        "ছিয়াত্তর সাতাত্তর আটাত্তর ঊনআশি আশি একাশি বিরাশি তিরাশি চুরাশি পঁচাশি ছিয়াশি সাতাশি আটাশি ঊননব্বই নব্বই একানব্বই বিরানব্বই তিরানব্বই "
        "চুরানব্বই পঁচানব্বই ছিয়ানব্বই সাতানব্বই আটানব্বই নিরানব্বই").split()
# counted things: "ek ta" is said "একটা", "dui ta" -> "দুইটা", "char ta" -> "চারটা"
TA_FORM = {1: "এক", 2: "দুই", 3: "তিন", 4: "চার"}
BN2EN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
D = r"[0-9০-৯]"


def words(n):
    """Integer -> Bangladeshi Bangla words (Indian grouping: হাজার, লাখ, কোটি)."""
    n = int(n)
    if n < 0:
        return "মাইনাস " + words(-n)
    if n < 100:
        return ONES[n]
    out = []
    for size, name in ((10 ** 7, "কোটি"), (10 ** 5, "লাখ"), (1000, "হাজার")):
        if n >= size:
            out.append(words(n // size) + " " + name)
            n %= size
    if n >= 100:
        h = n // 100
        out.append(("এক" if h == 1 else ONES[h]) + "শো")
        n %= 100
    if n:
        out.append(ONES[n])
    return " ".join(out)


def year_words(y):
    y = int(y)
    if 1100 <= y < 2000 and y % 100:
        return ONES[y // 100] + "শো " + ONES[y % 100]       # 1971 -> উনিশশো একাত্তর
    return words(y)


def _num(s):
    return int(s.translate(BN2EN))


def time_words(h, m=0, ampm=""):
    h, m, ap = int(h), int(m), (ampm or "").lower().replace(".", "")
    if ap.startswith("p") and h < 12:
        h += 12
    if ap.startswith("a") and h == 12:
        h = 0
    if m == 45:                      # 4:45 -> পৌনে পাঁচটা
        pre, hh, tail = "পৌনে ", h + 1, ""
    else:
        pre = {15: "সোয়া ", 30: "সাড়ে "}.get(m, "")
        hh, tail = h, ("" if m in (0, 15, 30) else f" বেজে {words(m)} মিনিট")
    H = hh % 24
    part = "ভোর" if 4 <= H < 6 else "সকাল" if H < 12 and H >= 6 else "দুপুর" if 12 <= H < 16 else "বিকাল" if H < 18 and H >= 16 else "সন্ধ্যা" if 18 <= H < 20 else "রাত"
    h12 = (hh % 12) or 12
    base = {1: "একটা", 2: "দুইটা", 3: "তিনটা", 4: "চারটা"}.get(h12, ONES[h12] + "টা")
    if pre == "সাড়ে " and h12 in (1, 2):
        base = {1: "দেড়টা", 2: "আড়াইটা"}[h12]
        pre = ""
    show = bool(ap) or h >= 13 or h == 0
    return f"{part} {pre}{base}{tail}" if show else f"{pre}{base}{tail}"


def normalize(text):
    t = text
    # clock times: 10:00 PM, ১০:৩০, 4:45 pm
    t = re.sub(rf"\b({D}{{1,2}}):({D}{{2}})\s*([AaPp]\.?[Mm]\.?)?", lambda m: time_words(_num(m.group(1)), _num(m.group(2)), m.group(3) or ""), t)
    t = re.sub(rf"\b({D}{{1,2}})\s*([AaPp][Mm])\b", lambda m: time_words(_num(m.group(1)), 0, m.group(2)), t)
    # counted: ৪টায় / 4tay / 3 ta / ২টি
    def ta(m):
        n, suf = _num(m.group(1)), m.group(2)
        w = TA_FORM.get(n, words(n))
        suf = {"tay": "টায়", "ta": "টা", "ti": "টি", "te": "টে", "tar": "টার"}.get(suf.lower(), suf)
        return w + suf
    t = re.sub(rf"({D}+)\s*(টায়|টায়|টার|টা|টি|টে|tay|tar|ta|ti|te)(?![a-zA-Zঀ-৿]|(?<=টা)য়)", ta, t)
    # money / percent / numbering
    t = re.sub(rf"\$\s?({D}[{D[1:-1]},]*)", lambda m: words(_num(m.group(1).replace(",", ""))) + " ডলার", t)
    t = re.sub(rf"(?:৳|Tk\.?|BDT)\s?({D}[{D[1:-1]},]*)", lambda m: words(_num(m.group(1).replace(",", ""))) + " টাকা", t)
    t = re.sub(rf"({D}+(?:\.{D}+)?)\s?%", lambda m: _dec(m.group(1)) + " পার্সেন্ট", t)
    t = re.sub(rf"#\s?({D}+)", lambda m: words(_num(m.group(1))) + " নম্বর", t)
    # years
    t = re.sub(rf"(?<![{D[1:-1]}.:])((?:19|20|১৯|২০){D}{{2}})(?![{D[1:-1]}.:])", lambda m: year_words(_num(m.group(1))), t)
    # decimals and plain numbers (Indian commas allowed)
    t = re.sub(rf"(?<![\w.]){D}+\.{D}+(?![\w.])", lambda m: _dec(m.group(0)), t)
    t = re.sub(rf"(?<![\w.]){D}{{1,3}}(?:,{D}{{2,3}})+(?![\w])", lambda m: words(_num(m.group(0).replace(",", ""))), t)
    t = re.sub(rf"{D}+", lambda m: words(_num(m.group(0))) if len(m.group(0)) <= 9 else " ".join(ONES[int(c)] for c in m.group(0).translate(BN2EN)), t)
    # symbols -> pauses / words
    t = re.sub(r"\s*[—–·•|→←➜]\s*", ", ", t)
    t = re.sub(r"\s*[☐☑✅❌⚠️⏳🔁]\s*", " ", t)
    t = t.replace("&", " আর ").replace(" / ", " বা ").replace("+", " প্লাস ")
    t = re.sub(r"\s*\n+\s*", "। ", t)
    t = re.sub(r"(সকালে?|দুপুরে?|বিকালে?|বিকেলে?|সন্ধ্যায়?|রাতে?|ভোরে?)\s+(?:সকাল|দুপুর|বিকাল|সন্ধ্যা|রাত|ভোর)\s", r"\1 ", t)
    t = re.sub(r"([,।!?])\s*[,।]+", r"\1", t)
    return re.sub(r"\s{2,}", " ", t).strip(" ,")


def _dec(s):
    a, _, b = s.translate(BN2EN).partition(".")
    out = words(int(a))
    return out + (" দশমিক " + " ".join(ONES[int(c)] for c in b) if b else "")
