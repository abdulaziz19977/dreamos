"""System builder — how DreamOS builds anything that is not a plain website (management system, SaaS, app, plugin, API, mobile app).
It follows Noman's build process exactly:

  1. Full plan        docs/01-plan.md
  2. PRD              docs/02-prd.md
  3. TRD              docs/03-trd.md      (stack chosen ONLY from Noman's list, with the stack pack's rules)
  4. Web / App flow   docs/04-ux-flow.md  (every screen + UI/UX states)
  5. Backend schema   docs/05-schema.md   (tables, keys, indexes, how user data is stored)
  6. Logic structure  docs/06-logic.md
  7. Build plan       docs/07-build-plan.md + build-plan.json (steps, each with its AI prompt and its test)
  → Noman approves the plan (or says what to change)
  → step by step, tests first (TDD): unit + integration tests, verify command must pass
  → after EVERY feature a security agent reads the change and tries to break it; real problems are fixed with a regression test
  → final review: compression (zstd → Brotli → Gzip → normal), cache, N+1, indexes, pagination, lazy load … (docs/08-review.md)
Nothing is published or deployed to production here."""
import json
import re
import datetime as dt
from pathlib import Path

from . import db, stacks, guideline

DOCS = [
    ("01-plan", "Full plan",
     "Write the FULL PLAN: goal, target users and their jobs, the problem, modules / features grouped by priority (MVP first, then later), "
     "roles and permissions, success metrics, assumptions, risks, and open questions for Noman. Plain, specific, no buzzwords."),
    ("02-prd", "PRD",
     "Write the PRD (product requirements document): for every MVP feature — user stories ('As a … I want … so that …'), acceptance criteria "
     "(Given/When/Then), edge cases, validation rules, empty/error states, permissions, non-functional requirements (performance budget, "
     "security, privacy, languages Bangla/English, accessibility), and what is explicitly OUT of scope."),
    ("03-trd", "TRD",
     "Write the TRD (technical requirements document). FIRST line exactly: `STACK: <comma separated names>` using ONLY these names: "
     + ", ".join(sorted(i["name"] for i in stacks.load())) + " (or laravel / wordpress when the house rules say so). Then: why this stack, architecture diagram (text), "
     "folder structure, API design (endpoints, request/response, auth), auth + roles, encryption (at rest + in transit, E2E where users message each "
     "other), compression negotiation (zstd → br → gzip → identity by Accept-Encoding), caching layers, background jobs, logging, config/env "
     "variables (names only, no values), testing strategy (unit, integration, e2e), CI and deploy (staging first)."),
    ("04-ux-flow", "Web / App flow (UI/UX)",
     "Write the WEB / APP FLOW: sitemap / navigation, every screen with its purpose, main components, primary action, and its loading (skeleton), "
     "empty, error and success states; the main user journeys step by step; mobile behaviour; design tokens (colours, type scale, spacing, radius) "
     "following the UI/UX standard. Sections must never touch each other (clear spacing)."),
    ("05-schema", "Backend schema",
     "Write the BACKEND SCHEMA: every table / collection with columns, types, nullability, defaults, primary and foreign keys, unique constraints, "
     "INDEXES (and the query each index serves), soft deletes, audit columns, which data is personal / secret and how it is encrypted, multi-tenant "
     "isolation if any, retention, and the migration order. Use the database chosen in the TRD."),
    ("06-logic", "Logic structure",
     "Write the LOGIC STRUCTURE: services / modules and their responsibilities, the business rules written as precise rules, state machines (e.g. "
     "order: pending → paid → shipped), calculations with examples, validation, permission checks per action, background jobs and their retries, "
     "where caching is used and how it is invalidated, how N+1 queries are avoided, and error handling."),
]
PLAN_SYS = ("You are DreamOS's lead engineer and product designer for DreamLance IT (owner: Noman, dreamlanceit@gmail.com). "
            "You write one planning document at a time for a new software project, in clear English (Bangla words only for UI copy examples). "
            "Be concrete and specific to THIS project — real field names, real screens, real rules. Markdown only, no preamble.")
STEPS_SYS = ("You are DreamOS's lead engineer. From the planning documents, write the BUILD PLAN as JSON only:\n"
             '{"steps":[{"title":"short","prompt":"the exact instruction for the coding agent: what to build in this step, which files, '
             'which tests to write FIRST (TDD), acceptance criteria from the PRD","test":"shell command that proves this step, or empty to use the '
             'stack verify command"}],"run":"shell command that starts the app locally for testing on port $PORT (e.g. npm run dev -- --port $PORT)",'
             '"notes":"anything Noman must decide or install"}\n'
             "Rules: 4-10 steps, smallest useful order: 1) project scaffold + tooling + test runner + CI config, 2) database schema + migrations + seed, "
             "3) auth + roles, then one step per feature module, then UI polish + performance (compression, cache, lazy load, minify), "
             "last: Playwright end-to-end tests for the main user journeys in the UX flow (playwright.config + tests/e2e, the test starts the app "
             "itself via webServer) + README. Every step must leave the tests passing. Never deploy, publish or use real secrets.")
SEC_SYS = ("You are a SECURITY AGENT. Your job is to BREAK this change like a real attacker would. Look for: injection (SQL, command, template), XSS, "
           "CSRF, broken auth or role checks (IDOR — can user A read user B's data?), mass assignment, secrets in code, weak password storage, missing "
           "rate limits on login/OTP, insecure file upload, path traversal, SSRF, open redirects, missing input validation, sensitive data in logs or "
           "URLs, missing encryption for personal data, unsafe CORS, debug mode on. Report only REAL problems in the shown code.\n"
           'JSON only: {"issues":[{"severity":"critical|high|medium|low","file":"path","problem":"how an attacker abuses it","fix":"exact fix",'
           '"test":"regression test to add"}]}  — empty list if nothing real.')
REVIEW_SYS = ("You are DreamOS's performance + quality reviewer. Check the project against Noman's checklist and say for each item: ✅ done, ❌ missing "
              "(with the exact fix), or n/a. Checklist: compression negotiation zstd → Brotli → Gzip → normal (and pre-compressed static assets), "
              "API response cache, server-side cache for expensive queries, database indexes, no N+1 queries, connection pooling, pagination of large "
              "lists, image compression (WebP/AVIF), loading skeletons, debounced input handlers, code splitting / lazy loading, defer non-critical "
              "scripts, minified JS/CSS, CDN-ready static assets, no unnecessary re-renders, unused dependencies removed, compressed API payloads, "
              "unit + integration tests present, secrets only in env, encryption of personal data, Lighthouse-ready (meta, a11y). "
              'Markdown report, then a final line `MUST_FIX: <json list of short fix instructions>` (empty list if none).')
SKIP = {".git", "node_modules", "vendor", "dist", "build", ".next", "target", "bin", "obj", "__pycache__", ".venv", "venv", "Pods"}


def _ask(llm, ws_id, system, user, task="strategy"):
    try:
        from . import quality
        if db.get_setting("sys_strong_plan", "1") == "1" and quality.strong_ready(ws_id):
            out = quality.ask_strong(ws_id, system, user, task)
            if out:
                return out
    except Exception:
        pass
    return llm(ws_id, system, user, task) or ""


def _json(raw):
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def choose_stack(brief, trd_text="", kind="app"):
    """Stack names from the brief first (Noman's own words win), else the TRD's STACK line, else the house default for the kind."""
    names = stacks.detect(brief)
    if not names:
        m = re.search(r"^\s*STACK\s*:\s*(.+)$", trd_text or "", re.M | re.I)
        if m:
            known = {i["name"] for i in stacks.load()}
            names = [n for n in (x.strip().lower().replace(" ", "-").replace(".", "") for x in m.group(1).split(",")) if n in known]
            names = names or stacks.detect(m.group(1))
    if not names:
        names = {"mobile": ["react-native"], "wp-plugin": [], "wp-theme": []}.get(kind, [])
    return names


def make_docs(ctx, target, brief, kind, llm, ws=None, feedback=""):
    """Writes docs/01..07 + build-plan.json. -> (steps, stack_names, notes)."""
    ws = ws or {}
    ws_id = getattr(ctx, "ws_id", 0)
    d = Path(target) / "docs"
    d.mkdir(parents=True, exist_ok=True)
    rules = guideline.block(brief, ui=True)
    pre = stacks.render(stacks.detect(brief), budget=5000)
    head = (f"PROJECT BRIEF ({kind}): {brief}\nClient / project: {ws.get('name', 'DreamLance IT')}"
            + (f" (client: {ws['client']})" if ws.get("client") else "") + "\n"
            + (f"\nNOMAN'S CHANGE REQUEST FOR THE PLAN (apply it everywhere):\n{feedback}\n" if feedback else "")
            + "\n" + rules[:9000] + ("\n" + pre if pre else ""))
    done, names = {}, []
    for key, title, ask in DOCS:
        ctx.log(f"📝 {title} likhchhi…")
        so_far = "\n\n".join(f"=== {k} ===\n{v[:3500]}" for k, v in done.items())
        if key == "04-ux-flow" or key == "05-schema":
            so_far += "\n\n" + stacks.render(names, budget=4000)
        txt = _ask(llm, ws_id, PLAN_SYS, f"{head}\n\nDOCUMENTS SO FAR:\n{so_far or '(none)'}\n\nNOW: {ask}").strip()
        if not txt:
            raise RuntimeError(f"AI {title} likhte parlo na")
        done[key] = txt
        (d / f"{key}.md").write_text(f"# {title}\n\n{txt}\n", encoding="utf-8")
        if key == "03-trd":
            names = choose_stack(brief, txt, kind)
            ctx.log("🧰 Stack: " + (", ".join(names) or "house default"))
    ctx.log("📝 Build plan with prompts likhchhi…")
    allx = "\n\n".join(f"=== {k} ===\n{v[:4000]}" for k, v in done.items())
    raw = _ask(llm, ws_id, STEPS_SYS, f"{head}\n\nSTACK: {', '.join(names) or 'house default'}\n\n{allx}")
    plan = _json(raw)
    if not plan or not isinstance(plan.get("steps"), list) or not plan["steps"]:
        raw = _ask(llm, ws_id, STEPS_SYS, f"{allx[:12000]}\n\nYour last answer was not valid JSON. Reply with the JSON object only.")
        plan = _json(raw) or {}
    steps = [s for s in plan.get("steps", []) if isinstance(s, dict) and s.get("prompt")][:12]
    if not steps:
        raise RuntimeError("AI build plan banate parlo na")
    notes = str(plan.get("notes") or "")
    run_cmd = str(plan.get("run") or "").strip()
    md = ["# Build plan with prompts", "", f"Stack: {', '.join(names) or 'house default'}", ""]
    for i, s in enumerate(steps, 1):
        md += [f"## Step {i}: {s.get('title', '')}", "", "**Prompt:**", "", s["prompt"], "", f"**Test:** `{s.get('test') or 'stack verify command'}`", ""]
    if notes:
        md += ["## Notes for Noman", "", notes]
    (d / "07-build-plan.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (Path(target) / "build-plan.json").write_text(json.dumps({"stack": names, "steps": steps, "notes": notes, "run": run_cmd,
                                                              "date": dt.date.today().isoformat()}, ensure_ascii=False, indent=2), encoding="utf-8")
    return steps, names, notes


def _summary(steps, names, notes, target):
    lines = [f"📐 Plan ready (Noman-er 7 step process): {target}/docs",
             "01 plan · 02 PRD · 03 TRD · 04 UX flow · 05 schema · 06 logic · 07 build plan",
             f"🧰 Stack: {', '.join(names) or 'house default (Laravel / WordPress)'}", "", "Build step:"]
    lines += [f"  {i}. {s.get('title', '')}" for i, s in enumerate(steps, 1)]
    miss = stacks.missing_tools(names)
    if miss:
        lines.append("\n⚠️ Ei PC-te install nai: " + ", ".join(miss) + " — install na korle oi step-er test chalbe na.")
    if notes:
        lines.append("\n❓ Tomar shiddhanto lagbe: " + notes[:500])
    return "\n".join(lines)


def _files_digest(target, budget=9000):
    t = Path(target)
    out, used = [], 0
    files = [p for p in sorted(t.rglob("*")) if p.is_file() and not (set(p.relative_to(t).parts) & SKIP)]
    out.append("Files:\n" + "\n".join(str(p.relative_to(t)) for p in files[:200]))
    for p in files:
        if p.suffix.lower() not in (".js", ".ts", ".tsx", ".jsx", ".py", ".go", ".cs", ".java", ".kt", ".swift", ".php", ".json", ".sql",
                                    ".conf", ".toml", ".yml", ".yaml", ".vue", ".html") or p.stat().st_size > 40000:
            continue
        if p.name in ("package-lock.json", "build-plan.json"):
            continue
        chunk = f"\n--- {p.relative_to(t)} ---\n" + p.read_text(encoding="utf-8", errors="ignore")[:2500]
        if used + len(chunk) > budget:
            break
        out.append(chunk)
        used += len(chunk)
    return "\n".join(out)


def security_check(ctx, target, diff, llm):
    """-> list of real high/critical issues found by the security agent in this change."""
    if not diff.strip():
        return []
    raw = _ask(llm, getattr(ctx, "ws_id", 0), SEC_SYS, "CHANGE (git diff):\n" + diff[:24000], "code")
    data = _json(raw) or {}
    iss = [i for i in data.get("issues", []) if isinstance(i, dict)]
    return [i for i in iss if str(i.get("severity", "")).lower() in ("critical", "high")]


def _git(target, *args):
    from .tools import code
    return code._git(list(args), target)


def _default_runner(ctx, target, instruction, test_cmd):
    from .tools import ship, devloop
    res = ship._claude_build(ctx, str(target), instruction, test_cmd)
    if res is None:
        res = devloop.dev_task(ctx, str(target), instruction, test_cmd)
    return res


def run_steps(ctx, target, steps, names, llm, runner=None, brief=""):
    runner = runner or _default_runner
    t = Path(target)
    verify = stacks.verify_cmd(t) or ""
    report, sec_log = [], []
    if _git(t, "rev-parse", "--is-inside-work-tree").returncode != 0:
        _git(t, "init")
    _git(t, "add", "-A")
    _git(t, "-c", "user.name=Noman", "-c", "user.email=dreamlanceit@gmail.com", "commit", "-qm", "Plan docs (DreamOS)", "--allow-empty")
    for i, s in enumerate(steps, 1):
        title = s.get("title") or f"step {i}"
        ctx.log(f"🔨 Step {i}/{len(steps)}: {title}")
        before = _git(t, "rev-parse", "HEAD").stdout.strip()
        test = (s.get("test") or "").strip() or stacks.verify_cmd(t) or verify
        instr = (f"Project plan is in docs/ (01-plan … 07-build-plan) and the rules are in GUIDELINES.md — read them first.\n"
                 f"STEP {i} of {len(steps)}: {title}\n{s['prompt']}\n\n"
                 "Work test-first (TDD): write the unit / integration tests for this step FIRST, see them fail, then write the code until they pass. "
                 "Keep earlier tests passing. Follow the stack pack conventions. Never hard-code secrets (use env variables), never deploy.")
        res = runner(ctx, t, instr, test) or ""
        if res == "DENIED":
            report.append(f"⛔ {i}. {title} — permission dao ni, thamlam")
            break
        ok = "✅ test PASS" in res
        _git(t, "add", "-A")
        _git(t, "-c", "user.name=Noman", "-c", "user.email=dreamlanceit@gmail.com", "commit", "-qm", f"Step {i}: {title}", "--allow-empty")
        # security agent: try to break what this step added
        diff = _git(t, "diff", before, "HEAD", "--", ".", ":(exclude)*.lock", ":(exclude)package-lock.json").stdout
        issues = []
        try:
            issues = security_check(ctx, t, diff, llm)
        except Exception as ex:
            ctx.log(f"Security agent chalate parlam na ({str(ex)[:80]})")
        if issues:
            ctx.log(f"🛡 Security agent {len(issues)} ta bhulnerability pelo — regression test diye thik korchhi")
            fix = ("SECURITY FIX. A security agent attacked the last change and found these real problems. For EACH: first add a regression test "
                   "that reproduces the attack (it must fail now), then fix the code so the test passes. Do not weaken other tests.\n"
                   + json.dumps(issues, ensure_ascii=False, indent=1))
            fres = runner(ctx, t, fix, test) or ""
            _git(t, "add", "-A")
            _git(t, "-c", "user.name=Noman", "-c", "user.email=dreamlanceit@gmail.com", "commit", "-qm", f"Security fixes after step {i}", "--allow-empty")
            fixed = "✅ test PASS" in fres
            sec_log.append(f"Step {i}: " + "; ".join(f"[{x.get('severity')}] {x.get('problem', '')[:90]}" for x in issues) + (" → fixed" if fixed else " → check korte hobe"))
        report.append(f"{'✅' if ok else '❌'} {i}. {title}" + (f"  (🛡 {len(issues)} security fix)" if issues else ""))
        if not ok:
            report.append(f"   Test pass hoy ni — porer step-gulo thamiye rakhlam. Shesh output:\n   {res[-600:]}")
            break
    return report, sec_log


def final_review(ctx, target, llm, runner=None):
    """Performance + compression + quality checklist review -> docs/08-review.md; fixes the must-fix list once."""
    t = Path(target)
    raw = _ask(llm, getattr(ctx, "ws_id", 0), REVIEW_SYS, _files_digest(t), "code")
    if not raw:
        return ""
    m = re.search(r"MUST_FIX\s*:\s*(\[.*\])", raw, re.S)
    must = []
    if m:
        try:
            must = [str(x) for x in json.loads(m.group(1))][:8]
        except Exception:
            must = []
    body = re.sub(r"MUST_FIX\s*:.*$", "", raw, flags=re.S).strip()
    (t / "docs").mkdir(exist_ok=True)
    (t / "docs" / "08-review.md").write_text("# Performance, compression & quality review\n\n" + body + "\n", encoding="utf-8")
    if must and runner is not False:
        ctx.log(f"⚡ Review-e {len(must)} ta must-fix — thik korchhi")
        res = (runner or _default_runner)(ctx, t, "Final performance / quality fixes from the review (docs/08-review.md). Keep all tests passing:\n- "
                                          + "\n- ".join(must), stacks.verify_cmd(t) or "") or ""
        _git(t, "add", "-A")
        _git(t, "-c", "user.name=Noman", "-c", "user.email=dreamlanceit@gmail.com", "commit", "-qm", "Review fixes (performance/compression)", "--allow-empty")
        return f"⚡ Review: {len(must)} ta fix " + ("korechi, test pass" if "✅ test PASS" in res else "chesta korechi — test dekho")
    return "⚡ Review: checklist pass (docs/08-review.md)"


def build_system(ctx, target, brief, kind, llm=None, ws=None, runner=None):
    if llm is None:
        from . import agent
        llm = agent.llm
    t = Path(target)
    steps, names, notes = make_docs(ctx, t, brief, kind, llm, ws)
    guideline.write_project_files(t, names, brief)
    ans = (ctx.ask_input(_summary(steps, names, notes, t) + "\n\nPlan dekhe `ha` likho build shuru korte, kichu bodlate chaile sheta likho, "
                         "shudhu plan rakhte `na` likho.", "ha") or "").strip()
    if ans and not re.match(r"^(ha+|haa|yes|y|ok|okay|thik ache|shuru|start|go|হ্যাঁ|হা)\b", ans, re.I):
        if re.match(r"^(na|no|stop|thak|না)\b", ans, re.I):
            return _summary(steps, names, notes, t) + "\n\n🛑 Shudhu plan rakhlam, build kori ni. Pore: `build plan run " + str(t) + "`"
        ctx.log("✏️ Tomar kotha moto plan bodlachhi…")
        steps, names, notes = make_docs(ctx, t, brief, kind, llm, ws, feedback=ans)
        guideline.write_project_files(t, names, brief)
    return execute(ctx, t, steps, names, notes, llm, runner, brief)


def execute(ctx, target, steps, names, notes, llm, runner=None, brief=""):
    t = Path(target)
    miss = stacks.missing_tools(names)
    report, sec = run_steps(ctx, t, steps, names, llm, runner, brief)
    rev = ""
    if report and all(r.startswith("✅") for r in report if r[:1] in "✅❌⛔"):
        try:
            rev = final_review(ctx, t, llm, runner)
        except Exception as ex:
            rev = f"Review chalate parlam na ({str(ex)[:80]})"
    ver = ""
    if report and all(r.startswith("✅") for r in report if r[:1] in "✅❌⛔") and db.get_setting("sys_verify", "1") == "1":
        try:
            from . import verify
            ver = verify.run_all(ctx, t, llm, runner)
        except Exception as ex:
            ver = f"Verify chalate parlam na ({str(ex)[:120]})"
    out = [_summary(steps, names, notes, t), "", "— Build —"] + report
    if sec:
        out += ["", "— 🛡 Security agent —"] + sec
    if rev:
        out += ["", rev]
    if ver:
        out += ["", "— ▶️ Chaliye dekha (browser + security tool + Lighthouse) —", ver]
    if miss:
        out.append("\nInstall koro: " + ", ".join(miss))
    out.append("\nShob kaj git-e step-by-step commit ache (rollback: git log). Production deploy tumi nije korba.")
    return "\n".join(out)


def run_saved(ctx, folder, llm=None):
    """`build plan run <folder>` — build from an already approved docs/ + build-plan.json."""
    t = Path(folder).expanduser()
    f = t / "build-plan.json"
    if not f.is_file():
        return f"{t}-e build-plan.json nai. Agee `build: …` diye plan banao."
    data = json.loads(f.read_text(encoding="utf-8"))
    if llm is None:
        from . import agent
        llm = agent.llm
    if not ctx.need("code.agent", str(t), f"'{t}' e plan dhore build korte"):
        return "DENIED"
    guideline.write_project_files(t, data.get("stack", []), "")
    return execute(ctx, t, data.get("steps", []), data.get("stack", []), data.get("notes", ""), llm)


def detect(text):
    m = re.match(r"^\s*build\s+plan\s+run\s+(.+?)\s*$", text, re.I)
    return ("sys_run", m.group(1).strip().strip('"')) if m else None
