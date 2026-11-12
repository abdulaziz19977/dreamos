"""Banglish (Bangla written in English letters) -> Bangla script, locally and instantly (no AI, no internet).
Used so the Bangla neural voice can start speaking at once. A dictionary of common words gives correct spelling;
other words go through phonetic rules (Avro-like).
English words are written the way Bangladeshis SAY them (so the Bangla voice keeps one Bangali accent, no English accent mid-sentence):
a hand-checked list of everyday work words, then ~35k common English words from the CMU pronouncing dictionary converted with
Bangladeshi English rules (t/d -> ট/ড, British 'o' and 'a': job -> জব, class -> ক্লাস, -tion -> শন), acronyms letter by letter (PDF -> পিডিএফ)."""
import gzip
import json
import re
from pathlib import Path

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
    "moto": "মতো", "mot": "মত", "tarpor": "তারপর", "tokhon": "তখন", "jokhon": "যখন", "shei": "সেই", "sei": "সেই", "eibar": "এইবার",
    "ebar": "এবার", "kemne": "কেমনে", "shuru": "শুরু", "install": "ইনস্টল",
}

# Everyday English work words, spelled the way Bangladeshis say them (wins over the generated list)
EN_FIX = {
    "business": "বিজনেস", "news": "নিউজ", "english": "ইংলিশ", "problem": "প্রবলেম", "version": "ভার্সন", "hardware": "হার্ডওয়্যার",
    "youtube": "ইউটিউব", "whatsapp": "হোয়াটসঅ্যাপ", "instagram": "ইনস্টাগ্রাম", "tiktok": "টিকটক", "linkedin": "লিংকডইন", "twitter": "টুইটার",
    "messenger": "মেসেঞ্জার", "chatgpt": "চ্যাটজিপিটি", "laptop": "ল্যাপটপ", "computer": "কম্পিউটার", "online": "অনলাইন", "offline": "অফলাইন",
    "office": "অফিস", "apps": "অ্যাপস", "sir": "স্যার", "madam": "ম্যাডাম", "thank": "থ্যাংক", "bye": "বাই", "internet": "ইন্টারনেট",
    "wifi": "ওয়াইফাই", "password": "পাসওয়ার্ড", "login": "লগইন", "logout": "লগআউট", "admin": "অ্যাডমিন", "dashboard": "ড্যাশবোর্ড",
    "plugin": "প্লাগইন", "theme": "থিম", "domain": "ডোমেইন", "hosting": "হোস্টিং", "database": "ডাটাবেজ", "data": "ডাটা", "marketing": "মার্কেটিং",
    "digital": "ডিজিটাল", "boost": "বুস্ট", "content": "কনটেন্ট", "caption": "ক্যাপশন", "reel": "রিল", "reels": "রিলস", "story": "স্টোরি",
    "live": "লাইভ", "payment": "পেমেন্ট", "bkash": "বিকাশ", "nagad": "নগদ", "delivery": "ডেলিভারি", "courier": "কুরিয়ার", "product": "প্রোডাক্ট",
    "stock": "স্টক", "sale": "সেল", "sales": "সেলস", "discount": "ডিসকাউন্ট", "offer": "অফার", "price": "প্রাইস", "support": "সাপোর্ট",
    "deadline": "ডেডলাইন", "schedule": "শিডিউল", "calendar": "ক্যালেন্ডার", "reminder": "রিমাইন্ডার", "upgrade": "আপগ্রেড", "download": "ডাউনলোড",
    "upload": "আপলোড", "drive": "ড্রাইভ", "excel": "এক্সেল", "word": "ওয়ার্ড", "logo": "লোগো", "banner": "ব্যানার", "template": "টেমপ্লেট",
    "web": "ওয়েব", "mobile": "মোবাইল", "android": "অ্যান্ড্রয়েড", "iphone": "আইফোন", "apple": "অ্যাপল", "windows": "উইন্ডোজ", "linux": "লিনাক্স",
    "code": "কোড", "bug": "বাগ", "fix": "ফিক্স", "error": "এরর", "test": "টেস্ট", "deploy": "ডেপ্লয়", "api": "এপিআই", "gemini": "জেমিনি",
    "claude": "ক্লড", "model": "মডেল", "manager": "ম্যানেজার", "account": "অ্যাকাউন্ট", "bank": "ব্যাংক", "dollar": "ডলার", "percent": "পার্সেন্ট",
    "idea": "আইডিয়া", "important": "ইম্পর্ট্যান্ট", "urgent": "আর্জেন্ট", "free": "ফ্রি", "premium": "প্রিমিয়াম", "school": "স্কুল",
    "madrasa": "মাদ্রাসা", "student": "স্টুডেন্ট", "teacher": "টিচার", "class": "ক্লাস", "exam": "এক্সাম", "result": "রেজাল্ট", "shop": "শপ",
    "store": "স্টোর", "brand": "ব্র্যান্ড", "system": "সিস্টেম", "management": "ম্যানেজমেন্ট", "master": "মাস্টার", "office's": "অফিসের",
    "campaign": "ক্যাম্পেইন", "budget": "বাজেট", "target": "টার্গেট", "audience": "অডিয়েন্স", "lead": "লিড", "leads": "লিডস", "follow": "ফলো",
    "followers": "ফলোয়ার্স", "like": "লাইক", "share": "শেয়ার", "comment": "কমেন্ট", "inbox": "ইনবক্স", "chat": "চ্যাট", "group": "গ্রুপ",
    "service": "সার্ভিস", "agency": "এজেন্সি", "freelance": "ফ্রিল্যান্স", "freelancer": "ফ্রিল্যান্সার", "contract": "কন্ট্রাক্ট", "salary": "স্যালারি",
    "office-e": "অফিসে", "screen": "স্ক্রিন", "button": "বাটন", "click": "ক্লিক", "menu": "মেনু", "search": "সার্চ", "ranking": "র‍্যাংকিং",
    "keyword": "কিওয়ার্ড", "keywords": "কিওয়ার্ডস", "traffic": "ট্রাফিক", "conversion": "কনভার্শন", "analytics": "অ্যানালিটিক্স", "console": "কনসোল",
    "voice": "ভয়েস", "mic": "মাইক", "speaker": "স্পিকার", "photo": "ফটো", "image": "ইমেজ", "edit": "এডিট", "editing": "এডিটিং", "subtitle": "সাবটাইটেল",
    "status": "স্ট্যাটাস", "pending": "পেন্ডিং", "approve": "অ্যাপ্রুভ", "approval": "অ্যাপ্রুভাল", "permission": "পারমিশন", "run": "রান",
}
LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", "এ বি সি ডি ই এফ জি এইচ আই জে কে এল এম এন ও পি কিউ আর এস টি ইউ ভি ডাব্লিউ এক্স ওয়াই জেড".split()))
_EN = {}


def _en():
    if not _EN:
        try:
            with gzip.open(Path(__file__).with_name("data") / "en_bn.json.gz", "rt", encoding="utf-8") as f:
                _EN.update(json.load(f))
        except Exception:
            _EN["_"] = ""
        _EN.update(EN_FIX)
    return _EN

# English-looking word that is not in the lists: read with English-style letters (t -> ট, -tion -> শন)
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


EN_RULES = [("tion", "শন"), ("sion", "শন"), ("ture", "চার"), ("ight", "াইট"), ("ck", "ক"), ("ph", "ফ"), ("th", "থ"), ("sh", "শ"), ("ch", "চ"),
            ("qu", "কোয়"), ("x", "ক্স"), ("ee", "ি"), ("ea", "ি"), ("oo", "ু"), ("ou", "াউ"), ("ow", "াউ"), ("ay", "ে"), ("ai", "ে"), ("er", "ার"),
            ("w", "ওয়"), ("t", "ট"), ("d", "ড"), ("k", "ক"), ("c", "ক"), ("g", "গ"), ("j", "জ"), ("z", "জ"), ("n", "ন"), ("p", "প"), ("f", "ফ"),
            ("b", "ব"), ("v", "ভ"), ("m", "ম"), ("r", "র"), ("l", "ল"), ("s", "স"), ("h", "হ"), ("y", "ি"), ("q", "ক"),
            ("a", "্যা"), ("e", "ে"), ("i", "ি"), ("o", "ো"), ("u", "া")]
IND = {"ি": "ই", "ু": "উ", "াউ": "আউ", "ে": "এ", "ার": "আর", "্যা": "অ্যা", "ো": "ও", "া": "আ", "াইট": "আইট", "ওয়": "ওয়"}


def _english(low):
    """Rough Bangladeshi reading of an English word that is in no list (rare)."""
    w = re.sub(r"(?<=[^aeiou])e$", "", low)
    out, i, prev_v = "", 0, True
    while i < len(w):
        for lat, bn in EN_RULES:
            if w.startswith(lat, i):
                is_v = bn[0] in "্ািীুূেৈোৌ"
                if is_v and prev_v:
                    bn = IND.get(bn, bn) if not out else "য়" + bn.lstrip("্য")
                out += bn
                prev_v = is_v or bn.endswith("য়")
                i += len(lat)
                break
        else:
            i += 1
    return out


def word(w):
    low = w.lower()
    if low in WORDS:
        return WORDS[low]
    base = re.match(r"^([a-z]+?)(er|ke|te|ta|ti|gulo|ra|e)$", low)          # kajer, clientke, websiteta
    if base and (base.group(1) in WORDS or base.group(1) in EN_FIX):
        stem = WORDS.get(base.group(1)) or EN_FIX[base.group(1)]
        return stem + {"er": "ের", "ke": "কে", "te": "তে", "ta": "টা", "ti": "টি", "gulo": "গুলো", "ra": "রা", "e": "ে"}[base.group(2)]
    if w.isupper() and 2 <= len(w) <= 5:
        return "".join(LETTERS[c] for c in low)                              # PDF -> পিডিএফ, CEO -> সিইও
    en = _en()
    if low in en and low != "_":
        return en[low]
    if len(low) <= 1:
        return LETTERS.get(low, w)
    if ENGLISH_HINT.search(low):
        return _english(low)
    return _phonetic(low)


def to_bangla(text):
    """'Aj tomar duita kaj ache' -> 'আজ তোমার দুইটা কাজ আছে' (best effort)."""
    out = re.sub(r"[\w@.-]+\.[A-Za-z]{2,}\S*|[A-Za-z]+",                       # domains / emails stay as they are
                 lambda m: m.group(0) if "." in m.group(0) else word(m.group(0)), text)
    return re.sub(r"\.(\s|$)", r"।\1", out.translate(BN_DIGITS))
