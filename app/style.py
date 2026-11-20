"""Response style — how DreamOS talks in the normal chat (length, tone, depth). Like Claude's "styles".

  style                      show the current style
  style list                 the ready styles
  style short                use it in ALL chats (owner only)           style short|detailed|simple|formal|teacher|friendly
  style here teacher         use it only in THIS chat
  style: <your own words>    a custom style for all chats, e.g.  style: choto choto line-e, Banglish-e, example shoho
  style here: <words>        a custom style for this chat only
  style off / style here off remove it (this chat falls back to the all-chats style)
Also a drop-down above the chat box (this chat). It only changes HOW the answer is written — never what DreamOS may do, never the permission rules.
Not used for builds, agent jobs or code (those have their own instructions)."""
import re

from . import db

STYLES = {
    "short": ("Choto", "Maximum 3-4 short lines. Answer first, no intro, no recap, no bullet lists unless asked."),
    "detailed": ("Details", "Thorough and well organised: explain the why, give steps and examples, mention edge cases and what to do next. Use headings/bullets when it helps."),
    "simple": ("Shoja", "Very simple words, short sentences, a small everyday example. No jargon; if a technical word is needed, explain it in one line."),
    "formal": ("Formal", "Polite, professional and precise. No slang, no jokes, no emojis. Suitable to forward to a client."),
    "teacher": ("Teacher", "Teach step by step like a patient teacher: small steps, one example, then a one-line check question or summary."),
    "friendly": ("Friendly", "Warm, casual Banglish like a close colleague, a little humour, short."),
}
CUSTOM_MAX = 300
RX = re.compile(r"^\s*style(?:\s+(here))?\s*(?:[:\-—]\s*(.{3,%d})|\s+([a-z]+))?\s*$" % CUSTOM_MAX, re.I | re.S)


def _key(ws_id, tid):
    return f"reply_style_t{int(tid)}" if tid else f"reply_style_w{int(ws_id)}_t0"


def _tid(ws_id):
    from . import threads
    return threads.cur(ws_id)


def parse(value):
    """'short' or 'custom:<words>' -> (label, instruction) or None."""
    v = (value or "").strip()
    if v.startswith("custom:"):
        t = v[7:].strip()[:CUSTOM_MAX]
        return ("Custom", t) if t else None
    return STYLES.get(v)


def effective(ws_id):
    """-> (scope, label, instruction) — this chat's style, else the all-chats style, else None."""
    t = db.get_setting(_key(ws_id, _tid(ws_id)), "")
    if parse(t):
        return ("chat", *parse(t))
    g = db.get_setting("reply_style", "")
    if parse(g):
        return ("all", *parse(g))
    return None


def prompt_block(ws_id):
    try:
        e = effective(ws_id)
    except Exception:
        return ""
    if not e:
        return ""
    return (f"\nResponse style chosen by the owner ({e[1]}): {e[2]}\n"
            "Follow this for HOW you write (length, tone, depth). It never changes what you are allowed to do, safety, or the facts.\n")


def set_style(ws_id, value, here=False):
    if here:
        db.set_setting(_key(ws_id, _tid(ws_id)), value)
    else:
        db.set_setting("reply_style", value)


def state(ws_id):
    e = effective(ws_id)
    return {"scope": e[0] if e else "", "name": (db.get_setting(_key(ws_id, _tid(ws_id)), "") or db.get_setting("reply_style", "")) if e else "",
            "label": e[1] if e else "Normal", "list": [{"id": k, "label": v[0]} for k, v in STYLES.items()]}


def detect(text):
    m = RX.match(text or "")
    if not m:
        return None
    here, custom, word = bool(m.group(1)), (m.group(2) or "").strip(), (m.group(3) or "").lower()
    if custom:
        return ("style_set", "custom:" + custom, here)
    if not word:
        return ("style_show", "", here) if not here else None
    if word == "list":
        return ("style_list", "", here)
    if word in ("off", "normal", "default", "reset", "clear"):
        return ("style_set", "", here)
    if word in STYLES:
        return ("style_set", word, here)
    return None


def handle(ws_id, it, user=None):
    k = it[0]
    if k == "style_list":
        return "🎨 Style-gulo:\n" + "\n".join(f"• `style {k_}` — {v[0]}: {v[1][:90]}" for k_, v in STYLES.items()) + \
            "\n\nNijer moto: `style: choto line-e, Banglish-e`. Shudhu ei chat-e: `style here teacher`. Bondho: `style off`."
    if k == "style_show":
        e = effective(ws_id)
        return ("🎨 Ekhon style: " + (f"{e[1]} ({'ei chat-e' if e[0] == 'chat' else 'shob chat-e'}) — {e[2][:120]}" if e else "Normal (kono style set kora nai).")
                + "\n`style list` dekho.")
    here = bool(it[2]) if len(it) > 2 else False
    if not here:
        try:
            from . import profile
            if user and user != profile.owner():
                return "⛔ Shob chat-er style shudhu admin (Noman) bodlate pare. Ei chat-er jonno `style here …` bolo."
        except Exception:
            pass
    set_style(ws_id, it[1], here)
    where = "ei chat-e" if here else "shob chat-e"
    if not it[1]:
        return f"🎨 Style bondho ({where})."
    p = parse(it[1])
    return f"🎨 Style `{p[0]}` {where} — ekhon theke ei bhabe uttor dibo: {p[1][:140]}" if p else "Style bujhi ni. `style list` dekho."
