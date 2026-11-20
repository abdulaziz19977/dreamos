"""Follow-up fixes on the project DreamOS just built — done for real, then checked in a browser, then reported honestly.

"fix koro", "thik hoy nai", "button-er niche code dekha jacche" (+ screenshot) right after a build used to get a chat reply that only
CLAIMED a fix and suggested `build: …` (which would make a new project). Now:
  1. DreamOS remembers the last project it built / changed in this workspace (folder + kind).
  2. A fix request about it starts a real run: Site Kit site → re-render + AI spec edit; other code → code agent with the problem.
     A screenshot is described by the vision AI first, so the fix knows exactly what is wrong.
  3. After the change DreamOS opens the page itself (static check + browser + vision) and says what it SAW — fixed or not."""
import json
import re
import time
from pathlib import Path

from . import db

FIX_RX = re.compile(r"\b(fix|fixed|thik|thiik|update|bodla|bodlao|change|kro|koro|korо|hoi\s?nai|hoy\s?ni|hoyni|hoini|hoi\s?ne|hoy\s?na|"
                    r"akono|ekhono|ekhon[oо]|problem|bug|bhul|vul|kaj kore na|dekha\s?ja(?:cche|sse|y)|dekhacche|dekhasse|ashe na|ase na|nai|"
                    r"jog\s?koro|add\s?(?:koro|kro|kore dao)|bosao|lagao|sorao|muchho|baro\s?koro|boro\s?koro|choto\s?koro|rong|replace)\b", re.I)
ABOUT_RX = re.compile(r"\b(site|website|page|button|section|hero|menu|code|design|layout|color|colour|text|lekha|image|chobi|logo|footer|header|"
                      r"form|eita|oita|eta|ota|ei ta|oi ta|portfolio|feature|card|mobile|font|spacing)\b", re.I)
REF_RX = re.compile(r"\b(jeita|jeta|je ta|oita|oitai|shesh|last|tomar|tmi|tumi)\b.{0,25}\b(baniye\w*|banai\w*|banale|banali|baniyecho|baniyeso|built|made)\b", re.I)
NOT_FIX = re.compile(r"^\s*(ami|amar)\s+(thik|valo|bhalo)|^\s*(kemon|how are)|^\s*(ok|thanks|dhonnobad|thank you)\s*$", re.I)


def remember(ws_id, folder, kind="website", what=""):
    db.set_setting(f"last_project_{ws_id}", json.dumps({"path": str(folder), "kind": kind, "what": what[:200], "ts": int(time.time())}))


def last(ws_id, max_age=3 * 86400):
    try:
        d = json.loads(db.get_setting(f"last_project_{ws_id}") or "{}")
    except Exception:
        d = {}
    if d.get("path") and time.time() - d.get("ts", 0) <= max_age and Path(d["path"]).is_dir():
        return d
    return discover(ws_id, max_age * 3)


def discover(ws_id, max_age=9 * 86400):
    """Not remembered (built before DreamOS kept track, or after a restart): find it from the last build run, else the newest
    DreamOS project folder in this workspace's folder."""
    since = time.time() - max_age
    for r in db.q("SELECT result, ts FROM runs WHERE ws_id=? AND ts>? AND result LIKE '%project: %' ORDER BY ts DESC LIMIT 20", (ws_id, since)):
        m = re.search(r"🏗 ([\w-]+) project: (.+)", r["result"] or "")
        if m and Path(m.group(2).strip()).is_dir():
            return {"path": m.group(2).strip(), "kind": m.group(1), "what": "", "ts": int(r["ts"])}
    ws = db.q("SELECT folder FROM workspaces WHERE id=?", (ws_id,), one=True)
    root = Path(ws["folder"]).expanduser() if ws and ws.get("folder") else None
    if root and root.is_dir():
        cands = []
        for p in list(root.glob("*/docs/brief.md")) + list(root.glob("*/*/docs/brief.md")):
            if p.stat().st_mtime > since:
                cands.append((p.stat().st_mtime, p.parent.parent))
        if cands:
            mt, proj = max(cands)
            return {"path": str(proj), "kind": "website" if (proj / "index.html").is_file() else "app", "what": "", "ts": int(mt)}
    return None


def recent_complaints(ws_id, n=6):
    """What the user said about the problem in the last messages (so 'jeita bolechi oita fix koro' carries the real complaint)."""
    from . import threads
    rows = db.q("SELECT content FROM messages WHERE ws_id=? AND COALESCE(thread,0)=? AND role='user' ORDER BY id DESC LIMIT ?", (ws_id, threads.cur(ws_id), n))
    out = [r["content"][:300] for r in rows if r["content"] and len(r["content"]) > 6]
    return list(reversed(out))


def detect(text, ws_id, has_image=False):
    """-> ("fix_last", folder, text) when this message asks to fix / change the project DreamOS just worked on."""
    t = (text or "").strip()
    if not t or NOT_FIX.search(t) or t.startswith(("build", "code ", "site ", "ship ", "deploy", "verify ", "siteguard")):
        return None
    from . import pcdoctor
    if pcdoctor.PC_RX.search(t) and not REF_RX.search(t):     # "awaz ashe na", "virus ache" = the computer, not the website
        return None
    t = re.sub(r"^\s*fix\s+koro\s*:\s*", "fix koro: ", t, flags=re.I)
    lp = last(ws_id)
    if not lp or not (FIX_RX.search(t) or REF_RX.search(t)):
        return None
    if not (has_image or ABOUT_RX.search(t) or REF_RX.search(t) or len(t) < 40):
        return None
    return ("fix_last", lp["path"], t)


def chat_rule(ws_id):
    """Added to every chat prompt: a chat reply cannot touch files, so it must never say it did."""
    lp = last(ws_id)
    where = f" The project DreamOS last built/changed is: {lp['path']} ({lp['kind']})." if lp else ""
    return ("\nHONESTY RULE: in this chat reply you can NOT edit files, run code, open a browser or deploy. Never say you fixed, updated, changed, "
            "checked or opened anything — and never say DreamOS CAN'T do it: DreamOS can open Settings / apps / folders on this PC, browse websites "
            "and compare prices with `kaj: <request>`. If the user wants a change in a project, say DreamOS will do it for real and give the exact command: "
            "`fix koro: <what is wrong>` for the last project, `site update <folder>: <change>` for a Site Kit site, or `code <folder>: <change>`. "
            "Never suggest `build:` to fix an existing project (build makes a NEW project)." + where + "\n")


def _describe_images(ws_id, imgs, llm):
    if not imgs:
        return ""
    sys_ = ("You look at a screenshot of a website the user says is broken. Describe precisely what is wrong and where (section, element, the "
            "exact wrong text you see), in 1-4 short English sentences. No advice.")
    try:
        return (llm(ws_id, sys_, "What is wrong in this screenshot?", "vision", images=imgs) or "").strip()[:800]
    except Exception:
        return ""


def fix(ctx, folder, text, llm=None, imgs=None):
    from .tools import sitecheck
    if llm is None:
        from . import agent
        llm = agent.llm
    t = Path(folder)
    if hasattr(ctx, "event"):
        ctx.event("project", path=str(t))
    seen = _describe_images(getattr(ctx, "ws_id", 0), imgs, llm)
    if seen:
        ctx.log("👁 Screenshot dekhe bujhlam: " + seen[:160])
    before, _ = sitecheck.static_check(str(t)) if any(t.glob("*.html")) else ([], 0)
    said = [c for c in recent_complaints(getattr(ctx, "ws_id", 0)) if c.strip() != text.strip()]
    problem = text + ("\nEarlier the owner said about this problem:\n- " + "\n- ".join(said[-5:]) if said else "") + (f"\nWhat the screenshot shows: {seen}" if seen else "") + (
        "\nAutomatic page check found: " + "; ".join(before[:6]) if before else "")
    from . import agentcore
    if agentcore.native_ready(getattr(ctx, "ws_id", 0)):
        kit = (t / "docs" / "site.json").is_file()
        res = agentcore.run(ctx, "FIX REQUEST from the owner — the page is in front of him and it is wrong. Find the real cause, fix it, then "
                                 "look at the page yourself (desktop + mobile) and confirm.\n" + problem
                                 + ("\nThis site was made with the DreamOS Site Kit (docs/site.json + assets/css/style.css design system). For content / "
                                    "design changes prefer the dreamos tool: `site update " + str(t) + ": <change>` (it re-renders cleanly); edit files "
                                    "directly only for what the kit cannot do." if kit else ""), str(t), mode="fix")
    elif (t / "docs" / "site.json").is_file():
        from . import sitebuilder
        ctx.log("🔧 Site Kit site — design system diye abar render + tomar kotha moto bodlachhi")
        res = sitebuilder.update(ctx, str(t), problem + "\nKeep everything else the same. Every list item must be plain text, never an object or code.", llm)
    else:
        from .tools import ship
        ctx.log("🔧 Code agent diye thik korchhi")
        res = ship.ship(ctx, str(t), "FIX REQUEST from the owner (the site/app is live in front of him and still wrong). Find the real cause in the "
                                     "code, fix it, and make sure the page shows no raw code / objects / template text:\n" + problem)
    if res == "DENIED":
        return res
    remember(getattr(ctx, "ws_id", 0), t, "website" if any(t.glob("*.html")) else "app", text)
    # look at it again, for real
    after, n = sitecheck.static_check(str(t)) if any(t.glob("*.html")) else ([], 0)
    eyes = ""
    try:
        from . import sitebuilder
        rv, shots = sitebuilder.review(t, llm, getattr(ctx, "ws_id", 0))
        sc, issues = (rv.get("score"), rv.get("issues") or []) if isinstance(rv, dict) else (None, [])
        if shots and sc is None:
            sc = "?"
        if sc is not None:
            eyes = f"\n👁 Browser-e khule dekhlam (desktop + mobile): {sc}/10" + ("" if not issues else " — " + "; ".join(str(i) for i in issues[:3]))
        else:
            eyes = "\n(Browser screenshot nite parlam na — Chromium / Edge pai ni)"
    except Exception as ex:
        eyes = f"\n(Browser check hoy ni: {str(ex)[:100]})"
    raw_left = [i for i in after if "code / object" in i]
    agent_head = res.split("[[details]]", 1)[0].strip().splitlines()[0] if res.strip() else ""
    detail = res.split("[[details]]", 1)[1].strip() if "[[details]]" in res else res
    if raw_left:
        head = "❌ Ekhono thik hoy ni — page-e ekhono code dekhachhe (ami nije check korechi)."
    elif agent_head.startswith("❌"):
        head = agent_head                          # the agent could not finish: say so, never "thik korechi"
    elif agent_head.startswith("⚠️") or after:
        head = agent_head if agent_head.startswith("⚠️") else f"⚠️ Bodlechi, kintu ekta jinish baki: {after[0][:140]}"
    else:
        head = "✅ Thik korechi — ekbar dekhe nao."
    lines = [head, f"[[open:{t}]]", "[[details]]"] + [f"• {i}" for i in after[:6]] + [eyes.strip(), "", detail[-3000:]]
    return "\n".join(x for x in lines if x is not None)
