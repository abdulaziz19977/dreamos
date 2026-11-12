"""Gopon data guard — DreamOS decides by itself what may leave the PC and to which AI.

Every AI call passes here (providers.call and the streaming chat). For each call:
  1. Secrets (API keys, passwords, tokens, private keys, card numbers, .env lines) are ALWAYS replaced by [SECRET-n]
     before any cloud AI sees them (put back into the answer on this PC, so rewritten code keeps your real values).
     Only the local AI (Ollama, on this PC) gets the real text.
  2. Personal details (customer phone, email, transaction id …) are masked for AIs that may keep / train on free-tier
     prompts, and put back in the answer, so the reply still reads normally.
  3. "Gopon" work — a project marked private, a message that starts with "gopon:" / "private:" / "confidential", or a
     customer list (3+ phones / emails) — never goes to those AIs at all. Only safe AIs get it:
     Claude / OpenAI API, Groq, Cloudflare Workers AI, your own slots you marked as trusted, Gemini if you said it is paid,
     and the local AI.
Turn off only on purpose: setting privacy_guard = 0."""
import re
from . import db, privacy

SECRET_RX = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\b(?:password|passwd|pwd|pass|secret|api[_ -]?key|access[_ -]?token|token|pin|otp)\s*[:=]\s*[^\s,;]{4,}"),
    re.compile(r"\b[A-Z][A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASSWORD|PASS|PWD)\s*=\s*[^\s]+"),
    privacy.PATTERNS[1][1],                                                       # sk-… / AIza… / gsk_… style keys
    re.compile(r"\b(?:ghp|github_pat|glpat|xox[abp]|ya29|EAA[A-Za-z0-9]{10})[-_A-Za-z0-9.]{12,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}\b"),  # JWT
]
CARD_RX = re.compile(r"\b(?:\d[ -]?){13,19}\b")
PRIVATE_RX = re.compile(r"^\s*(?:gopon|gopone|private|confidential|secret|গোপন)\b\s*[:\-—]?", re.I)
SAFE_PROVIDERS = {"claude", "openai", "local"}      # their APIs do not train on your prompts
NAMES = {"claude": "Claude", "openai": "OpenAI", "gemini": "Gemini (free)", "cloud": "free cloud AI", "local": "Local AI"}


class Blocked(RuntimeError):
    pass


def on():
    return db.get_setting("privacy_guard", "1") != "0"


def _luhn(num):
    d = [int(c) for c in num if c.isdigit()]
    if not 13 <= len(d) <= 19:
        return False
    s = 0
    for i, x in enumerate(reversed(d)):
        if i % 2:
            x *= 2
            x -= 9 if x > 9 else 0
        s += x
    return s % 10 == 0


def redact_secrets(text, mapping=None):
    """-> (text, n). Secrets become [SECRET-n]; the real value stays only in `mapping` on this PC and is put back into the
    answer (so code the AI rewrites keeps your real .env values, but the cloud AI never saw them)."""
    mapping = {} if mapping is None else mapping
    rev = {v: k for k, v in mapping.items()}
    n = [0]

    def sub(m):
        val = m.group(0)
        if val not in rev:
            ph = f"[SECRET-{sum(1 for k in mapping if k.startswith('[SECRET-')) + 1}]"
            mapping[ph], rev[val] = val, ph
        n[0] += 1
        return rev[val]
    t = str(text or "")
    for rx in SECRET_RX:
        t = rx.sub(sub, t)
    t = CARD_RX.sub(lambda m: sub(m) if _luhn(m.group(0)) else m.group(0), t)
    return t, n[0]


def ws_private(ws_id):
    return db.get_setting(f"ws_private_{ws_id}", "0") == "1"


def level(messages, ws_id=0):
    """normal | personal | private  (looks at what YOU send, not at DreamOS's own instructions)."""
    text = "\n".join(str(m.get("content") or "") for m in messages if m.get("role") == "user")
    if ws_private(ws_id) or PRIVATE_RX.search(text):
        return "private"
    _, mp = privacy.mask(text)
    people = sum(1 for k in mp if k.startswith(("[PHONE", "[EMAIL")))
    if people >= 3:
        return "private"                  # a customer list / database dump
    return "personal" if mp else "normal"


def slot_trusted(s):
    from . import cloudslots
    p = cloudslots.PRESETS.get(s.get("preset") or "", {})
    return bool(s.get("trusted")) or p.get("trains") is False or (s.get("name") == "main" and db.get_setting("cloud_main_trusted", "0") == "1")


def trusted(p, ws_id=0):
    if p in SAFE_PROVIDERS:
        return True
    if p == "gemini":
        return db.get_setting("gemini_paid", "0") == "1"
    if p == "cloud":
        from . import cloudslots
        ss = cloudslots.slots(ws_id)
        return bool(ss) and all(slot_trusted(s) for s in ss)
    return False


def can_take_private(p, ws_id=0):
    if trusted(p, ws_id):
        return True
    if p == "cloud":
        from . import cloudslots
        return any(slot_trusted(s) for s in cloudslots.slots(ws_id))
    return False


def prepare(p, system, messages, ws_id=0):
    """-> (system, messages, mapping, info) ready for provider p, or raises Blocked."""
    if not on() or p == "local":
        return system, messages, {}, {"level": "normal", "secrets": 0, "masked": 0}
    lv = level(messages, ws_id)
    if lv == "private" and not can_take_private(p, ws_id):
        raise Blocked(f"🔒 gopon kaj — {NAMES.get(p, p)}-e pathai ni")
    secrets = {}
    system, n_sec = redact_secrets(system, secrets)
    out = []
    for m in messages:
        c, k = redact_secrets(m.get("content") or "", secrets)
        n_sec += k
        out.append({**m, "content": c})
    mapping = {}
    if lv != "normal" and not trusted(p, ws_id):
        joined = "\x00".join([system] + [m["content"] for m in out])
        masked, mapping = privacy.mask(joined)
        parts = masked.split("\x00")
        system, out = parts[0], [{**m, "content": c} for m, c in zip(out, parts[1:])]
    n_masked = len(mapping)
    mapping.update(secrets)
    return system, out, mapping, {"level": lv, "secrets": len(secrets), "masked": n_masked}


def note(info):
    bits = []
    if info.get("secrets"):
        bits.append(f"{info['secrets']} ta secret (key/password) lukiye pathiyechi")
    if info.get("masked"):
        bits.append(f"{info['masked']} ta customer tottho lukiye pathiyechi")
    if info.get("level") == "private":
        bits.append("gopon kaj tai shudhu safe AI-te")
    return ("🔒 " + "; ".join(bits)) if bits else ""


def none_safe_message():
    return ("🔒 Ei kaj-e gopon tottho ache, tai Gemini free / free cloud-e pathai ni (oder free tier prompt rekhe dite ba training-e use korte pare).\n"
            "Safe AI connect koro: Control center → Cloud AI → Groq ba Cloudflare (free, train kore na), ba Local AI (Ollama). "
            "Gemini paid hole Settings → AI key-e 'Amar Gemini paid' tick dao.")


def unmask_stream(chunks, mapping):
    """Put customer details back into a streamed answer, even when a [PHONE-1] placeholder is split across chunks."""
    if not mapping:
        yield from chunks
        return
    buf = ""
    for c in chunks:
        buf += c
        cut = buf.rfind("[")
        if cut != -1 and "]" not in buf[cut:] and len(buf) - cut < 24:
            emit, buf = buf[:cut], buf[cut:]
        else:
            emit, buf = buf, ""
        if emit:
            yield privacy.unmask(emit, mapping)
    if buf:
        yield privacy.unmask(buf, mapping)
