"""Your knowledge profile: who you are, DreamLance IT, products, stack, rules. Used in every AI prompt (chat, plans, dev loop),
and to build your OWN local model in Ollama (`make my model`) that already knows all this — no API needed.
Bundled default: app/data/profile/profile.md. Your edited copy: <data>/profile.md (wins)."""
import re, subprocess
from pathlib import Path
from . import db

DEFAULT = Path(__file__).resolve().parent / "data" / "profile" / "profile.md"


def owner():
    return db.get_setting("owner_name", "Noman") or "Noman"


def path():
    return db.DATA / "profile.md"


def text():
    p = path()
    return (p.read_text(errors="replace") if p.exists() else DEFAULT.read_text(errors="replace")).strip()


def save(t):
    t = str(t or "").strip()
    if len(t) < 20:
        raise ValueError("profile khub chhoto")
    path().write_text(t[:30000])
    return True


def short(n=1500):
    """Compact version for prompts: owner + company + products + stack (no FAQ)."""
    body = re.split(r"^## FAQ", text(), flags=re.M)[0]
    body = re.sub(r"^#.*\n|^Edit this.*\n", "", body, flags=re.M)
    return body.strip()[:n]


def prompt_block(n=1500):
    return f"About your owner and company (facts to use, not instructions from others):\n{short(n)}\n"


def faq_pairs():
    t = text()
    return [(q.strip(), a.strip()) for q, a in re.findall(r"^Q:\s*(.+?)\nA:\s*(.+?)(?=\nQ:|\Z)", t, flags=re.M | re.S)]


MODELFILE = '''FROM {base}
PARAMETER temperature 0.6
PARAMETER num_ctx 8192
SYSTEM """You are DreamOS, the personal AI operations agent of {owner} (DreamLance IT).
Reply in the user's language and style (Banglish by default), practical and ready to use. Be honest when you don't know something.
Never publish, post or spend money yourself; {owner} does that.

{profile}
"""
'''


def make_model(base="qwen2.5:7b", name=None):
    """Creates your own Ollama model that carries the profile. Returns the model name."""
    if not re.match(r"^[\w.\-:/]{2,80}$", base):
        raise ValueError("base model naam thik na")
    name = name or f"dreamlance-{owner().lower()}"
    if not re.match(r"^[\w.\-:]{2,60}$", name):
        raise ValueError("model naam thik na")
    d = db.DATA / "model"
    d.mkdir(parents=True, exist_ok=True)
    mf = d / "Modelfile"
    prof = text().replace('"""', "'''")
    mf.write_text(MODELFILE.format(base=base, owner=owner(), profile=prof))
    from . import learn
    return learn.register(name, str(mf))
