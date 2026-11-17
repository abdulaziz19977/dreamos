"""Spelling-mistake tolerance for commands. Banglish is typed fast with typos, so when a message does not match any command,
we try fixing the leading command words (close spelling) and see if THAT matches a command. It only ever takes effect when the
correction produces a real command — otherwise the normal AI understanding handles the message. It never changes free-form text."""
import difflib
import re

# canonical command words DreamOS knows (lead tokens of its commands)
VOCAB = sorted(set("""
pc computer check doctor scan fix health watch undo crash bsod speedtest hardware deepsec virus drivers network disk sound printer
install uninstall software update upgrade apps backup restore setup
self audit problem khojo system trace replay runs plugins agent
bujhao bujhiye explain understand
seo marketing social code coder coding bugfix debug security uiux design team pipeline lead build super
siteguard deploy rollback verify sitecheck guideline routine help apps profile improve
task kaj cowork korte
""".split()))

# frequent exact typo fixes (where close-match is risky or ambiguous)
FIX = {
    "chek": "check", "cheak": "check", "cheack": "check", "chk": "check",
    "adit": "audit", "aduit": "audit", "audut": "audit",
    "instal": "install", "intall": "install", "innstall": "install",
    "secrity": "security", "securty": "security", "securit": "security",
    "markting": "marketing", "marketting": "marketing",
    "bugfx": "bugfix", "debg": "debug",
    "piplin": "pipeline", "pipline": "pipeline",
    "compuetr": "computer", "computr": "computer", "kompiuter": "computer",
    "problm": "problem", "problym": "problem", "porblem": "problem",
    "undrstand": "understand", "undarstand": "understand",
    "bujao": "bujhao", "bujhaw": "bujhao", "bujiye": "bujhiye",
    "traice": "trace", "trase": "trace", "replya": "replay",
    "healt": "health", "helth": "health",
    "softwre": "software", "softwar": "software",
    "updat": "update", "upgarde": "upgrade",
}


def _fix_word(w):
    low = w.lower()
    if low in VOCAB or len(low) < 3:
        return w
    if low in FIX:
        return FIX[low]
    m = difflib.get_close_matches(low, VOCAB, n=1, cutoff=0.82)
    return m[0] if m else w


def correct(text):
    """Return text with the first few command-looking words spelling-corrected. Punctuation and the rest are kept."""
    t = (text or "")
    # work on the part before the first ':' (the command head) plus the first ~4 tokens
    head, sep, tail = t.partition(":")
    toks = re.findall(r"\S+|\s+", head)
    out, fixed = [], 0
    for tok in toks:
        if tok.strip() and fixed < 5 and re.fullmatch(r"[A-Za-z]+", tok):
            nw = _fix_word(tok)
            out.append(nw)
            fixed += 1
        else:
            out.append(tok)
    return "".join(out) + sep + tail


def resolve(text, detect):
    """-> (intent, corrected_text) using `detect`. Returns a corrected intent ONLY if the typo-fixed text matches a command and
    the original did not. Otherwise (None, text)."""
    if detect(text):
        return None, text                      # original already matched — nothing to fix
    c = correct(text)
    if c != text:
        it = detect(c)
        if it:
            return it, c
    return None, text
