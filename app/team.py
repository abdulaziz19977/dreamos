"""Agent team — Don is the manager; specialists do the work in parallel.
 team: <boro lokkho>        Don breaks the goal into jobs for Dev / SEO / Ads / Content / Support / Research, shows the plan,
                            after your OK runs them in parallel (real DreamOS commands where one fits, otherwise the specialist
                            writes the deliverable), follows up and writes one team report.
 ask <agent>: <proshno>     talk to one specialist directly (e.g. `ask seo: shopnowbd.net er jonno 5 ta blog idea`)
 team                       who is in the team + recent team jobs
 team report                weekly report: what each agent did, tasks done, quality, cost
Same rules as everywhere: nothing is published, sent or paid for by an agent."""
import json
import re
import threading
import time
from . import db

AGENTS = {
    "dev": {"label": "Dev (Rafi)", "task": "code", "skills": ["test-driven-development", "systematic-debugging"],
            "role": "senior full-stack developer (Laravel, WordPress/WooCommerce, Python, JS) for DreamLance IT. Clean, tested, secure code."},
    "seo": {"label": "SEO (Sadia)", "task": "research", "skills": ["seo-audit", "ai-seo"],
            "role": "senior SEO for Bangladeshi businesses: technical SEO, content briefs, local SEO, AI search visibility."},
    "ads": {"label": "Ads (Tanvir)", "task": "ads", "skills": ["ad-creative", "ads"],
            "role": "Meta + Google ads strategist for Bangladesh/Gulf: offers, audiences, creatives, test plans, budgets (drafts only)."},
    "content": {"label": "Content (Mim)", "task": "write", "skills": ["content-repurpose", "social"],
                "role": "content creator: Reel scripts, captions, posts, emails in natural Bangla/Banglish, soft-sell, value-first."},
    "support": {"label": "Support (Nadia)", "task": "write", "skills": ["customer-support-reply", "customer-data-privacy"],
                "role": "customer/client support lead: kind, clear replies, escalation rules, FAQ, onboarding messages."},
    "research": {"label": "Research (Arif)", "task": "research", "skills": ["competitors", "launch"],
                 "role": "market & competitor researcher for BD SaaS/e-commerce: facts with sources, gaps, opportunities, no invented numbers."},
}
PLAN_SYS = """You are Don, the manager of an AI agent team working for Noman (DreamLance IT, Bangladesh).
Team: dev, seo, ads, content, support, research. Break the GOAL into 2-8 concrete jobs. Reply with ONE JSON object only:
{"summary":"one line","jobs":[{"agent":"seo","job":"what exactly to deliver","command":"exact DreamOS command if one fits, else ''","after":[]}]}
DreamOS commands you may use: seo auto <site> | seo plan <site> | seo post: <topic> | google ad: <brief> | launch <folder>: <brief> |
build: <brief> | code <folder>: <task> | review <folder> | competitor <name> | site check <folder|url> | canva: <brief> | api: <need>
"after" = list of job numbers (1-based) that must finish first. Never publish, deploy to production, send messages or spend money."""


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS team_jobs(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, goal TEXT, plan TEXT, status TEXT, report TEXT DEFAULT '', ts REAL)")


def listing(ws_id):
    ensure()
    rows = db.q("SELECT * FROM team_jobs WHERE ws_id=? ORDER BY id DESC LIMIT 5", (ws_id,))
    out = ["👥 Team (manager: Don):"] + [f"• {k} — {a['label']}: {a['role'].split(':')[0]}" for k, a in AGENTS.items()]
    out.append("\nKaj dao: `team: shopnowbd.net-er Eid sale-er puro marketing` · ek jon-ke: `ask seo: ...` · weekly: `team report`")
    if rows:
        out.append("\nShesh team kaj:")
        out += [f"#{r['id']} [{r['status']}] {r['goal'][:80]}" for r in rows]
    return "\n".join(out)


def _specialist(ctx, key, job, llm, context=""):
    from . import quality, skills, projects
    a = AGENTS[key]
    sysm = (f"You are {a['label']}, {a['role']} You work in Don's team for Noman. Deliver the job ready to use, structured, concise. "
            "Facts only from the given context or general knowledge; mark unknowns [CONFIRM: ...]. Never publish/send/pay.\n"
            + projects.prompt_block(projects.get(ctx.ws_id)) + skills.render(job, 2, 3000, names=a["skills"]))
    text, _ = quality.smart(ctx.ws_id, sysm, job + (f"\n\nContext from teammates:\n{context[:4000]}" if context else ""), a["task"], llm=llm)
    return text or "(uttor pai ni)"


def ask(ctx, key, question, llm):
    if key not in AGENTS:
        return f"'{key}' nai. Team: {', '.join(AGENTS)}"
    return f"{AGENTS[key]['label']}:\n\n" + _specialist(ctx, key, question, llm)


def plan(ctx, goal, llm):
    raw = llm(ctx.ws_id, PLAN_SYS, "GOAL: " + goal, "strategy") or ""
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        p = json.loads(m.group(0))
    except Exception:
        return None
    jobs = []
    for j in p.get("jobs", [])[:8]:
        k = str(j.get("agent", "")).lower().strip()
        if k in AGENTS and str(j.get("job", "")).strip():
            cmd = str(j.get("command", "")).strip()
            if re.search(r"\b(deploy|rollback|publish|seo apply|pay|send)\b", cmd, re.I):
                cmd = ""
            jobs.append({"agent": k, "job": str(j["job"])[:400], "command": cmd[:300],
                         "after": [int(x) for x in j.get("after", []) if str(x).isdigit()]})
    return {"summary": str(p.get("summary", goal))[:200], "jobs": jobs} if jobs else None


def _wait(run, timeout=3600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if run.status in ("done", "error"):
            return run.result or ""
        time.sleep(2)
    return "(shomoy shesh — ekhono cholchhe)"


def run(ctx, goal, llm):
    from . import agent
    ensure()
    p = plan(ctx, goal, llm)
    if not p:
        return "Team plan banate parlam na (AI-er uttor bujhi ni). Lokkho ta ektu nirdishto kore abar bolo."
    lines = [f"👥 {p['summary']}"] + [f"{i}. {AGENTS[j['agent']]['label']}: {j['job']}" + (f"  → `{j['command']}`" if j["command"] else "") +
                                    (f"  (age {', '.join(map(str, j['after']))})" if j["after"] else "") for i, j in enumerate(p["jobs"], 1)]
    if not ctx.need("plan.run", f"team-{goal[:40]}", "\n".join(lines) + "\n\nEi team plan-e kaj shuru korbo?"):
        return "Team kaj shuru kori ni.\n\n" + "\n".join(lines)
    tid = db.x("INSERT INTO team_jobs(ws_id,goal,plan,status,ts) VALUES(?,?,?,?,?)", (ctx.ws_id, goal[:500], json.dumps(p, ensure_ascii=False), "running", time.time()))
    results, done = {}, {}
    lock = threading.Lock()

    def work(i, j):
        for dep in j["after"]:
            while dep not in done and dep in range(1, len(p["jobs"]) + 1):
                time.sleep(1)
        label = AGENTS[j["agent"]]["label"]
        ctx.log(f"▶ {label}: {j['job'][:70]}")
        context = "\n\n".join(f"{AGENTS[p['jobs'][d - 1]['agent']]['label']}: {results.get(d, '')[:1500]}" for d in j["after"] if d in results)
        try:
            intent = agent.detect(j["command"]) if j["command"] else None
            if intent and intent[0] not in ("plan", "chat"):
                sub = agent.start(ctx.ws_id, j["command"], intent, user=f"team:{j['agent']}")
                out = _wait(sub)
            else:
                out = _specialist(ctx, j["agent"], j["job"], llm, context)
        except Exception as e:
            out = f"❌ {str(e)[:200]}"
        with lock:
            results[i] = out
            done[i] = True
        ctx.log(f"✅ {label} shesh")

    threads = [threading.Thread(target=work, args=(i, j), daemon=True) for i, j in enumerate(p["jobs"], 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(7200)
    report = _write_report(ctx, goal, p, results)
    db.x("UPDATE team_jobs SET status='done', report=? WHERE id=?", (str(report), tid))
    head = [f"👥 Team kaj #{tid} shesh: {p['summary']}"]
    for i, j in enumerate(p["jobs"], 1):
        r = results.get(i, "")
        head.append(f"\n— {AGENTS[j['agent']]['label']} —\n{r[:700]}{'…' if len(r) > 700 else ''}")
    head.append(f"\n📄 Puro report: [[path:{report}]]\nPublish / pathano / taka khoroch — tumi.")
    return "\n".join(head)


def _write_report(ctx, goal, p, results):
    ws = db.q("SELECT folder FROM workspaces WHERE id=?", (ctx.ws_id,), one=True) or {}
    from pathlib import Path
    base = Path(ws["folder"]) / "team" if ws.get("folder") and Path(ws["folder"]).is_dir() else db.DATA / "exports" / "team"
    base.mkdir(parents=True, exist_ok=True)
    f = base / f"team-{time.strftime('%Y%m%d-%H%M')}.md"
    parts = [f"# Team report — {goal}\n{time.strftime('%d %b %Y %H:%M')} · manager: Don\n\n**Plan:** {p['summary']}\n"]
    for i, j in enumerate(p["jobs"], 1):
        parts.append(f"## {i}. {AGENTS[j['agent']]['label']}\n**Job:** {j['job']}" + (f"\n**Command:** `{j['command']}`" if j["command"] else "") +
                     f"\n\n{results.get(i, '(hoy ni)')}\n")
    f.write_text("\n".join(parts), encoding="utf-8")
    return f


def weekly_report(ws_id):
    ensure()
    since = time.time() - 7 * 86400
    rows = db.q("SELECT user, status, COUNT(*) n FROM runs WHERE ts>? AND (ws_id=? OR ?=0) GROUP BY user, status", (since, ws_id, ws_id))
    by = {}
    for r in rows:
        k = (r["user"] or "").replace("team:", "") if (r["user"] or "").startswith("team:") else "tumi/Don"
        by.setdefault(k, {"done": 0, "error": 0})
        by[k]["done" if r["status"] == "done" else "error" if r["status"] == "error" else "done"] += r["n"]
    tj = db.q("SELECT COUNT(*) n FROM team_jobs WHERE ts>? AND ws_id=?", (since, ws_id), one=True)["n"]
    td = db.q("SELECT COUNT(*) n FROM tasks WHERE done=1 AND done_at>? AND ws_id=?", (since, ws_id), one=True)["n"]
    left = db.q("SELECT COUNT(*) n FROM tasks WHERE done=0 AND ws_id=? AND due_date!='' AND due_date<date('now','+1 day')", (ws_id,), one=True)["n"]
    spend = db.q("SELECT COALESCE(SUM(cost),0) s FROM usage WHERE ts>?", (since,), one=True)["s"]
    ev = None
    try:
        ev = db.q("SELECT total, label FROM eval_runs ORDER BY id DESC LIMIT 1", one=True)
    except Exception:
        pass
    out = ["📊 Shoptaher report (Don)", f"• Team kaj: {tj} ta · task shesh: {td} ta · baki/late: {left} ta", f"• AI khoroch: ${spend:.2f}"]
    if ev:
        out.append(f"• Shesh quality score: {ev['total']}/10 ({ev['label']})")
    if by:
        out.append("\nKe ki korlo:")
        out += [f"• {AGENTS.get(k, {}).get('label', k)}: {v['done']} ta kaj" + (f", {v['error']} ta fail" if v["error"] else "") for k, v in by.items()]
    out.append("\nPorer shoptaher jonno: `team: <lokkho>` diye boro kaj dao, `improve` diye bhul theke shekha rule dekho.")
    return "\n".join(out)


def detect(text):
    m = re.match(r"^\s*team\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("team_run", m.group(1).strip())
    if re.match(r"^\s*(team|agents team|amar team)\s*$", text, re.I):
        return ("team_list",)
    if re.match(r"^\s*(team report|weekly report|shoptaher report)\s*$", text, re.I):
        return ("team_report",)
    m = re.match(r"^\s*(?:ask\s+)?(dev|seo|ads|content|support|research)(?:\s+agent)?\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m and re.match(r"^\s*ask\s|^\s*\w+\s+agent", text, re.I):
        return ("team_ask", m.group(1).lower(), m.group(2).strip())
    return None
