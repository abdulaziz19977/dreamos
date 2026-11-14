"""How much DreamOS says, and when (Noman: "thik korle shudhu bolo thik korechi, dekhte bolo; problem hole shudhu joruri part").

Every finished job is shown as:
  1. ONE headline           ✅ done → "dekhe nao" · ⚠️ partly → the one thing that matters · ❌ failed → why + next step · ❓ needs you
  2. buttons                Dekho (Workspace preview), downloads
  3. [[details]] …          everything else, folded (chat "Details ▾"), complete in the Workspace
Voice reads only the headline. Setting reply_style = "full" shows everything like before.
Rule based (no AI call), so it is instant and free."""
import re

from . import db

KEEP_TOKENS = re.compile(r"\[\[(?:path|open|file|link):[^\]]+\]\]")
NOISE = re.compile(r"^\s*(\(.*token\)|Kholo:|Browser-e kholo:|Rollback:|\(Rollback|Puro report:|⬇ Puro folder|Aro kaj:|--- Changed files|📄 \d+ ta file)", re.I)
BAD = re.compile(r"^\s*(❌|⛔|⚠️|🔴)")
GOOD = re.compile(r"^\s*(✅|🧹|🛡.*clean|✓)")


def style():
    return db.get_setting("reply_style", "short")


def shape(text, kind=""):
    """-> text with a short head and the rest after [[details]] (unchanged if already shaped, short, or style=full)."""
    t = (text or "").strip()
    if not t or "[[details]]" in t or style() == "full":
        return t
    plain = KEEP_TOKENS.sub("", t)
    if len(plain) <= 260 and plain.count("\n") <= 3:
        return t
    lines = [ln.rstrip() for ln in t.splitlines()]
    body = [ln for ln in lines if ln.strip() and not NOISE.match(ln) and not KEEP_TOKENS.fullmatch(ln.strip())]
    first = next((ln.strip() for ln in body), "")
    bad = [ln.strip() for ln in body if BAD.match(ln)]
    head = first
    if bad and not BAD.match(first):                      # a problem is more important than the first line
        head = bad[0]
    if len(head) > 200:
        cut = head[:197].rsplit(" ", 1)[0]
        head = (cut if len(cut) > 120 else head[:197]) + "…"
    extra = ""
    if BAD.match(head):
        at = next((i for i, b in enumerate(body) if b.strip() == head or head.rstrip("…") in b), 0)
        nxt = next((ln.strip() for ln in body[at + 1:]
                    if ln.strip().startswith(("•", "-", "  •")) or ln.strip().lower().startswith(("thik korte", "ekhon", "fix:"))), "")
        if nxt:
            extra = "\n" + nxt.lstrip("•- ").strip()[:160]
    if not extra:                                         # the one next step, when the report gives one
        step = next((ln.strip() for ln in body if re.match(r"^\s*(Thik korte|Ekhon tumi|Install koro|Fix:)", ln.strip(), re.I)), "")
        if step:
            extra = "\n" + step[:170]
    toks = " ".join(dict.fromkeys(m.group(0) for m in KEEP_TOKENS.finditer(t)))[:600]
    return f"{head}{extra}" + (f"\n{toks}" if toks else "") + "\n[[details]]\n" + t


def short_part(text):
    """What is shown first / spoken."""
    return (text or "").split("[[details]]", 1)[0].strip()
