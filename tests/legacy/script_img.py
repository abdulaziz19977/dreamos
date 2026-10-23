import sys, os, base64, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi.testclient import TestClient
from app import main, db, perms, agent
from app.tools import image
import httpx
ok = lambda n, c: print(("PASS " if c else "FAIL ") + n)
c = TestClient(main.app); H = {"x-token": main.TOKEN}
# lockout
codes = [c.get("/api/state", headers={"x-token": "bad"}).status_code for _ in range(12)]
ok("10 bad tokens -> 429 lockout", codes[:10] == [401] * 10 and codes[10] == 429)
ok("lockout also blocks right token", c.get("/api/state", headers=H).status_code == 429)
main.FAILS.clear(); ok("good token works after reset", c.get("/api/state", headers=H).status_code == 200)
# image: no key
ok("no key message", "API key lagbe" in image.generate(agent.Run(1, "i"), "x"))
# image: openai mock + permission gate
db.set_setting("key_openai", "fake")
png = base64.b64encode(b"\x89PNG-fake").decode()
class R:  # fake response
    status_code = 200
    def json(self): return {"data": [{"b64_json": png}]}
httpx.post = lambda *a, **k: R()
u = agent.Run(1, "i", unattended=True)
ok("image blocked w/o ai.generate grant", image.generate(u, "red shoes") == "DENIED")
perms.grant("ai.generate", "session", "openai")
out = image.generate(agent.Run(1, "i"), "red shoes"); ok("image saved + tag", out.startswith("[image:img-"))
name = out.split("[image:")[1].split("]")[0]
ok("image endpoint serves file", c.get(f"/api/image/{name}", headers=H).content == b"\x89PNG-fake")
ok("path traversal blocked", c.get("/api/image/..%2F..%2Fdreamos.db", headers=H).status_code == 404)
