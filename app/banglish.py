"""Banglish (Bangla written in English letters) -> Bangla script, locally and instantly (no AI, no internet).
Used so the Bangla neural voice can start speaking at once. A dictionary of common words gives correct spelling;
other words go through phonetic rules (Avro-like). Clear English words (website, client, report…) stay as they are."""
import re

WORDS = {
    # pronouns / people
    "ami": "আমি", "amra": "আমরা", "amar": "আমার", "amader": "আমাদের", "amake": "আমাকে", "amay": "আমায়", "tumi": "তুমি", "tomra": "তোমরা",
    "tomar": "তোমার", "tmr": "তোমার", "tomader": "তোমাদের", "tomake": "তোমাকে", "tmk": "তোমাকে", "tomay": "তোমায়", "apni": "আপনি", "apnar": "আপনার",
    "apnake": "আপনাকে", "se": "সে", "she": "সে", "tar": "তার", "take": "তাকে", "tara": "তারা", "tader": "তাদের", "ora": "ওরা", "oder": "ওদের",
    "ke": "কে", "kar": "কার", "bhai": "ভাই", "vai": "ভাই", "apu": "আপু", "shobai": "সবাই", "sobai": "সবাই", "keu": "কেউ",
    # this/that/question words
    "ei": "এই", "oi": "ওই", "eta": "এটা", "ota": "ওটা", "eita": "এইটা", "oita": "ওইটা", "egulo": "এগুলো", "ogulo": "ওগুলো", "eigula": "এইগুলা",
    "oigula": "ওইগুলা", "gulo": "গুলো", "gula": "গুলা", "ki": "কী", "keno": "কেন", "kno": "কেন", "kothay": "কোথায়", "kobe": "কবে",
    "kokhon": "কখন", "kivabe": "কীভাবে", "kibhabe": "কীভাবে", "koto": "কত", "koyta": "কয়টা", "kon": "কোন", "kemon": "কেমন", "kmn": "কেমন",
    "kichu": "কিছু", "kono": "কোনো", "konta": "কোনটা", "jeta": "যেটা", "ja": "যা", "je": "যে", "jodi": "যদি", "tahole": "তাহলে", "tobe": "তবে",
    # be / have
    "achi": "আছি", "achhi": "আছি", "acho": "আছো", "achho": "আছো", "ache": "আছে", "achhe": "আছে", "achen": "আছেন", "chilo": "ছিল", "chhilo": "ছিল",
    "chilam": "ছিলাম", "chhilam": "ছিলাম", "hobe": "হবে", "hbe": "হবে", "hoy": "হয়", "hoyeche": "হয়েছে", "hoyechhe": "হয়েছে", "hoye": "হয়ে",
    "hoyni": "হয়নি", "holo": "হলো", "hole": "হলে", "hocche": "হচ্ছে", "hochhe": "হচ্ছে", "hoite": "হতে", "hote": "হতে", "nai": "নাই", "nei": "নেই",
    # do / give / take / say / see / go
    "kori": "করি", "koro": "করো", "korbo": "করবো", "korbe": "করবে", "korben": "করবেন", "korchi": "করছি", "korchhi": "করছি", "korcho": "করছো",
    "korechi": "করেছি", "korechhi": "করেছি", "koreche": "করেছে", "korecho": "করেছো", "kore": "করে", "korte": "করতে", "korle": "করলে", "korlam": "করলাম",
    "korun": "করুন", "kora": "করা", "korar": "করার", "korlo": "করলো", "dao": "দাও", "dibo": "দিবো", "debo": "দেবো", "dilam": "দিলাম", "diye": "দিয়ে",
    "dite": "দিতে", "deya": "দেয়া", "dewa": "দেওয়া", "diyechi": "দিয়েছি", "nao": "নাও", "nibo": "নিবো", "niye": "নিয়ে", "nite": "নিতে", "niyechi": "নিয়েছি",
    "bolo": "বলো", "bolbo": "বলবো", "bole": "বলে", "bolte": "বলতে", "bollam": "বললাম", "bolchi": "বলছি", "bolechi": "বলেছি", "bolben": "বলবেন",
    "dekho": "দেখো", "dekhbo": "দেখবো", "dekhe": "দেখে", "dekhte": "দেখতে", "dekhlam": "দেখলাম", "dekhechi": "দেখেছি", "dekhao": "দেখাও",
    "jao": "যাও", "jabo": "যাবো", "jai": "যাই", "jay": "যায়", "jete": "যেতে", "gelo": "গেলো", "gechi": "গেছি", "geche": "গেছে", "esho": "এসো",
    "ashbo": "আসবো", "ashe": "আসে", "ashche": "আসছে", "chai": "চাই", "chao": "চাও", "chan": "চান", "lagbe": "লাগবে", "lage": "লাগে", "laglo": "লাগলো",
    "pari": "পারি", "paro": "পারো", "parbo": "পারবো", "parbe": "পারবে", "pare": "পারে", "parben": "পারবেন", "pabo": "পাবো", "pai": "পাই", "peyechi": "পেয়েছি",
    "rakhbo": "রাখবো", "rakho": "রাখো", "rekhechi": "রেখেছি", "rekhe": "রেখে", "rakhte": "রাখতে", "rakha": "রাখা", "pathabo": "পাঠাবো", "pathao": "পাঠাও",
    "pathiye": "পাঠিয়ে", "bujhte": "বুঝতে", "bujhlam": "বুঝলাম", "bujhi": "বুঝি", "jani": "জানি", "jano": "জানো", "janabo": "জানাবো", "janao": "জানাও",
    "shuno": "শোনো", "shunchi": "শুনছি", "khao": "খাও", "khete": "খেতে", "ghumao": "ঘুমাও", "guchiye": "গুছিয়ে", "banabo": "বানাবো", "banao": "বানাও",
    "baniye": "বানিয়ে", "banano": "বানানো", "likho": "লিখো", "likhbo": "লিখবো", "likhe": "লিখে", "khujbo": "খুঁজবো", "khuje": "খুঁজে", "thako": "থাকো",
    "thakbe": "থাকবে", "thake": "থাকে", "theko": "থেকো", "cholbe": "চলবে", "chole": "চলে", "cholche": "চলছে", "mone": "মনে", "porbe": "পড়বে",
    # yes / no / connectors
    "thik": "ঠিক", "accha": "আচ্ছা", "acha": "আচ্ছা", "achcha": "আচ্ছা", "haan": "হ্যাঁ", "ha": "হ্যাঁ", "hya": "হ্যাঁ", "na": "না", "ar": "আর",
    "ebong": "এবং", "kintu": "কিন্তু", "tai": "তাই", "karon": "কারণ", "jonno": "জন্য", "jnno": "জন্য", "theke": "থেকে", "shathe": "সাথে", "sathe": "সাথে",
    "moddhe": "মধ্যে", "upore": "উপরে", "niche": "নিচে", "age": "আগে", "pore": "পরে", "por": "পর", "porer": "পরের", "o": "ও", "to": "তো", "i": "ই",
    "e": "এ", "er": "এর", "re": "রে", "ki?": "কী?", "naki": "নাকি", "shudhu": "শুধু", "sudhu": "শুধু", "abar": "আবার", "aro": "আরো", "ekdom": "একদম",
    # time
    "ekhon": "এখন", "akhon": "এখন", "ekhane": "এখানে", "okhane": "ওখানে", "aj": "আজ", "ajke": "আজকে", "kal": "কাল", "kalke": "কালকে",
    "porshu": "পরশু", "din": "দিন", "diner": "দিনের", "rat": "রাত", "raat": "রাত", "rate": "রাতে", "shokal": "সকাল", "sokal": "সকাল", "shokale": "সকালে",
    "dupur": "দুপুর", "bikal": "বিকাল", "bikel": "বিকেল", "shondha": "সন্ধ্যা", "shondhay": "সন্ধ্যায়", "shoptah": "সপ্তাহ", "mash": "মাস", "bochor": "বছর",
    "ghonta": "ঘণ্টা", "minute": "মিনিট", "tay": "টায়", "shombar": "সোমবার", "mongolbar": "মঙ্গলবার", "budhbar": "বুধবার", "brihoshpotibar": "বৃহস্পতিবার",
    "shukrobar": "শুক্রবার", "shonibar": "শনিবার", "robibar": "রবিবার", "tarikh": "তারিখ",
    # common nouns / adjectives
    "kaj": "কাজ", "kajer": "কাজের", "kajta": "কাজটা", "valo": "ভালো", "bhalo": "ভালো", "kharap": "খারাপ", "khub": "খুব", "onek": "অনেক", "beshi": "বেশি",
    "besi": "বেশি", "kom": "কম", "ektu": "একটু", "sob": "সব", "shob": "সব", "notun": "নতুন", "purono": "পুরনো", "boro": "বড়", "choto": "ছোট",
    "chhoto": "ছোট", "sundor": "সুন্দর", "shundor": "সুন্দর", "darun": "দারুণ", "khobor": "খবর", "kotha": "কথা", "nam": "নাম", "naam": "নাম",
    "taka": "টাকা", "dam": "দাম", "shesh": "শেষ", "baki": "বাকি", "joruri": "জরুরি", "shuru": "শুরু", "chalu": "চালু", "bondho": "বন্ধ", "jinish": "জিনিস",
    "manush": "মানুষ", "dokan": "দোকান", "bari": "বাড়ি", "basha": "বাসা", "pani": "পানি", "bishram": "বিশ্রাম", "chinta": "চিন্তা",
    "shomoy": "সময়", "somoy": "সময়", "prothom": "প্রথম", "prothomta": "প্রথমটা", "ditiyo": "দ্বিতীয়", "shuprobhat": "সুপ্রভাত", "shubho": "শুভ",
    "dhonnobad": "ধন্যবাদ", "alhamdulillah": "আলহামদুলিল্লাহ", "inshallah": "ইনশাআল্লাহ", "insha": "ইনশা", "allah": "আল্লাহ", "assalamu": "আসসালামু",
    "alaikum": "আলাইকুম", "ji": "জি", "ok": "ওকে", "okay": "ওকে", "bindas": "বিন্দাস", "mon": "মন", "shorir": "শরীর", "obostha": "অবস্থা",
    # numbers / counters
    "ekta": "একটা", "duita": "দুইটা", "duto": "দুটো", "tinta": "তিনটা", "charta": "চারটা", "pachta": "পাঁচটা", "ta": "টা", "ti": "টি", "ek": "এক",
    "dui": "দুই", "tin": "তিন", "char": "চার", "panch": "পাঁচ", "chhoy": "ছয়", "choy": "ছয়", "sat": "সাত", "noy": "নয়", "dosh": "দশ", "bish": "বিশ",
    "hajar": "হাজার", "lakh": "লাখ", "shoto": "শত",
    # work words people say in Banglish (keep pronunciation natural in the Bangla voice)
    "client": "ক্লায়েন্ট", "meeting": "মিটিং", "website": "ওয়েবসাইট", "task": "টাস্ক", "save": "সেভ", "draft": "ড্রাফট", "report": "রিপোর্ট",
    "post": "পোস্ট", "ad": "অ্যাড", "ads": "অ্যাডস", "facebook": "ফেসবুক", "google": "গুগল", "order": "অর্ডার", "project": "প্রজেক্ট", "ready": "রেডি",
    "file": "ফাইল", "folder": "ফোল্ডার", "mail": "মেইল", "email": "ইমেইল", "reply": "রিপ্লাই", "check": "চেক", "update": "আপডেট", "plan": "প্ল্যান",
    "design": "ডিজাইন", "video": "ভিডিও", "app": "অ্যাপ", "software": "সফটওয়্যার", "customer": "কাস্টমার", "invoice": "ইনভয়েস", "backup": "ব্যাকআপ",
    "server": "সার্ভার", "phone": "ফোন", "call": "কল", "message": "মেসেজ", "page": "পেজ", "team": "টিম", "seo": "এসইও", "ai": "এআই",
    "don": "ডন", "noman": "নোমান", "dreamos": "ড্রিমওএস", "dreamlance": "ড্রিমল্যান্স", "it": "আইটি", "please": "প্লিজ", "sorry": "সরি", "hi": "হাই",
    "hello": "হ্যালো", "thanks": "থ্যাংকস", "done": "ডান", "list": "লিস্ট", "link": "লিংক", "setting": "সেটিং", "settings": "সেটিংস",
}

# English words that are clearly English: leave them, the voice reads them fine
ENGLISH_HINT = re.compile(r"(tion|sion|ck|ph|q|x|w|ee|oo|ea|ou|ight|ing$|ly$|ment$|ness$|able$|^th[aeiou]+[rnt]$)")
CONS = [("chh", "ছ"), ("kh", "খ"), ("gh", "ঘ"), ("ch", "চ"), ("jh", "ঝ"), ("th", "থ"), ("dh", "ধ"), ("ph", "ফ"), ("bh", "ভ"), ("sh", "শ"),
        ("ng", "ং"), ("rh", "ঢ়"), ("k", "ক"), ("g", "গ"), ("c", "চ"), ("j", "জ"), ("z", "জ"), ("t", "ত"), ("d", "দ"), ("n", "ন"), ("p", "প"),
        ("f", "ফ"), ("b", "ব"), ("v", "ভ"), ("m", "ম"), ("r", "র"), ("l", "ল"), ("s", "স"), ("h", "হ"), ("y", "য়")]
VOW = [("oi", "ঐ", "ৈ"), ("ou", "ঔ", "ৌ"), ("ee", "ঈ", "ী"), ("oo", "উ", "ু"), ("a", "আ", "া"), ("i", "ই", "ি"), ("u", "উ", "ু"),
       ("e", "এ", "ে"), ("o", "ও", "ো")]
BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def _phonetic(w):
    out, i, prev_cons = "", 0, False
    while i < len(w):
        for lat, bn in CONS:
            if w.startswith(lat, i):
                if lat == "y" and not out:
                    bn = "ই"
                out += bn
                i += len(lat)
                prev_cons = lat not in ("ng",)
                break
        else:
            for lat, full, kar in VOW:
                if w.startswith(lat, i):
                    out += kar if prev_cons else full
                    i += len(lat)
                    prev_cons = False
                    break
            else:
                out += w[i]
                i += 1
                prev_cons = False
    return out


def word(w):
    low = w.lower()
    if low in WORDS:
        return WORDS[low]
    base = re.match(r"^([a-z]+?)(er|ke|te|ta|ti|gulo|ra|e)$", low)          # kajer, clientke, websiteta
    if base and base.group(1) in WORDS:
        return WORDS[base.group(1)] + {"er": "ের", "ke": "কে", "te": "তে", "ta": "টা", "ti": "টি", "gulo": "গুলো", "ra": "রা", "e": "ে"}[base.group(2)]
    if len(low) <= 1 or ENGLISH_HINT.search(low) or w.isupper():
        return w
    return _phonetic(low)


def to_bangla(text):
    """'Aj tomar duita kaj ache' -> 'আজ তোমার দুইটা কাজ আছে' (best effort)."""
    out = re.sub(r"[\w@.-]+\.[A-Za-z]{2,}\S*|[A-Za-z]+",                       # domains / emails stay as they are
                 lambda m: m.group(0) if "." in m.group(0) else word(m.group(0)), text)
    return re.sub(r"\.(\s|$)", r"।\1", out.translate(BN_DIGITS))
