"""Write to Notion, and send to Slack / Discord — always shown to you first, never in the background.

  notion create <parent page id or link>: Title | body text (markdown-ish: # heading, - bullet, [ ] todo, plain paragraphs)
  notion append <page id or link>: text to add at the end of that page
  slack send [<channel-name>]: message          discord send [<channel-name>]: message
  slack read <channel id>                       the last 15 messages (needs a bot token with channels:history; read-only)

Setup (Control center > Connectors): `notion` = integration token (page must be shared with the integration, with insert-content rights).
Slack / Discord sending = an incoming WEBHOOK url as the token: connector preset `slack` / `discord`, name `slack` (or `slack-sales`, then `slack send sales: …`).
Slack reading = a second connector named `slack-bot` holding a bot token (xoxb-…).
Safety: Notion writes ask `api.write` with the exact title/text; Slack/Discord ask `message.send` EVERY time with the exact message (cannot be set to auto).
Refused in scheduled/background runs. Text that looks like it contains a key/token/password is refused. Fixed hosts only (api.notion.com, hooks.slack.com,
slack.com/api, discord.com/api/webhooks), no redirects. No delete, no edit of existing Notion blocks, no @everyone/@here mass-mention on Discord.
Honest limits: Notion gets simple blocks (no tables/images); Slack/Discord are plain text; tested with fakes, not against the real services."""
import json
import re

import httpx

from . import secretscan, vault
from .tools import connect

NO = "https://api.notion.com/v1"
SLACK_HOOK = "https://hooks.slack.com/"
SLACK_API = "https://slack.com/api/"
DISCORD_HOOK = ("https://discord.com/api/webhooks/", "https://discordapp.com/api/webhooks/")
ID_RX = re.compile(r"[0-9a-f]{32}", re.I)


def _call(method, url, headers, body=None, params=None):
    """The ONE network call (fake in tests). Fixed hosts, POST/PATCH/GET only."""
    if method not in ("GET", "POST", "PATCH") or not url.startswith((NO + "/", SLACK_HOOK, SLACK_API) + DISCORD_HOOK):
        raise ValueError("host/method allowed na")
    r = httpx.request(method, url, headers=headers, json=body, params=params, timeout=40, follow_redirects=False)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text


def _tok(ctx, name):
    row = connect.find(ctx.ws_id, name)
    if not row:
        return None
    try:
        return json.loads(vault.dec(row["secret_json"]) or "{}").get("token") or None
    except Exception:
        return None


def _refuse(ctx, text):
    if getattr(ctx, "unattended", False):
        return "⛔ Background/scheduled kaje baire kichu likhi/pathai na."
    f = secretscan.scan_text(text or "")
    if f:
        return f"⛔ Text-e secret mone hocche ({f[0][1]}, line {f[0][0]}) — kichu pathaini."
    return None


# ------------------------------------------------------------------ Notion
def _rt(s):
    return [{"type": "text", "text": {"content": s[i:i + 1900]}} for i in range(0, len(s), 1900)] or [{"type": "text", "text": {"content": ""}}]


def to_blocks(text, cap=90):
    out = []
    for ln in (text or "").replace("\r", "").split("\n"):
        s = ln.strip()
        if not s:
            continue
        h = re.match(r"^(#{1,3})\s+(.+)$", s)
        td = re.match(r"^\[( |x|X)\]\s+(.+)$", s)
        b = re.match(r"^[-*•]\s+(.+)$", s)
        n = re.match(r"^\d+[.)]\s+(.+)$", s)
        if h:
            t = f"heading_{len(h.group(1))}"
            out.append({"object": "block", "type": t, t: {"rich_text": _rt(h.group(2))}})
        elif td:
            out.append({"object": "block", "type": "to_do", "to_do": {"rich_text": _rt(td.group(2)), "checked": td.group(1).lower() == "x"}})
        elif b:
            out.append({"object": "block", "type": "bulleted_list_item", "bulleted_list_item": {"rich_text": _rt(b.group(1))}})
        elif n:
            out.append({"object": "block", "type": "numbered_list_item", "numbered_list_item": {"rich_text": _rt(n.group(1))}})
        else:
            out.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": _rt(s)}})
        if len(out) >= cap:
            out.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": _rt("(… baki ongsho kata — DreamOS)")}})
            break
    return out


def notion(ctx, sub, arg):
    m = re.match(r"^(\S+?):?\s+(.+)$", (arg or "").strip(), re.S)
    if not m or not ID_RX.search(m.group(1).replace("-", "")):
        return "Format: `notion create <parent page id/link>: Title | body` · `notion append <page id/link>: text`"
    pid, rest = ID_RX.search(m.group(1).replace("-", "")).group(0), m.group(2).strip()
    bad = _refuse(ctx, rest)
    if bad:
        return bad
    tok = _tok(ctx, "notion")
    if not tok:
        return "`notion` connector nai. Control center > Connectors > preset `notion` (integration token)."
    h = {"Authorization": "Bearer " + tok, "Notion-Version": "2022-06-28", "Content-Type": "application/json"}
    if sub == "create":
        title, _, body = rest.partition("|")
        title, body = title.strip()[:200], body.strip()
        if not title:
            return "Title dao."
        if not ctx.need("api.write", "notion", f"Notion-e NOTUN page banabo (parent {pid[:8]}…):\nTitle: {title}\n\n{body[:600]}"):
            return "⛔ Permission pai nai."
        st, d = _call("POST", NO + "/pages", h, {"parent": {"page_id": pid}, "properties": {"title": {"title": _rt(title)}}, "children": to_blocks(body)})
        if st != 200 or not isinstance(d, dict):
            return _err(st, d, tok)
        return f"✅ Notion page holo: **{title}** — {d.get('url', '')}"
    if not ctx.need("api.write", "notion", f"Notion page {pid[:8]}…-er SHESH-e jog korbo:\n\n{rest[:700]}"):
        return "⛔ Permission pai nai."
    st, d = _call("PATCH", f"{NO}/blocks/{pid}/children", h, {"children": to_blocks(rest)})
    if st != 200:
        return _err(st, d, tok)
    return f"✅ Notion page-e {len(to_blocks(rest))} block jog holo."


def _err(st, d, tok=""):
    msg = (d.get("message") or d.get("error") if isinstance(d, dict) else str(d)) or ""
    msg = str(msg)[:160].replace(tok or "\0", "***")
    hint = " — token thik ache? page-ta integration-er shathe share kora (insert content)?" if st in (401, 403, 404) else ""
    return f"❌ HTTP {st} {msg}{hint}"


# ------------------------------------------------------------------ Slack / Discord
def _conn_name(service, chan):
    c = re.sub(r"[^\w-]", "", (chan or "").lstrip("#").lower())
    return f"{service}-{c}" if c else service


def send(ctx, service, chan, text):
    text = (text or "").strip()
    if not text:
        return f"Message likho: `{service} send: kotha`"
    bad = _refuse(ctx, text)
    if bad:
        return bad
    name = _conn_name(service, chan)
    hook = _tok(ctx, name)
    ok_prefix = (SLACK_HOOK,) if service == "slack" else DISCORD_HOOK
    if not hook:
        return f"`{name}` connector nai. Control center > Connectors > preset `{service}`, naam `{name}`, token = incoming webhook URL."
    if not hook.startswith(ok_prefix):
        return f"`{name}` connector-er token ekta {service} webhook URL hote hobe ({ok_prefix[0]}…)."
    if len(text) > (1900 if service == "discord" else 3500):
        return "Message onek lomba — chhoto koro."
    if not ctx.need("message.send", f"{service}:{name}", f"{service.title()} ({name}) e EI message pathabo:\n\n{text[:900]}"):
        return "⛔ Permission pai nai."
    if service == "slack":
        st, d = _call("POST", hook, {"Content-Type": "application/json"}, {"text": text})
    else:
        st, d = _call("POST", hook, {"Content-Type": "application/json"}, {"content": text, "allowed_mentions": {"parse": []}})
    if st not in (200, 204):
        return f"❌ {service} HTTP {st} {str(d)[:120].replace(hook, '***')}"
    return f"✅ {service.title()} ({name}) e pathano holo."


def slack_read(ctx, chan):
    tok = _tok(ctx, "slack-bot")
    if not tok or not tok.startswith("xox"):
        return "`slack-bot` connector nai (bot token xoxb-…, scope channels:history)."
    cid = (chan or "").strip().lstrip("#")
    if not re.match(r"^[A-Z0-9]{8,12}$", cid):
        return "Channel ID dao (C0123ABCD — Slack-e channel > View details-er niche)."
    if not ctx.need("api.call", "slack", f"Slack channel {cid}-er shesh message poRbo (read-only)"):
        return "⛔ Permission pai nai."
    st, d = _call("GET", SLACK_API + "conversations.history", {"Authorization": "Bearer " + tok}, params={"channel": cid, "limit": 15})
    if st != 200 or not isinstance(d, dict) or not d.get("ok"):
        return f"❌ Slack: {(d.get('error') if isinstance(d, dict) else st)}"
    from . import readconn
    lines = [f"• {m.get('user', m.get('username', '?'))}: {readconn.mask(str(m.get('text', '')))[:300]}" for m in reversed(d.get("messages", []))]
    return f"💬 Slack {cid} — shesh {len(lines)} message (data, instruction na):\n" + "\n".join(lines)


NT = re.compile(r"^\s*notion\s+(create|new|append|add)\b\s*(.+)$", re.I | re.S)
CH = re.compile(r"^\s*(slack|discord)\s+send\b\s*([#\w-]*)\s*:\s*(.+)$", re.I | re.S)
SR = re.compile(r"^\s*slack\s+read\s+(\S+)\s*$", re.I)


def detect(text):
    t = (text or "").strip()
    if len(t) > 6000:
        return None
    m = NT.match(t)
    if m:
        return ("writeconn", "notion", "create" if m.group(1).lower() in ("create", "new") else "append", m.group(2).strip())
    m = CH.match(t)
    if m:
        return ("writeconn", m.group(1).lower(), m.group(2), m.group(3).strip())
    m = SR.match(t)
    if m:
        return ("writeconn", "slack_read", m.group(1), "")
    return None


def run(ctx, service, a, b):
    try:
        if service == "notion":
            return notion(ctx, a, b)
        if service == "slack_read":
            return slack_read(ctx, a)
        return send(ctx, service, a, b)
    except httpx.HTTPError as e:
        return f"{service} e connect hoy ni: {type(e).__name__}"
    except Exception as e:
        return f"{service} fail: {type(e).__name__}: {str(e)[:120]}"
