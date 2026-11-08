"""Publish / money gate. DreamOS does all the work, but the FINAL 'go live' or 'pay' click is always the human's.
Any click whose target text looks like publish / post / submit-for-real / pay / buy / boost / send / delete is NOT clicked by DreamOS:
the run pauses, tells you what to click, and continues after you press 'Ami click korechi'."""
import re

GO_LIVE = re.compile(
    r"\b(publish|re-?publish|update\s*(post|page)?|go\s*live|post\s*now|share\s*now|schedule|submit\s*(for\s*review|order)?|send|"
    r"pay|payment|checkout|place\s*order|buy|purchase|order\s*now|subscribe|upgrade|top\s*up|add\s*funds|boost|promote|"
    r"activate|enable\s*campaign|launch|confirm\s*(order|payment|purchase)|delete|remove\s*permanently|empty\s*trash|transfer|withdraw)\b"
    r"|প্রকাশ|পাবলিশ|পেমেন্ট|কিনুন|অর্ডার\s*করুন|বুস্ট|পাঠান|ডিলিট|نشر|ادفع|شراء", re.I)
SAFE = re.compile(r"\b(save\s*draft|draft|preview|cancel|close|back|next|continue editing)\b", re.I)


def is_go_live(*texts):
    t = " ".join(x for x in texts if x).strip()
    if not t:
        return False
    if SAFE.search(t) and not re.search(r"\b(pay|buy|delete|publish)\b", t, re.I):
        return False
    return bool(GO_LIVE.search(t))


def hold(ctx, label, where=""):
    """Pause the run until the human clicks the final button themselves."""
    msg = f"Ekhane final button ta TUMI click koro: '{label}'" + (f" ({where})" if where else "") + ". Ami publish/taka khoroch er click kori na. Click kore niche chapo."
    if hasattr(ctx, "wait_user"):
        ctx.wait_user(msg, "Ami click korechi")
        return f"HUMAN_CLICKED: user clicked '{label}' themselves (or skipped)."
    return f"GATED: '{label}' is a publish/pay action — the user must click it."
