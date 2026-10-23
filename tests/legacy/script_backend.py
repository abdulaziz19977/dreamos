import sys, time, json, threading, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi.testclient import TestClient
from app import main, perms, db, agent
from app.tools import woo
c = TestClient(main.app); H = {"x-token": main.TOKEN}
def post(p, b=None): return c.post(p, json=b or {}, headers=H).json()
def get(p): return c.get(p, headers=H).json()
ok = lambda n, cond: print(("PASS " if cond else "FAIL ") + n)

# 1 auth
ok("401 without token", c.get("/api/state").status_code == 401)
# 2 files flow: permission ask -> voice allow (low/med) -> result
r = post("/api/chat", {"ws": 1, "text": "downloads folder e ki ki ache dekho"})
rid = r["run_id"]; time.sleep(1)
st = get(f"/api/run/{rid}")
ok("run pauses for files.read permission", st["status"] == "needs_permission" and st["pending"]["scope"] == "files.read")
d = post(f"/api/run/{rid}/decide", {"allow": True, "level": "session", "via": "voice", "transcript": "haan allow"})
ok("voice allow ok for med-risk session", d["ok"])
time.sleep(1.5); st = get(f"/api/run/{rid}")
ok("run finished", st["status"] == "done")
# 3 session grant reused: second run needs no prompt
r = post("/api/chat", {"ws": 1, "text": "downloads folder e ki ki ache dekho"}); time.sleep(1.5)
ok("2nd run uses grant (no prompt)", get(f"/api/run/{r['run_id']}")["status"] == "done")
# 4 high-risk: shell by voice w/o phrase is rejected, with phrase accepted
ctx = agent.Run(1, "x"); res = {}
t = threading.Thread(target=lambda: res.setdefault("v", ctx.need("shell.run", "echo hi", "test"))); t.start(); time.sleep(.5)
d = post(f"/api/run/{ctx.id}/decide", {"allow": True, "level": "once", "via": "voice", "transcript": "yes allow"})
ok("shell via voice WITHOUT phrase rejected", d["ok"] is False)
post("/api/passphrase", {"phrase": "blue falcon seven"})
d = post(f"/api/run/{ctx.id}/decide", {"allow": True, "level": "once", "via": "voice", "transcript": "okay allow, blue falcon seven"})
ok("shell via voice WITH phrase accepted", d["ok"]); t.join(3); ok("need() returned True", res.get("v") is True)
ok("'once' grant consumed", perms.check("shell.run", "echo hi") is None)
# 5 always via voice needs phrase
ctx2 = agent.Run(1, "y"); t = threading.Thread(target=lambda: ctx2.need("browser.read", "u", "t")); t.start(); time.sleep(.4)
d = post(f"/api/run/{ctx2.id}/decide", {"allow": True, "level": "always", "via": "voice", "transcript": "allow always"})
ok("'always' by voice w/o phrase rejected", d["ok"] is False)
post(f"/api/run/{ctx2.id}/decide", {"allow": False}); t.join(3)
# 6 unattended run without grant is denied (never prompts)
u = agent.Run(1, "z", unattended=True); ok("unattended denied w/o grant", u.need("files.write", "/tmp/x", "t") is False)
# 7 file write makes backup + path sandbox by folder
perms.grant("files.write", "session", "/tmp/dos_t"); os.makedirs("/tmp/dos_t", exist_ok=True)
from app.tools import files
rr = agent.Run(1, "w"); files.files_write(rr, "/tmp/dos_t/a.txt", "1"); files.files_write(rr, "/tmp/dos_t/a.txt", "2")
ok("backup created on overwrite", os.path.exists("/tmp/dos_t/a.txt.dreamos.bak"))
ok("write outside granted folder not auto-allowed", perms.check("files.write", "/etc/passwd") is None)
# 8 woo report with mocked HTTP
db.set_setting("woo_url", "https://x.test"); db.set_setting("woo_key", "ck"); db.set_setting("woo_secret", "cs"); perms.grant("api.call", "always")
sample = [{"status": "completed", "total": "1200", "line_items": [{"name": "Shoe", "quantity": 2}]}, {"status": "cancelled", "total": "500", "line_items": []}]
woo._orders = lambda w, a, b: sample
rep = woo.report(agent.Run(1, "r")); ok("woo report numbers", "Order: 2" in rep and "1,200" in rep); print(rep)
# 9 repeat suggestion + workflow due logic
for _ in range(3): last = post("/api/chat", {"ws": 2, "text": "shopnow bd te aj koita sell"})
ok("repeat suggests workflow", last.get("suggest_workflow") is True)
import datetime as dtm
w = {"schedule": "daily 00:01", "last_run": 0}; ok("daily schedule due", agent._due(w, dtm.datetime.now(agent.BD)))
ok("every 5 min due", agent._due({"schedule": "every 5 min", "last_run": 0}, None))
# 10 login handoff
c3 = agent.Run(1, "l"); t = threading.Thread(target=lambda: c3.wait_login("login")); t.start(); time.sleep(.3)
ok("status needs_login", c3.status == "needs_login"); post(f"/api/run/{c3.id}/ready"); t.join(3); ok("resumes after ready", c3.status == "running")
print("control:", list(get("/api/control").keys()))
