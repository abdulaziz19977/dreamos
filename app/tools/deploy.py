"""SSH deploy: staging first, then production only after the SAME commit passed staging. Rollback on failed health check.
How it works (git based):
  1. local project: the commit to ship = HEAD of the target's local_path (working tree must be clean)
  2. `git push <remote> HEAD:<branch>` from the local project
  3. on the server over ssh: remember the current commit, `git fetch` + `git reset --hard <sha>`, run the target's post commands
  4. health check (HTTP 200 on health_url). Fail -> reset back to the previous commit + post commands again (database migrations are NOT undone)
Safety:
 - the commands come ONLY from the target config the admin saved (Control center / API) — the AI can never write a deploy command
 - the AI/planner cannot deploy; only an explicit `deploy <target>` from the user (or `ship` -> staging only)
 - 'deploy.staging' / 'deploy.production' permissions (production = once_only, asked every time)
 - the SSH private key stays a file on this PC; DreamOS only passes its path to ssh (BatchMode, no password prompts)"""
import json, re, shlex, subprocess, time
from pathlib import Path
import httpx
from .. import db

DDL = ["""CREATE TABLE IF NOT EXISTS deploy_targets(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, name TEXT UNIQUE, env TEXT, host TEXT, port INTEGER DEFAULT 22, user TEXT,
  key_path TEXT, remote_path TEXT, local_path TEXT, git_remote TEXT DEFAULT 'origin', branch TEXT DEFAULT 'main',
  post_cmd TEXT DEFAULT '', health_url TEXT DEFAULT '', pair TEXT DEFAULT '', ts REAL)""",
       """CREATE TABLE IF NOT EXISTS deploys(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, target TEXT, env TEXT, sha TEXT, prev_sha TEXT, status TEXT, log TEXT)"""]
RUN = subprocess.run          # tests swap this
NAME = re.compile(r"^[a-z0-9][a-z0-9_\-]{1,30}$")
HOST = re.compile(r"^[A-Za-z0-9.\-]{1,253}$")
USER = re.compile(r"^[a-z_][a-z0-9_\-]{0,31}$")
BRANCH = re.compile(r"^[A-Za-z0-9._/\-]{1,100}$")


def ensure():
    for d in DDL:
        db.x(d)


def save_target(ws_id, d):
    """Admin-only (API). Validates every field so nothing can be injected into the ssh command line."""
    ensure()
    name = str(d.get("name", "")).strip().lower()
    env = d.get("env", "staging")
    if not NAME.match(name):
        raise ValueError("naam: chhoto hater a-z, 0-9, - _ (2-31)")
    if env not in ("staging", "production"):
        raise ValueError("env: staging ba production")
    if not HOST.match(str(d.get("host", ""))) or not USER.match(str(d.get("user", ""))):
        raise ValueError("host/user thik na")
    if not BRANCH.match(str(d.get("branch") or "main")) or not BRANCH.match(str(d.get("git_remote") or "origin")):
        raise ValueError("branch/remote thik na")
    rp = str(d.get("remote_path", ""))
    if not rp.startswith("/") or re.search(r"[;&|`$<>\s]", rp):
        raise ValueError("remote_path: absolute path, space/special char chhaRa")
    key = Path(str(d.get("key_path", ""))).expanduser()
    if not key.is_file():
        raise ValueError(f"SSH key file pai nai: {key}")
    lp = Path(str(d.get("local_path", ""))).expanduser()
    if not (lp / ".git").exists():
        raise ValueError(f"local_path git repo na: {lp}")
    hu = str(d.get("health_url", ""))
    if hu and not re.match(r"^https?://", hu):
        raise ValueError("health_url http(s):// diye")
    pair = str(d.get("pair", "")).strip().lower()
    if env == "production" and not pair:
        raise ValueError("production target er jonno 'pair' e staging target er naam dao (age staging, tarpor production)")
    db.x("DELETE FROM deploy_targets WHERE name=?", (name,))
    db.x("INSERT INTO deploy_targets(ws_id,name,env,host,port,user,key_path,remote_path,local_path,git_remote,branch,post_cmd,health_url,pair,ts) "
         "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (ws_id, name, env, d["host"], int(d.get("port") or 22), d["user"], str(key), rp, str(lp), d.get("git_remote") or "origin",
          d.get("branch") or "main", str(d.get("post_cmd") or "")[:2000], hu, pair, time.time()))
    return name


def targets(ws_id=None):
    ensure()
    rows = db.q("SELECT * FROM deploy_targets" + (" WHERE ws_id IN (?,0)" if ws_id else "") + " ORDER BY env, name", (ws_id,) if ws_id else ())
    return [{k: r[k] for k in ("id", "name", "env", "host", "port", "user", "remote_path", "local_path", "branch", "post_cmd", "health_url", "pair")} for r in rows]


def delete_target(name):
    ensure()
    db.x("DELETE FROM deploy_targets WHERE name=?", (name,))


def _ssh(t, script, timeout=600):
    cmd = ["ssh", "-i", t["key_path"], "-p", str(t["port"]), "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
           "-o", "ConnectTimeout=20", f"{t['user']}@{t['host']}", "bash -lc " + shlex.quote(script)]
    r = RUN(cmd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, ((r.stdout or "") + (("\n" + r.stderr) if r.stderr else ""))[-4000:]


def _git(t, args):
    r = RUN(["git", "-C", t["local_path"]] + args, capture_output=True, text=True, timeout=300)
    return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()


def _health(url):
    if not url:
        return True, "health_url nai (check skip)"
    for _ in range(3):
        try:
            r = httpx.get(url, timeout=20, follow_redirects=True)
            if r.status_code == 200:
                return True, "HTTP 200"
            last = f"HTTP {r.status_code}"
        except Exception as e:
            last = f"{type(e).__name__}"
        time.sleep(2)
    return False, last


def _post(t):
    return f"cd {shlex.quote(t['remote_path'])} && {t['post_cmd']}" if t["post_cmd"].strip() else "true"


def deploy(ctx, name):
    ensure()
    t = db.q("SELECT * FROM deploy_targets WHERE name=?", (name.lower(),), one=True)
    if not t:
        return f"Deploy target '{name}' nai. Control center > Deploy e add koro (`deploy targets` dekho)."
    code, sha = _git(t, ["rev-parse", "HEAD"])
    if code or not re.match(r"^[0-9a-f]{40}$", sha):
        return f"Local git e problem: {sha[:300]}"
    _, dirty = _git(t, ["status", "--porcelain"])
    if dirty:
        return "Local project e commit na kora change ache. Age commit koro, tarpor deploy (ja test hoyeche shetai jabe)."
    if t["env"] == "production":
        ok = db.q("SELECT 1 FROM deploys WHERE target=? AND sha=? AND status='ok' AND ts>?", (t["pair"], sha, time.time() - 7 * 86400), one=True)
        if not ok:
            return (f"Production e jabe na: commit {sha[:8]} age staging '{t['pair']}' e shofol bhabe deploy hoyni (7 diner moddhe).\n"
                    f"Age `deploy {t['pair']}` chalao, site check koro, tarpor production.")
    scope = "deploy.production" if t["env"] == "production" else "deploy.staging"
    if not ctx.need(scope, t["name"], f"{t['env'].upper()} e deploy: {t['name']} ({t['user']}@{t['host']}:{t['remote_path']}) commit {sha[:8]}"):
        return "DENIED"
    from .. import secretscan
    leak = secretscan.guard(t["local_path"])             # never push a project that contains API keys / .env
    if leak:
        return leak
    log = []
    code, out = _git(t, ["push", t["git_remote"], f"HEAD:refs/heads/{t['branch']}"])
    log.append(f"$ git push -> {out[-300:]}")
    if code:
        return "git push fail:\n" + out[-800:]
    code, prev = _ssh(t, f"cd {shlex.quote(t['remote_path'])} && git rev-parse HEAD")
    prev = (prev.strip().splitlines() or [""])[-1]
    if code or not re.match(r"^[0-9a-f]{40}$", prev):
        return f"Server e git repo pai nai ba SSH fail:\n{prev[-600:]}"
    ctx.log(f"🚀 {t['name']}: {prev[:8]} -> {sha[:8]}")
    code, out = _ssh(t, f"cd {shlex.quote(t['remote_path'])} && git fetch {shlex.quote(t['git_remote'])} {shlex.quote(t['branch'])} && git reset --hard {sha} && {_post(t)}")
    log.append(out[-1500:])
    healthy, why = (False, "deploy command fail") if code else _health(t["health_url"])
    if healthy:
        db.x("INSERT INTO deploys(ts,target,env,sha,prev_sha,status,log) VALUES(?,?,?,?,?,?,?)", (time.time(), t["name"], t["env"], sha, prev, "ok", "\n".join(log)[-4000:]))
        nxt = "" if t["env"] == "production" else f"\nSite check koro. Thik thakle production e: `deploy <production-target>` (pair = {t['name']})."
        return f"✅ {t['env']} deploy shofol: {t['name']} @ {sha[:8]} ({why}){nxt}\nRollback lagle: `rollback {t['name']}`"
    ctx.log(f"↩️ {why} — rollback korchhi {prev[:8]}")
    _, rout = _ssh(t, f"cd {shlex.quote(t['remote_path'])} && git reset --hard {prev} && {_post(t)}")
    db.x("INSERT INTO deploys(ts,target,env,sha,prev_sha,status,log) VALUES(?,?,?,?,?,?,?)",
         (time.time(), t["name"], t["env"], sha, prev, "rolled_back", ("\n".join(log) + "\nROLLBACK:\n" + rout)[-4000:]))
    return (f"❌ Deploy fail ({why}). Ager commit {prev[:8]} e ferot gechi.\nDatabase migration hole sheta nijer haate check koro (auto undo hoy na).\n\nLog:\n{out[-1500:]}")


def rollback(ctx, name):
    ensure()
    t = db.q("SELECT * FROM deploy_targets WHERE name=?", (name.lower(),), one=True)
    last = db.q("SELECT * FROM deploys WHERE target=? AND status='ok' ORDER BY id DESC LIMIT 1", (name.lower(),), one=True)
    if not t or not last:
        return "Rollback korar moto shofol deploy pai nai."
    scope = "deploy.production" if t["env"] == "production" else "deploy.staging"
    if not ctx.need(scope, t["name"], f"ROLLBACK {t['name']}: {last['sha'][:8]} -> {last['prev_sha'][:8]}"):
        return "DENIED"
    code, out = _ssh(t, f"cd {shlex.quote(t['remote_path'])} && git reset --hard {last['prev_sha']} && {_post(t)}")
    db.x("INSERT INTO deploys(ts,target,env,sha,prev_sha,status,log) VALUES(?,?,?,?,?,?,?)",
         (time.time(), t["name"], t["env"], last["prev_sha"], last["sha"], "rollback" if not code else "rollback_fail", out[-4000:]))
    return (f"↩️ {t['name']} ekhon {last['prev_sha'][:8]} e." if not code else f"Rollback fail:\n{out[-1000:]}") + "\n(Database migration auto undo hoy na.)"


def listing(ws_id):
    ts = targets(ws_id)
    if not ts:
        return ("Kono deploy target nai. Control center > Deploy e add koro: naam, staging/production, host, user, SSH key file, server folder, "
                "local project folder, branch, post command (jemon: composer install --no-dev && php artisan migrate --force && php artisan optimize), health URL.")
    out = []
    for t in ts:
        last = db.q("SELECT status,sha,ts FROM deploys WHERE target=? ORDER BY id DESC LIMIT 1", (t["name"],), one=True)
        out.append(f"• {t['name']} [{t['env']}] {t['user']}@{t['host']}:{t['remote_path']} branch {t['branch']}"
                   + (f" (pair: {t['pair']})" if t["pair"] else "") + (f" — last: {last['status']} {last['sha'][:8]}" if last else ""))
    return "\n".join(out)
