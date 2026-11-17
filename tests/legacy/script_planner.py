import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from app import db, perms, agent, providers
db.init(); db.set_setting("key_anthropic", "fake")
ok = lambda n, c: print(("PASS " if c else "FAIL ") + n)
os.makedirs("/tmp/pl", exist_ok=True); open("/tmp/pl/a.txt", "w").write("hello")

script = []
def fake_call(p, system, messages, ws_id=0, task=None):
    out = script.pop(0)
    return out, 100, 50
providers.call = fake_call

# 1) happy path: invalid JSON -> retry -> files_list -> files_read -> final
perms.grant("files.read", "session", "/tmp/pl")
script[:] = ["I will think first (no json)", '{"tool":"files_list","path":"/tmp/pl"}', '{"tool":"files_read","path":"/tmp/pl/a.txt"}', '{"final":"a.txt me hello likha ache"}']
r = agent.Run(1, "plan"); out = agent.flow_plan(r)
ok("planner completes with final", out == "a.txt me hello likha ache")
ok("planner logged both tool steps", sum(1 for s in r.steps if s.startswith("▶")) == 2)
ok("usage recorded for AI calls", db.q("SELECT COUNT(*) n FROM usage", one=True)["n"] >= 4)

# 2) planner cannot bypass permissions: shell without grant in unattended run -> DENIED fed back, no execution
marker = "/tmp/pl/PWNED"
script[:] = [json.dumps({"tool": "shell", "command": f"touch {marker}"}), '{"final":"ok"}']
r2 = agent.Run(1, "x", unattended=True); agent.flow_plan(r2)
ok("shell blocked without grant (no side effect)", not os.path.exists(marker))

# 3) prompt-injection style page text cannot grant itself permission
script[:] = [json.dumps({"tool": "files_write", "path": "/tmp/pl/evil.txt", "content": "x"}), '{"final":"done"}']
r3 = agent.Run(1, "y", unattended=True); agent.flow_plan(r3)
ok("write blocked without grant", not os.path.exists("/tmp/pl/evil.txt"))

# 4) step limit
script[:] = ['{"tool":"files_list","path":"/tmp/pl"}'] * 13
r4 = agent.Run(1, "z"); out = agent.flow_plan(r4)
ok("step limit message", "Step limit" in out)

# 5) video summary uses AI when available, falls back to raw when not
agent.browser.video_frames = lambda ctx, n=4: []
agent.video.collect = lambda ctx, url: {"url": url, "title": "T", "transcript": "kotha", "notes": ["n1"]}
script[:] = ["SUMMARY-OK"]
ok("video flow returns AI summary", agent.flow_video(agent.Run(1, "v"), "http://x") == "SUMMARY-OK")
db.set_setting("key_anthropic", ""); db.set_setting("llm_cache", "off")   # the LLM cache would (correctly) replay the earlier answer
ok("video flow raw fallback w/o AI", agent.flow_video(agent.Run(1, "v"), "http://x").startswith("(AI connect nai"))
