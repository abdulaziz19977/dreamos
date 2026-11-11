"""WhatsApp for client work — DreamOS drafts, YOU send.
 whatsapp <number or client name>: <ki bolte chao>   -> a ready message + a button that opens WhatsApp with it typed in (wa.me link).
                                                        Works with your normal WhatsApp / WhatsApp Business app, no API, no setup.
 inbox send <id>     (Chatwoot, incl. WhatsApp Business channel) send the drafted reply — only after you approve that exact text.
Client phone: `client add: Rahim Fashion | phone: 017xxxxxxxx`."""
import re
from urllib.parse import quote
from .. import db, privacy


def norm_number(s):
    d = re.sub(r"\D", "", s or "")
    if re.fullmatch(r"01[3-9]\d{8}", d):
        d = "88" + d
    elif re.fullmatch(r"1[3-9]\d{8}", d):
        d = "880" + d
    return d if 10 <= len(d) <= 15 else ""


def draft(ctx, target, idea, llm):
    from .. import clients, projects, quality
    num, name = norm_number(target), ""
    if not num:
        c = clients.find(ctx.ws_id, target)
        if c and c.get("phone"):
            num, name = norm_number(c["phone"]), c["name"]
        elif c:
            return f"'{c['name']}'-er phone number save kora nai. `client add: {c['name']} | phone: 017xxxxxxxx`"
        else:
            return "Number ba client pai ni. Example: `whatsapp 01712345678: website delivery 2 din late hobe`"
    ws = projects.get(ctx.ws_id) or {}
    sysm = ("Write ONE WhatsApp message from Noman (DreamLance IT) to " + (name or "a client") + ". Short, warm, professional, Banglish "
            "(or the language of the request), no emojis overload, no invented prices/dates — write [CONFIRM: ...] if unsure. "
            "Output only the message text.\n" + projects.prompt_block(ws))
    masked, mp = privacy.mask(idea)
    text, _ = quality.smart(ctx.ws_id, sysm, "What to say:\n" + masked, "write", llm=llm,
                            checklist="one message, short, polite, clear next step, no invented facts")
    text = privacy.unmask((text or "").strip().strip('"'), mp)
    if not text:
        return "AI theke draft pai ni."
    url = f"https://wa.me/{num}?text={quote(text)}"
    warn = "\n⚠️ [CONFIRM] jayga gulo pathanor age thik koro." if "[CONFIRM" in text else ""
    return (f"✉️ WhatsApp draft → +{num}{f' ({name})' if name else ''}:\n\n{text}{warn}\n\n[[link:{url}|WhatsApp-e kholo (tumi Send chapbe)]]\n"
            "Ami nije pathai na — WhatsApp khule tumi dekhe Send chapo.")
