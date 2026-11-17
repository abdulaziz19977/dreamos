"""Customer reply drafts (DreamReply-style) — paste a customer's message, get ready-to-send replies in Noman's voice.

  draft reply: <customer message>
  draft reply email|whatsapp|fb: <customer message>

It NEVER sends anything. It: (1) works out what the customer wants (price, demo, support, licence/key, refund, complaint, order status…),
(2) looks in your documents (`docs add <file>`: price list, FAQ, policy) for real facts, (3) writes 3 versions — short, friendly, formal — in
the customer's language (Bangla / Banglish / English), and (4) marks every fact it did NOT find as [fill: …] instead of making it up.
Refund / legal / chargeback / angry messages are flagged ⚠️ so you read them yourself first."""
import re

from . import db

INTENTS = [
    ("refund", r"refund|ferot|money back|chargeback|taka\s*ferot|টাকা\s*ফেরত|রিফান্ড|cancel"),
    ("legal", r"\b(legal|lawyer|police|sue|court|consumer|case)\b|মামলা|উকিল"),
    ("complaint", r"worst|scam|fraud|cheat|bad service|dhoka|protarona|ভুয়া|প্রতারণা|খারাপ|angry|disappointed|not working|kaj korche na|কাজ করছে না"),
    ("licence", r"licen[cs]e|key|activation|activate|লাইসেন্স|কি\b"),
    ("price", r"price|cost|rate|koto|দাম|কত|charge|fee|package|quotation|quote|দর"),
    ("demo", r"demo|trial|dekhte|দেখ|test korte|sample|live preview"),
    ("order", r"order|delivery|kobe pabo|কবে|track|shipping|payment (done|korechi)|paid|bkash|nagad|পেমেন্ট"),
    ("support", r"help|problem|error|issue|bug|fix|সমস্যা|hocche na|হচ্ছে না|login|password|install"),
    ("thanks", r"thank|thanks|dhonnobad|ধন্যবাদ|great|awesome|valo laglo"),
]
SENSITIVE = {"refund", "legal", "complaint"}
LANG_BN = re.compile(r"[ঀ-৿]")
BANGLISH = re.compile(r"\b(ami|apni|apnar|amar|kobe|koto|kemon|hobe|korbo|korte|chai|pai|nai|ache|hoy|bhai|vai|ji|dada|apu|dhonnobad|thik)\b", re.I)

TEMPLATES = {
    "price": ("Assalamu alaikum! Apnar interest-er jonno dhonnobad. [fill: package/price] — ki lagbe ektu bolben, ami thik package suggest korbo.",),
    "demo": ("Assalamu alaikum! Demo dekhar jonno [fill: demo link] — ba apni bolle ami WhatsApp-e dekhiye dite pari. Kon time-e shubidha?",),
    "licence": ("Assalamu alaikum! Apnar licence-er tottho check kortesi. Order/payment-er email ba TrxID ta ekbar pathaben? [fill: licence status]",),
    "support": ("Assalamu alaikum! Shomossha-r jonno dukkhito. Ekta screenshot ar kon page-e hocche ektu bolben — ami druto dekhchi.",),
    "order": ("Assalamu alaikum! Apnar order-er [fill: order status/date] — order number ta confirm korben? Ami check kore janacchi.",),
    "complaint": ("Apnar oshubidha-r jonno khub dukkhito. Ki hoyeche ektu details bolben? Ami nije dekhe [fill: ki korte pari] chesta korbo.",),
    "refund": ("Apnar kotha bujhte parchi. Refund policy [fill: policy] onujayi apnar case-ta ami dekhchi — order number ar karon ta pathaben?",),
    "legal": ("Apnar kotha ami gurutwer shathe nichhi. Details ta pathaben, ami nije shoraashori apnar shathe kotha bolbo.",),
    "thanks": ("Apnake dhonnobad! Aro kichu lagle bolben. 🙏",),
    "general": ("Assalamu alaikum! Apnar message-er jonno dhonnobad. [fill: uttor] — aro details bolle ami aro bhalo help korte parbo.",),
}


def classify(msg):
    t = (msg or "").lower()
    hit = [name for name, rx in INTENTS if re.search(rx, t, re.I)]
    primary = hit[0] if hit else "general"
    for s in ("legal", "refund", "complaint"):           # sensitive wins over everything else
        if s in hit:
            primary = s
            break
    return primary, hit


def language(msg):
    if LANG_BN.search(msg or ""):
        return "Bangla"
    if BANGLISH.search(msg or ""):
        return "Banglish"
    return "English"


def facts(ws_id, msg, k=4):
    try:
        from . import docs
        return [h["chunk"] for h in docs.retrieve(ws_id, msg, k)]
    except Exception:
        return []


SYS = ("You write customer replies for Noman at DreamLance IT (Bangladesh software/web agency). Warm, short, honest, human. "
       "Write exactly three versions labelled SHORT, FRIENDLY, FORMAL, in the customer's language ({lang}). "
       "Use ONLY the facts given; for any price, date, policy or promise that is not in the facts write [fill: what is needed] — never invent. "
       "Never promise a refund or a deadline. Sign as Noman, DreamLance IT. No markdown headings.")


def draft(ctx, msg, channel="", llm=None):
    msg = (msg or "").strip()
    if len(msg) < 3:
        return "Customer-er message-ta paste koro: `draft reply: <message>`"
    intent, hits = classify(msg)
    lang = language(msg)
    fs = facts(ctx.ws_id, msg)
    head = [f"✍️ Reply draft — {intent}" + (f" ({channel})" if channel else "") + f" · bhasha: {lang}"]
    if intent in SENSITIVE:
        head.append("⚠️ Sensitive message (refund/legal/complaint) — pathanor age tumi nije porbe, ami shudhu draft dilam.")
    body = ""
    if llm:
        usr = (f"Customer message ({channel or 'chat'}):\n{msg}\n\nDetected intent: {intent}\n\nFacts from Noman's documents:\n"
               + ("\n---\n".join(f[:600] for f in fs) if fs else "(none found)"))
        try:
            body = (llm(ctx.ws_id, SYS.format(lang=lang), usr, "write") or "").strip()
        except Exception:
            body = ""
    if not body:
        body = "(AI nei/uttor ashe ni — template draft)\n" + TEMPLATES.get(intent, TEMPLATES["general"])[0]
    missing = sorted(set(re.findall(r"\[fill:[^\]]+\]", body)))
    out = head + ["", body]
    if missing:
        out.append("\n✏️ Boshate hobe: " + ", ".join(missing))
    if not fs:
        out.append("💡 Documents-e price list/FAQ thakle (`docs add <file>`) ami real fact diye likhbo.")
    out.append("\nAmi kichu pathai ni — copy kore nijer hate pathao.")
    return "\n".join(out)


def detect(text):
    m = re.match(r"^\s*draft\s+reply(?:\s+(email|whatsapp|wa|fb|facebook|messenger|sms))?\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        ch = (m.group(1) or "").lower()
        return ("reply_draft", m.group(2).strip(), {"wa": "whatsapp", "facebook": "fb"}.get(ch, ch))
    return None
