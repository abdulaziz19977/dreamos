"""Permission engine. Every tool call that touches the computer, a logged-in browser, or an external account
goes through check()/grant(). Grants: once | session (12h) | always. Everything is audit-logged."""
import time, hashlib, re
from pathlib import Path
from . import db

SCOPES = {
    "browser.read":     {"label": "Browser dekhte (page poRa, screenshot)", "risk": "low"},
    "browser.interact": {"label": "Browser e click/type kora (tomar logged-in account e)", "risk": "med"},
    "files.read":       {"label": "Folder/file poRa", "risk": "med", "per_target": True},
    "files.write":      {"label": "File lekha/bodlano", "risk": "high", "per_target": True},
    "shell.run":        {"label": "Computer e command chalano", "risk": "high", "once_only": True},
    "api.call":         {"label": "Connected account/API theke data ana (ShopNow, etc.)", "risk": "low"},
    "api.write":        {"label": "Connected software e CHANGE korte (POST/PUT/DELETE — draft only, publish na)", "risk": "high", "per_target": False},
    "code.agent":       {"label": "Project folder e code likhte/bodlate (git snapshot shoho, deploy na)", "risk": "high", "per_target": True},
    "ai.generate":      {"label": "Image generate korte (cloud API credit khoroch hoy)", "risk": "med"},
    "plan.run":         {"label": "Ei PLAN e kaj shuru kora", "risk": "low", "once_only": True},
    "desktop.control":  {"label": "Tomar SCREEN dekhe mouse/keyboard chalano (screenshot AI te jay)", "risk": "high"},
    "deploy.staging":   {"label": "STAGING server e deploy (test site)", "risk": "high"},
    "deploy.production": {"label": "PRODUCTION (live site) e deploy", "risk": "high", "once_only": True},
    "message.send":     {"label": "CUSTOMER/CLIENT-KE message PATHANO (ei ekta message, tumi text dekhe approve korle)", "risk": "high", "once_only": True},
    "pc.open":          {"label": "Tomar computer-e Settings / app / folder / website kholbe (kichu bodlay na)", "risk": "low"},
    "agent.shell":      {"label": "Agent ei folder-e command chalate parbe (test, build, script — publish / push / delete na)", "risk": "high", "per_target": True},
    "agent.code":       {"label": "Agent ei folder-e NIJER lekha code (Python/Node) chalabe — code mode (test/build-er moto, publish/delete na)", "risk": "high", "per_target": True},
    "pc.fix":           {"label": "Tomar computer THIK korar kaj chalabe (temp muchha, DNS / network reset, virus scan, driver, sfc) — admin kaj hole Windows 'Yes' chaibe", "risk": "high", "per_target": True},
    "pc.install":       {"label": "Computer-e SOFTWARE install / uninstall / update (official source: winget / Microsoft Store / Flathub)", "risk": "high", "per_target": True},
    "wp.read":          {"label": "Tomar WordPress site theke tottho / post / plugin PORA (kichu bodlay na)", "risk": "low"},
    "wp.write":         {"label": "Tomar WordPress site-e DRAFT post banano / post bodlano (publish na)", "risk": "high", "per_target": True},
    "wp.publish":       {"label": "Tomar WordPress site-e post LIVE PUBLISH kora", "risk": "high", "once_only": True},
    "site.scan":        {"label": "Website-er server-e SSH diye malware SCAN (shudhu pore, kichu bodlay na)", "risk": "low"},
    "site.clean":       {"label": "Website-er server-e malware THIK kora (backup + quarantine, restore kora jay)", "risk": "high", "once_only": True},
    "system.import":   {"label": "Onno jayga theke (git URL / zip / folder) ekta SYSTEM DreamOS-er systems folder-e ana (clone/unzip — chalay na, hook/script run kore na)", "risk": "high", "per_target": False},
    "site.loadtest":   {"label": "NIJER website-e load test (onek visitor ek shathe — shudhu GET)", "risk": "high", "once_only": True},
    "db.query":        {"label": "Tomar system-er DATABASE theke PORA (shudhu SELECT, read-only session, sensitive column mask)", "risk": "med"},
    "mcp.server":      {"label": "MCP server JOG kora (local command hole seta ei PC-te chalabe)", "risk": "high", "once_only": True},
    "mcp.call":        {"label": "MCP server-er READ-ONLY tool chalano (server onujayi)", "risk": "med"},
    "mcp.write":       {"label": "MCP server-er tool chalano ja kichu BODLATE pare (proti bar argument dekhe approve)", "risk": "high", "once_only": True},
    "ads.draft":        {"label": "Meta e DRAFT/PAUSED ad banano (publish na)", "risk": "high"},
}
SESSION_SECS = 12 * 3600


def norm(t):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\sঀ-৿؀-ۿ]", " ", t.lower())).strip()


def phrase_hash(p):
    return hashlib.sha256(norm(p).encode()).hexdigest()


def phrase_ok(transcript):
    h = db.get_setting("voice_phrase_hash")
    return bool(h) and phrase_hash_in(h, transcript)


def phrase_hash_in(h, transcript):
    # we only stored a hash, so test every contiguous word window of the transcript
    words = norm(transcript).split()
    for i in range(len(words)):
        for j in range(i + 1, min(len(words), i + 8) + 1):
            if hashlib.sha256(" ".join(words[i:j]).encode()).hexdigest() == h:
                return True
    return False


def folder_for(path):
    p = Path(path).expanduser().resolve()
    return str(p if p.is_dir() else p.parent)


def _covers(target_grant, target):
    if not target_grant:
        return True
    try:
        Path(target).expanduser().resolve().relative_to(Path(target_grant).resolve())
        return True
    except Exception:
        return False


# scopes that NEVER auto-approve, whatever the policy — irreversible / external-effect / money
ALWAYS_ASK = {"deploy.production", "message.send", "site.clean", "wp.publish", "ads.draft", "mcp.write", "mcp.server", "site.loadtest"}


def policy(scope):
    return db.get_setting(f"policy_{scope}", "ask")


def set_policy(scope, mode):
    if scope not in SCOPES:
        return f"'{scope}' naame permission nei. `policy` diye list dekho."
    if scope in ALWAYS_ASK and mode == "auto":
        return f"'{scope}' kokhono auto kora jay na (eta irreversible / taka / publish / send). Eta sob shomoy tomar approval chaibe."
    db.set_setting(f"policy_{scope}", "auto" if mode == "auto" else "ask")
    return f"✅ '{scope}' ekhon theke {'nijei cholbe (auto)' if mode == 'auto' else 'protibar jiggesh korbe (ask)'}."


def policy_list():
    out = ["🔐 Approval policy (kon kaj nijei, kon kaj jiggesh kore):"]
    for sc, meta in SCOPES.items():
        pol = policy(sc)
        lock = " 🔒(always ask)" if sc in ALWAYS_ASK else ""
        out.append(f"{'🟢 auto' if (pol == 'auto' and sc not in ALWAYS_ASK) else '⚪ ask '} · {sc} — {meta['label'][:60]}{lock}")
    out.append("\nBodlate: `policy <scope> auto` ba `policy <scope> ask` (jemon `policy files.write auto`). Taka/publish/send/deploy-prod kokhono auto hobe na.")
    return "\n".join(out)


def check(scope, target=""):
    """Return grant row if allowed now (consuming 'once'), else None."""
    now = time.time()
    if scope in SCOPES and scope not in ALWAYS_ASK and policy(scope) == "auto":
        audit(0, "policy", scope, target, True, "auto by policy")
        return {"scope": scope, "level": "policy", "target": target}
    rows = db.q("SELECT * FROM grants WHERE scope=? AND (level='always' OR (level='session' AND expires>?) OR (level='once' AND used=0)) ORDER BY id DESC", (scope, now))
    for r in rows:
        if SCOPES[scope].get("per_target") and not _covers(r["target"], target):
            continue
        if not SCOPES[scope].get("per_target") and r["target"] and r["target"] != target:
            continue
        if r["level"] == "once":
            db.x("UPDATE grants SET used=1 WHERE id=?", (r["id"],))
        return r
    return None


def grant(scope, level, target=""):
    if SCOPES[scope].get("once_only"):
        level = "once"
    exp = time.time() + SESSION_SECS if level == "session" else 0
    return db.x("INSERT INTO grants(scope,level,target,expires,ts) VALUES(?,?,?,?,?)", (scope, level, target, exp, time.time()))


def decision_allowed(scope, level, via, transcript=""):
    """Voice rules: low/med risk + once/session can be approved by voice. High risk or 'always' by voice needs the secret phrase."""
    risk = SCOPES[scope]["risk"]
    if via != "voice":
        return True, ""
    if risk == "high" or level == "always":
        if phrase_ok(transcript):
            return True, ""
        return False, "Ei permission er jonno voice e tomar secret phrase bolte hobe, ba screen e tap koro."
    return True, ""


def audit(run_id, tool, scope, target, ok, detail=""):
    db.x("INSERT INTO audit(ts,run_id,tool,scope,target,ok,detail) VALUES(?,?,?,?,?,?,?)",
         (time.time(), run_id, tool, scope, str(target)[:300], 1 if ok else 0, str(detail)[:500]))


def revoke(gid):
    db.x("DELETE FROM grants WHERE id=?", (gid,))
