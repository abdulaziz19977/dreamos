"""Talk control — Noman decides when DreamOS speaks to him.

Three modes (setting `talk_mode`, saved on the PC so every screen — main page, phone page, hands-free — follows it):
  on     voice replies + Don's own hello / reminder voice            (default)
  text   NO voice at all. Replies are still written in the chat.     ("kotha bolo na", "voice off")
  quiet  NO voice and Don starts NO conversation by himself: no daily hello, no spoken reminders.
         He answers only when you write to him. Reminders still show silently as text. ("chup thako", "quiet mode")

Commands (instant, no AI call, work even with no AI connected):
  kotha bolo na / voice off / talk off / mute      -> text
  chup thako / quiet mode / disturb korba na       -> quiet
  kotha bolo / voice on / talk on / unmute         -> on
  talk status                                      -> which mode is on
"""
import re

from . import db

MODES = ("on", "text", "quiet")
LABEL = {"on": "🔊 Kotha bole shonabe", "text": "🔇 Shudhu lekha (kono awaz na)", "quiet": "🤫 Chup — awaz-o na, nijer theke kichu bolbe-o na"}

_TAIL = r"\s*[.!?।]*\s*$"
_HEAD = r"^\s*(?:(?:ok(?:ay)?|hey|hi|oi)\s*)?(?:don\s*[,:!\-]?\s*)?"
RX_STATUS = re.compile(_HEAD + r"(?:talk|voice|kotha bola?)\s+(?:status|mode)" + _TAIL, re.I)
RX_TEXT = re.compile(_HEAD + r"(?:(?:talk|voice|speak|awaz|sound)\s*(?:off|bondho|band)|mute|voice\s+mute|(?:kotha|kothha)\s+(?:bolo|bolba|bolbe|bolish|bolte)\s+na|"
                     r"(?:ar\s+)?(?:kotha\s+)?bolbe\s+na|(?:ami\s+)?(?:chai\s*na|chaina)\s+(?:tumi\s+)?kotha\s+bol(?:o|ba|be|uk)|text\s+only|shudhu\s+lekha)" + _TAIL, re.I)
RX_QUIET = re.compile(_HEAD + r"(?:(?:quiet|silent|shanto|dnd|do\s+not\s+disturb)(?:\s+mode)?(?:\s+on)?|chup(?:\s+thako|\s+kor|\s+koro)?|"
                      r"disturb\s+(?:korba|korbe|koro)\s+na|(?:kono\s+)?kotha\s+(?:bolo|bolba|bolbe)\s+na\s+(?:ar\s+)?(?:nijer\s+theke|nije)|nijer\s+theke\s+(?:kichu\s+)?bolba\s+na)" + _TAIL, re.I)
RX_ON = re.compile(_HEAD + r"(?:(?:talk|voice|speak|awaz|sound)\s*(?:on|chalu)|unmute|(?:quiet|silent)\s+(?:mode\s+)?off|(?:abar\s+)?kotha\s+bol(?:o|te\s+paro|ba)(?:\s+abar)?|"
                    r"voice-?e\s+bolo|(?:ar\s+)?bolo\s+abar)" + _TAIL, re.I)


def mode():
    m = db.get_setting("talk_mode", "on")
    return m if m in MODES else "on"


def set_mode(m):
    m = m if m in MODES else "on"
    db.set_setting("talk_mode", m)
    return m


def voice_allowed():
    return mode() == "on"


def proactive_allowed():
    """May Don start talking by himself (daily hello, spoken reminders)?"""
    return mode() != "quiet"


def detect(text):
    """-> ('talk', 'on'|'text'|'quiet'|'status') or None. Whole-line match only, so normal sentences never flip it."""
    t = (text or "").strip()
    if not t or len(t) > 70:
        return None
    if RX_STATUS.match(t):
        return ("talk", "status")
    if RX_QUIET.match(t):
        return ("talk", "quiet")
    if RX_TEXT.match(t):
        return ("talk", "text")
    if RX_ON.match(t):
        return ("talk", "on")
    return None


def handle(arg):
    """-> (reply_text, speak_text_or_None). Speaks only when the new mode is `on`."""
    if arg == "status":
        return f"Ekhon: {LABEL[mode()]}.\nBodlate: `kotha bolo na` (shudhu lekha) · `chup thako` (quiet) · `kotha bolo` (voice on). Ba upore toggle.", None
    m = set_mode(arg)
    if m == "on":
        return f"✅ {LABEL['on']}. Ekhon theke uttor bole-o shonabo.", "ঠিক আছে, এখন থেকে কথা বলব।"
    if m == "text":
        return f"✅ {LABEL['text']}. Ami lekhe uttor debo, awaz korbo na. Abar chalate `kotha bolo`.", None
    return f"✅ {LABEL['quiet']}. Tumi lekhle tobei uttor debo. Reminder shudhu lekha hishebe dekhabo. Abar chalate `kotha bolo`.", None


def strip_speak(extra):
    """Called for every reply the server builds: drop the voice text unless talking is on."""
    if "speak" in extra and not voice_allowed():
        extra["speak"] = None
    return extra


def view():
    return {"mode": mode(), "label": LABEL[mode()], "voice": voice_allowed(), "proactive": proactive_allowed()}
