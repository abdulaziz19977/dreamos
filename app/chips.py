"""Quick-reply chips — 2-3 "next step" buttons under the answer of a finished job. NO extra AI call: plain rules per command.

The chips travel inside the message as a hidden marker  [[chips:Label|command;;Label|command]]  that the chat screen turns into buttons
(only under the newest answer) and strips from the text; a click simply sends the command like you typed it. Chips never run anything
by themselves — dangerous commands still ask their usual permission.
"""
import re

from . import db

MARK = re.compile(r"\s*\[\[chips:([^\]]*)\]\]")
SEP_CMD = re.compile(r"[|\]]|;;")


def _clean(s):
    return SEP_CMD.sub(" ", str(s)).strip()[:120]


def suggest(intent, status="done", result=""):
    """-> [(label, command)], at most 3."""
    k = intent[0] if intent else ""
    a = _clean(intent[1]) if len(intent) > 1 and isinstance(intent[1], str) else ""
    if status == "error":
        return [("🔁 Abar koro", "abar koro"), ("📋 Aj-er kaj", "worklog today")]
    r = str(result or "")
    out = []
    if k == "backup_make":
        out = [("✔ Verify", "backup verify"), ("🔍 Restore preview", "restore preview latest")]
        if not db.get_setting("backup_dir"):
            out.append(("📁 Second folder", "backup dir show"))
    elif k == "backup_list":
        out = [("✔ Verify latest", "backup verify"), ("🔍 Restore preview", "restore preview latest")]
    elif k == "backup_verify":
        out = [("🔍 Restore preview", "restore preview " + (a or "latest"))]
    elif k == "backup_preview" and "pai ni" not in r and "bhalo na" not in r.lower():
        out = [("♻️ Restore koro", "restore backup " + (a or "latest"))]
    elif k == "clientpdf":
        out = [("📊 Dashboard", "client dashboard " + a), ("🧾 Invoices", "invoices")]
    elif k == "clientdash":
        out = [("📄 PDF", "client pdf " + a), ("🧾 Invoices", "invoices")]
    elif k == "adwatch_watch":
        out = [("🚨 Check", "ads check"), ("📈 History", "ads history")]
    elif k == "adwatch_check":
        out = [("📈 History", "ads history"), ("📡 Abar tano", "ads watch")]
    elif k == "adwatch_history":
        out = [("🚨 Check", "ads check")]
    elif k == "update_check" and "update download" in r:
        out = [("⬇ Download", "update download")]
    elif k == "fleet_watch":
        out = [("🩺 Health", "fleet health"), ("🔄 Updates", "fleet updates"), ("🌐 Domains", "domains")]
    elif k == "fleet_health":
        out = [("⏰ Watch", "fleet watch"), ("🔄 Updates", "fleet updates")]
    elif k == "domain_list":
        out = [("🔎 Fleet watch", "fleet watch")]
    elif k == "leads_due":
        out = [("📋 Lead list", "leads")]
    elif k == "invoices":
        out = [("👥 Clients", "clients")]
    elif k == "clients":
        out = [("🧾 Invoices", "invoices")]
    return out[:3]


def marker(chips):
    chips = [(_clean(l), _clean(c)) for l, c in chips if l and c]
    return "\n[[chips:" + ";;".join(f"{l}|{c}" for l, c in chips) + "]]" if chips else ""


def parse(content):
    """-> (text without the marker, [(label, command)])"""
    m = MARK.search(content or "")
    if not m:
        return content or "", []
    items = []
    for part in m.group(1).split(";;"):
        if "|" in part:
            l, c = part.split("|", 1)
            items.append((l.strip(), c.strip()))
    return MARK.sub("", content), items


def strip(content):
    return MARK.sub("", content or "")
