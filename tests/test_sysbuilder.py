"""Noman's build process: 7 docs -> approval -> TDD steps -> security agent -> review; stack packs; custom guideline."""
import json
import subprocess
from pathlib import Path
from app import stacks, guideline, blueprints, sysbuilder, agent, design, db


class Ctx:
    ws_id = 0

    def __init__(self, answer="ha"):
        self.answer, self.asked, self.logs = answer, [], []

    def log(self, m):
        self.logs.append(m)

    def need(self, *a):
        return True

    def ask_input(self, q, hint=""):
        self.asked.append(q)
        return self.answer


def fake_llm(calls):
    def llm(ws, system, user, task="research", images=None):
        calls.append((system[:30], user))
        if system is sysbuilder.STEPS_SYS:
            return json.dumps({"steps": [{"title": "Scaffold", "prompt": "Create the project", "test": "true"},
                                         {"title": "Orders API", "prompt": "Orders CRUD", "test": ""}], "notes": "Payment gateway?"})
        if system is sysbuilder.SEC_SYS:
            if "orders" in user.lower():
                return json.dumps({"issues": [{"severity": "high", "file": "orders.js", "problem": "IDOR", "fix": "check owner", "test": "t"},
                                              {"severity": "low", "file": "x", "problem": "style", "fix": "", "test": ""}]})
            return '{"issues": []}'
        if system is sysbuilder.REVIEW_SYS:
            return "## Review\n- compression ✅\nMUST_FIX: [\"add pagination to /orders\"]"
        if "NOW: Write the TRD" in user:
            return "STACK: Node, PostgreSQL\nExpress API ..."
        return "Plan text for this doc"
    return llm


def runner_factory(log):
    def runner(ctx, target, instruction, test):
        log.append((instruction, test))
        name = f"f{len(log)}.js"
        if "Orders CRUD" in instruction:
            name = "orders.js"
        (Path(target) / name).write_text("// code\n")
        return "done\n\n✅ test PASS"
    return runner


def test_stack_detection_and_verify(tmp_path):
    assert stacks.detect("React js frontend, Node.js backend, PostgreSQL") == ["react", "node", "postgresql"]
    assert stacks.detect("vua js website") == ["vue"]
    assert stacks.detect("ASP.NET Core api with MSSQL") == ["dotnet", "mssql"]
    assert "timescaledb" in stacks.detect("Go service + timescaledb") and "postgresql" in stacks.detect("Go service + timescaledb")
    assert stacks.detect("kotlin android app") == ["kotlin"]
    (tmp_path / "go.mod").write_text("module x\n")
    assert "go test" in stacks.verify_cmd(tmp_path)
    r = stacks.render(["react", "node"], budget=3000)
    assert "Stack pack" in r and len(r) <= 3200
    assert stacks.detect_cmd("stacks") == ("stacks",) and "Stack packs" in stacks.report()


def test_guideline_always_in_prompt_and_custom_rules(tmp_path):
    db.set_setting("x", "1")
    guideline.set_custom("")
    r = blueprints.render("make a hotel booking system")
    assert "NOMAN'S BUILD GUIDELINE" in r and "PRD" in r and "zstd" in r and "Brotli" in r
    assert guideline.add("every form needs Bangla + English labels").startswith("✅")
    assert "Bangla + English labels" in blueprints.render("api")
    assert guideline.detect("guideline") == ("guideline_show",)
    assert guideline.detect("guideline add: dark mode in admin") == ("guideline_add", "dark mode in admin")
    assert agent.detect("guideline add: dark mode in admin")[0] == "guideline_add"
    guideline.write_project_files(tmp_path, ["react"], "dashboard")
    g = (tmp_path / "GUIDELINES.md").read_text(encoding="utf-8")
    assert "Bangla + English labels" in g and "Stack pack" in g and (tmp_path / "CLAUDE.md").is_file() and (tmp_path / "AGENTS.md").is_file()
    guideline.set_custom("")


def test_full_pipeline_docs_approval_tdd_security_review(tmp_path):
    calls, runs = [], []
    ctx = Ctx("ha")
    out = sysbuilder.build_system(ctx, tmp_path, "restaurant order management system", "app", fake_llm(calls), {"name": "X"},
                                  runner=runner_factory(runs))
    for d in ("01-plan", "02-prd", "03-trd", "04-ux-flow", "05-schema", "06-logic", "07-build-plan", "08-review"):
        assert (tmp_path / "docs" / f"{d}.md").is_file(), d
    plan = json.loads((tmp_path / "build-plan.json").read_text(encoding="utf-8"))
    assert plan["stack"] == ["node", "postgresql"] and len(plan["steps"]) == 2
    assert ctx.asked and "Plan ready" in ctx.asked[0] and "Payment gateway?" in ctx.asked[0]
    # TDD instruction for each step + security fix with regression tests + review fix
    assert "TDD" in runs[0][0] and "STEP 1 of 2" in runs[0][0]
    sec = [r for r in runs if r[0].startswith("SECURITY FIX")]
    assert len(sec) == 1 and "IDOR" in sec[0][0] and "style" not in sec[0][0]
    assert any("add pagination" in r[0] for r in runs)
    assert "✅ 1. Scaffold" in out and "🛡" in out and "Review" in out
    log = subprocess.run(["git", "log", "--oneline"], cwd=tmp_path, capture_output=True, text=True).stdout
    assert "Step 2: Orders API" in log and "Security fixes after step 2" in log
    assert (tmp_path / "GUIDELINES.md").is_file()


def test_plan_only_and_change_request(tmp_path):
    calls, runs = [], []
    out = sysbuilder.build_system(Ctx("na"), tmp_path, "pos software", "app", fake_llm(calls), {}, runner=runner_factory(runs))
    assert "Shudhu plan rakhlam" in out and not runs and (tmp_path / "docs/07-build-plan.md").is_file()
    calls2, runs2 = [], []
    t2 = tmp_path / "b"
    t2.mkdir()
    sysbuilder.build_system(Ctx("admin panel e dark mode chai"), t2, "pos software", "app", fake_llm(calls2), {}, runner=runner_factory(runs2))
    assert any("NOMAN'S CHANGE REQUEST" in u and "dark mode" in u for _, u in calls2) and runs2


def test_failed_step_stops_and_no_review(tmp_path):
    calls = []
    def runner(ctx, target, instruction, test):
        return "❌ test FAIL\nboom"
    out = sysbuilder.build_system(Ctx("ha"), tmp_path, "crm", "app", fake_llm(calls), {}, runner=runner)
    assert "❌ 1. Scaffold" in out and "2. Orders" not in out.split("— Build —")[1] and not (tmp_path / "docs/08-review.md").exists()


def test_routing_and_detect(tmp_path):
    from app import projects
    assert projects.kind_of("hospital management software") == "app"
    assert sysbuilder.detect("build plan run /home/x/shop") == ("sys_run", "/home/x/shop")
    assert agent.detect("stacks") == ("stacks",)
    assert sysbuilder.choose_stack("make it", "STACK: Go, TimescaleDB") == ["go", "timescaledb"] or \
        set(sysbuilder.choose_stack("make it", "STACK: Go, TimescaleDB")) >= {"go", "timescaledb"}


def test_site_server_files_compression(tmp_path):
    design.write_server_files(tmp_path, precompress=False)
    h = (tmp_path / ".htaccess").read_text()
    assert h.index("zstd") < h.index(" br") < h.index("gzip") and "Vary Accept-Encoding" in h and (tmp_path / "_headers").is_file()
    (tmp_path / "index.html").write_text("<html>" + "x" * 3000 + "</html>")
    design.write_server_files(tmp_path, precompress=True)
    assert (tmp_path / "index.html.gz").is_file()
    design.write_server_files(tmp_path, precompress=False)           # stale copies are removed
    assert not (tmp_path / "index.html.gz").exists()
