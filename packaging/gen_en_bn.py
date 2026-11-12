"""Build app/data/en_bn.json.gz: common English words -> Bangla letters, the way Bangladeshis say them.
Source: CMU pronouncing dictionary (phonemes) + wordfreq (which words are common). Run once when updating:
    pip install cmudict wordfreq && python3 packaging/gen_en_bn.py
Bangladeshi English: t/d are ট/ড, British-style 'o' (job -> জব, doctor -> ডক্টর), 'er' -> আর, '-tion' -> শন."""
import gzip, json, re, sys
from pathlib import Path

C = {"B": "ব", "CH": "চ", "D": "ড", "DH": "দ", "F": "ফ", "G": "গ", "HH": "হ", "JH": "জ", "K": "ক", "L": "ল", "M": "ম", "N": "ন",
     "NG": "ং", "P": "প", "R": "র", "S": "স", "SH": "শ", "T": "ট", "TH": "থ", "V": "ভ", "Z": "জ", "ZH": "জ"}
V = {"AA": ("আ", "া"), "AE": ("অ্যা", "্যা"), "AH": ("আ", "া"), "AO": ("অ", ""), "AW": ("আউ", "াউ"), "AY": ("আই", "াই"), "EH": ("এ", "ে"),
     "ER": ("আ", "া"), "EY": ("এ", "ে"), "IH": ("ই", "ি"), "IY": ("ই", "ি"), "OW": ("ও", "ো"), "OY": ("অ", ""), "UH": ("উ", "ু"), "UW": ("উ", "ু")}


CONJ = set("ন্জ ন্চ ক্ট ক্স ক্র ক্ল ক্ষ গ্র গ্ল গ্ন চ্চ ঞ্জ ঞ্চ ন্ট ন্ড ন্স ন্ত ন্থ ন্ধ ম্প ম্ব প্র প্ল প্ট ব্র ব্ল ট্র ড্র ফ্র ফ্ল ফ্ট স্ক স্ট স্প স্ম স্ন স্ল স্থ স্ক্র স্ট্র স্প্র "
           "শ্র শ্ল ল্ড ল্প ল্ট ল্ক ল্ম ল্ফ ম্ম ট্ট দ্র থ্র ভ্র".split())
SPLIT2 = ("ie", "ia", "io", "iu", "ua", "ue", "uo", "eo", "oa", "ea", "uu")


def spell_groups(word, nvow):
    """Spelling vowel groups lined up with the vowel phonemes (Bangladeshis say reduced vowels by spelling)."""
    w = re.sub(r"(?<=[tsc])i(?=o[nu]|a[ln])", "", word)            # -tion, -sion, -cial, -tial: the i is not a vowel
    w = re.sub(r"^y(?=[aeiou])", "", w)
    gs = [(m.group(0), m.start()) for m in re.finditer(r"[aeiouy]+", w)]
    if len(gs) > nvow and re.search(r"[^aeiouy]e$", w):
        gs = gs[:-1]                                                # silent final e
    if len(gs) > nvow and re.search(r"[^aeiouy]es$", w):
        gs = gs[:-1]
    k = 0
    while len(gs) < nvow and k < len(gs):                         # client: 'ie' is two vowels
        g, pos = gs[k]
        if len(g) == 2 and g in SPLIT2:
            gs[k:k + 1] = [(g[0], pos), (g[1], pos + 1)]
        k += 1
    if len(gs) != nvow:
        return None
    return [(g, w[pos + len(g):]) for g, pos in gs]


WORD = [""]


def to_bn(phones, word=""):
    WORD[0] = word
    ph = [re.sub(r"\d", "", p) for p in phones]
    st = [re.sub(r"\D", "", p) for p in phones]
    vidx = [i for i, p in enumerate(ph) if p in V]
    groups = spell_groups(word, len(vidx)) if word else None
    G = {i: groups[n] for n, i in enumerate(vidx)} if groups else {}
    first_v = vidx[0] if vidx else -1
    toks = []                         # list of (kind, text)  kind: c | v
    i = 0
    while i < len(ph):
        p, nxt = ph[i], ph[i + 1] if i + 1 < len(ph) else ""
        prev = toks[-1][0] if toks else "start"
        if p in ("W", "Y") and nxt in V:
            v = nxt
            if p == "Y" and v in ("UW", "UH"):
                toks.append(("v", "িউ" if prev == "c" else "ইউ"))
            elif p == "W" and v in ("IH", "IY"):
                toks.append(("v", "উই"))
            else:
                if p == "W":
                    head = "োয়" if (i > 0 and ph[i - 1] == "K") else "ওয়"     # quality -> কোয়ালিটি, web -> ওয়েব
                else:
                    head = "িয়" if prev == "c" else "ইয়"
                k = _kar(v, ph, st, i + 1, G, first_v)
                if p == "W" and v == "AA":
                    k = "া"
                toks.append(("v", head + k))
            if v == "ER" or _r_after(v, ph, i + 1):
                pass
            i += 2
            if v == "ER":
                toks.append(("c", "র"))
            continue
        if p in V:
            if prev == "v":
                toks.append(("v", "য়" + _kar(p, ph, st, i, G, first_v)))
            elif prev == "start":
                toks.append(("v", _ind(p, ph, st, i, G, first_v)))
            else:
                toks.append(("v", _kar(p, ph, st, i, G, first_v)))
            if p == "ER":
                toks.append(("c", "র"))
            if p == "OY":
                toks.append(("v", "য়"))
            i += 1
            continue
        if p == "Z" and i == len(ph) - 1 and prev == "c":
            bn = "স"                                                 # sales -> সেলস, ads -> অ্যাডস
        else:
            bn = C.get(p, "য়" if p == "Y" else "ও" if p == "W" else "")
        toks.append(("c", bn))
        i += 1
    out = ""
    for n, (kind, t) in enumerate(toks):
        if kind == "c" and n and toks[n - 1][0] == "c" and t and toks[n - 1][1] not in ("ং", ""):
            pair = toks[n - 1][1] + "্" + t
            if toks[n - 1][1] == "র" or t == "র" or pair in CONJ or (n == len(toks) - 1 and toks[n - 1][1] in "কপফস"):
                out = out + "্"
        out += t
    return out.replace("ন্জ", "ঞ্জ").replace("ন্চ", "ঞ্চ")


def _r_after(p, ph, i):
    return i + 1 < len(ph) and ph[i + 1] == "R" and (i + 2 >= len(ph) or ph[i + 2] not in V)


def _kar(p, ph, st, i, G=None, first_v=-1):
    g = (G or {}).get(i)
    if p == "AA":
        return "া" if (i + 1 < len(ph) and ph[i + 1] == "R") else ""   # car -> কার, job -> জব (British style)
    if p == "AO" and _r_after(p, ph, i) and re.search(r"(port|oor|ours?$|ores?$|oard)", WORD[0]):
        return "ো"                                                     # report -> রিপোর্ট, store -> স্টোর
    if p == "EH" and _r_after(p, ph, i):
        return "েয়া"                                                 # care -> কেয়ার, share -> শেয়ার
    if p == "AE" and i + 1 < len(ph) and ph[i + 1] in ("S", "F", "TH") and (i + 2 >= len(ph) or ph[i + 2] not in V):
        return "া"                                                     # class -> ক্লাস, master -> মাস্টার, after -> আফটার (British)
    if p in ("IH", "IY") and _r_after(p, ph, i) and st[i] != "0":
        return "িয়া"                                                 # here -> হিয়ার, clear -> ক্লিয়ার
    if st[i] == "0" and p in ("AH", "IH", "ER") and g:
        L, rest = (g[0][-1] if len(g[0]) > 1 and g[0][-1] != "y" else g[0][0]), g[1]
        if p == "ER":
            return "" if L == "o" else "া"                             # doctor -> ডক্টর, computer -> কম্পিউটার
        if L == "i" and p == "AH" and rest == "le":
            return "াই"                                                # mobile -> মোবাইল
        if L == "e" and rest == "":
            return ""                                                  # google -> গুগল, people -> পিপল
        if L == "a" and rest.startswith("g"):
            return "ে"                                                 # message -> মেসেজ, package, manager
        if L == "e" and i == first_v and p == "IH":
            return "ি"                                                 # report -> রিপোর্ট, delivery -> ডিলিভারি
        if L == "e":
            return "ে"                                                 # market -> মার্কেট, payment -> পেমেন্ট
        if L == "i" or L == "y":
            return "ি"
        if L == "a":
            if i == len(ph) - 1:
                return "া"
            return "ে" if p == "IH" else "া"                           # manager -> ম্যানেজার, data -> ডেটা
        if L == "u":
            return "া"                                                 # product -> প্রডাক্ট
        if L == "o":
            return "" if i < len(ph) - 1 else "ো"                     # computer -> কম্পিউটার, -tion -> শন
    if p == "AH" and st[i] == "0":
        if i == len(ph) - 1:
            return "া"
        if i == len(ph) - 2 and ph[-1] == "M":
            return "ে"
        return ""
    return V[p][1]


def _ind(p, ph, st, i, G=None, first_v=-1):
    g = (G or {}).get(i)
    if p == "AA" and not (i + 1 < len(ph) and ph[i + 1] == "R"):
        return "অ"                                                     # office, online
    if p == "EH" and _r_after(p, ph, i):
        return "এয়া"
    if p == "AE" and i + 1 < len(ph) and ph[i + 1] in ("S", "F", "TH") and (i + 2 >= len(ph) or ph[i + 2] not in V):
        return "আ"
    if p == "AH" and st[i] == "0" and g and g[0][0] == "a":
        return "অ্যা"                                                  # account -> অ্যাকাউন্ট
    if p == "IH" and st[i] == "0" and g and g[0][0] == "e":
        return "ই"
    return V[p][0]


def main():
    import cmudict, wordfreq
    d = cmudict.dict()
    words = [w for w in wordfreq.top_n_list("en", 40000) if w.isalpha() and w.isascii() and len(w) > 1 and w in d]
    data = {w: to_bn(d[w][0], w) for w in words}
    out = Path(__file__).resolve().parent.parent / "app" / "data" / "en_bn.json.gz"
    out.parent.mkdir(exist_ok=True)
    with gzip.open(out, "wt", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(len(data), "words ->", out, out.stat().st_size // 1024, "KB")
    for w in sys.argv[1:]:
        print(w, data.get(w))


if __name__ == "__main__":
    main()
