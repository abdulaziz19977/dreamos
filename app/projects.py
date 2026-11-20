"""Projects (own + client). Each project has its own chat, memory, keys, brand voice, rules, budget AND a folder on this PC.
 build: <brief>      make a website / app / plugin as REAL files in a tidy folder (never as code pasted in chat).
                     First time it asks which drive/folder; after that the project's folder is used.
Folder layout made by DreamOS:  <drive>/DreamLance-Projects/<project>/<build>/
   README.md, docs/brief.md, assets/css, assets/js, assets/images, tests/check_site.py (websites)"""
import datetime as dt
import os
import re
import string
import sys
from pathlib import Path
from . import db

ROOT_NAME = "DreamLance-Projects"

CHECK_SITE = '''"""Website check made by DreamOS: every page has a title + mobile viewport, and every local link/file exists."""
import re, sys
from pathlib import Path
root = Path(__file__).resolve().parent.parent
bad, pages = [], [p for p in root.rglob("*.html") if "node_modules" not in p.parts]
if not pages:
    sys.exit("no .html page yet")
for p in pages:
    t = p.read_text(encoding="utf-8", errors="ignore")
    if "<title" not in t.lower(): bad.append(f"{p.name}: no <title>")
    if 'name="viewport"' not in t.lower(): bad.append(f"{p.name}: no viewport meta")
    for ref in re.findall(r'(?:href|src)=["\\']([^"\\'#?]+)', t):
        if re.match(r"^(https?:|mailto:|tel:|data:|javascript:|//)", ref): continue
        if not (p.parent / ref).exists(): bad.append(f"{p.name}: missing {ref}")
print("\\n".join(bad) or f"OK: {len(pages)} page(s)")
sys.exit(1 if bad else 0)
'''


def get(ws_id):
    return db.q("SELECT * FROM workspaces WHERE id=?", (ws_id,), one=True)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:40] or "project"


def prompt_block(ws):
    """Project context for every AI call in this project."""
    if not ws:
        return ""
    lines = [f"Active project: {ws['name']}" + (f" — CLIENT project for {ws['client']}" if (ws.get("kind") == "client" and ws.get("client")) else
                                                 (" — client project" if ws.get("kind") == "client" else " — own project (DreamLance IT)"))]
    if ws.get("folder"):
        lines.append(f"Project folder on this PC: {ws['folder']}")
    if ws.get("notes"):
        lines.append(f"Project notes: {ws['notes'][:1500]}")
    if ws.get("kind") == "client":
        lines.append("Work ONLY for this client. Never mix in other clients' data, names or prices.")
    lines.append("When the user wants a website/app/plugin/software built, do NOT paste code in chat: tell them DreamOS will create the files "
                 "in the project folder (command: `build: <what to build>`). Short snippets for explanation are fine.")
    return "\n".join(lines) + "\n"


def drives():
    """Places on this PC where a project folder can go: Windows drive letters, or Linux home + mounted disks."""
    out = []
    if sys.platform.startswith("win"):
        for d in string.ascii_uppercase:
            p = Path(f"{d}:\\")
            if p.exists():
                out.append(p)
    else:
        home = Path.home()
        out.append(home)
        user = home.name
        for base in (Path("/media") / user, Path("/run/media") / user, Path("/mnt")):
            try:
                out += [p for p in sorted(base.iterdir()) if p.is_dir()]
            except Exception:
                pass
    return [p for p in out if os.access(p, os.W_OK)]


FILLER = set("""amar amader tomar apnar ekta akta ekti jonno er ar o and the a an for of to with in on page-er
banao baniye banate dao de kore koro korte hobe chai lagbe please plz make build create need want website-ta site-ta
ta ti ki je ja moto shundor sundor valo bhalo kichu""".split())


def folder_name(brief, kind="website"):
    """'amar jonno akta 1 page er website banao, Bangla portfolio' -> '1-page-website-bangla-portfolio'."""
    words = [w for w in re.findall(r"[a-z0-9]+", brief.lower()) if w not in FILLER]
    name = slug("-".join(words[:5]))
    return name if len(name) >= 4 else f"{kind}-{dt.date.today():%Y%m%d}"


def kind_of(brief):
    b = brief.lower()
    if re.search(r"\bplugin\b", b):
        return "wp-plugin"
    if re.search(r"\btheme\b", b):
        return "wp-theme"
    if re.search(r"\b(laravel|saas|management|dashboard|admin panel|crm|erp|pos|software)\b", b):
        return "app"
    if re.search(r"\b(android|iphone|ios|mobile app|flutter)\b", b):
        return "mobile"
    return "website"


def _pick_root(ctx, ws):
    """-> Path of the project folder (created) or None."""
    if ws.get("folder") and Path(ws["folder"]).expanduser().is_dir():
        return Path(ws["folder"]).expanduser()
    ds = drives()
    opts = "\n".join(f"{i}. {d}" for i, d in enumerate(ds, 1))
    ans = ctx.ask_input(f"'{ws['name']}' project-er file kothay rakhbo? Number likho, ba puro folder path dao:\n{opts}",
                        f"1  (ba D:\\Work, /media/{Path.home().name}/Data)").strip().strip('"')
    if not ans:
        return None
    if ans.isdigit() and 1 <= int(ans) <= len(ds):
        return ds[int(ans) - 1] / ROOT_NAME / slug(ws["name"])
    m = re.match(r"^([a-zA-Z]):?\\?$", ans)                 # "D", "D:" or "D:\\" on Windows
    if m and sys.platform.startswith("win"):
        return Path(f"{m.group(1).upper()}:\\") / ROOT_NAME / slug(ws["name"])
    p = Path(ans).expanduser()
    if p in ds:                                             # a drive / disk root -> tidy sub-folders
        return p / ROOT_NAME / slug(ws["name"])
    if p.is_dir() or p.parent.is_dir():                     # an exact folder the user chose -> use it as is
        return p
    ctx.log(f"Folder pai ni: {ans}")
    return None


def build(ctx, brief, llm=None):
    from .tools import ship, sitecheck
    ws = get(ctx.ws_id) or {"name": "DreamLance IT", "id": ctx.ws_id}
    brief = (brief or "").strip()
    if len(brief) < 8:
        return "Ki banabo ektu bolo: `build: kapor-er dokaner jonno 5 page-er website, Bangla, WhatsApp order button`"
    from . import askfirst
    brief = askfirst.ask(ctx, brief, llm, explicit=True)        # ask the questions that change the result (with options) BEFORE building
    root = _pick_root(ctx, ws)
    if not root:
        return "Kothay rakhbo sheta pai ni, tai kichu banai ni. Abar `build: ...` dao, ba project settings-e folder boshao."
    kind = kind_of(brief)
    name = folder_name(brief, kind)
    target = root / name
    n = 2
    while target.exists() and any(target.iterdir()):
        target = root / f"{name}-{n}"
        n += 1
    if not ctx.need("files.write", str(root), f"'{root}' e notun project folder baniye file lekhte"):
        return "DENIED"
    for sub in ("docs", "assets/css", "assets/js", "assets/images") if kind == "website" else ("docs",):
        (target / sub).mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    (target / "docs" / "brief.md").write_text(f"# Brief\n\n{brief}\n\nProject: {ws['name']}" + (f" (client: {ws.get('client')})" if ws.get("client") else "") + f"\nDate: {today}\n", encoding="utf-8")
    (target / "README.md").write_text(f"# {name}\n\n{brief}\n\nMade with DreamOS for {ws['name']} on {today}.\n", encoding="utf-8")
    test_cmd = None
    if kind == "website":
        (target / "tests").mkdir(exist_ok=True)
        (target / "tests" / "check_site.py").write_text(CHECK_SITE, encoding="utf-8")
        test_cmd = f'"{sys.executable}" tests/check_site.py' if " " in sys.executable else f"{sys.executable} tests/check_site.py"
    if not ws.get("folder") and ws.get("id"):
        db.x("UPDATE workspaces SET folder=? WHERE id=?", (str(root), ws["id"]))
        ctx.log(f"📁 Project folder: {root} (porer bar ar jigesh korbo na)")
    instr = {
        "website": "Build a complete, good-looking, production-quality static website in THIS folder for: " + brief +
                   "\nStructure: index.html (+ other pages as needed) at the top level, CSS in assets/css/style.css, JS in assets/js/main.js, "
                   "images in assets/images (use simple inline SVG or CSS shapes instead of missing photos). Mobile-first responsive, accessible "
                   "(alt text, labels, contrast), one H1 per page, SEO title + meta description, Bangla font support (Noto Sans Bengali via Google Fonts) "
                   "if the content is Bangla. No build step, no frameworks that need npm. Update README.md with the page list and how to open it.",
        "wp-plugin": "Create a clean WordPress plugin in THIS folder for: " + brief + "\nMain plugin file with header, includes/, assets/, languages/, "
                     "readme.txt; escape output, sanitize input, nonces + capability checks; prefix everything. Add a small PHP lint/test if possible.",
        "wp-theme": "Create a clean WordPress theme in THIS folder for: " + brief + "\nstyle.css header, functions.php, templates, assets/; escape output.",
        "app": "Set up the project in THIS folder for: " + brief + "\nWrite docs/plan.md first (modules, data model, screens), then the code skeleton with "
               "a clear folder structure and tests. Follow the team blueprints for Laravel/SaaS if they match.",
        "mobile": "Plan a mobile app in THIS folder for: " + brief + "\nWrite docs/plan.md (screens, data, API, Flutter structure). Android builds on this PC; "
                  "iPhone builds need a Mac or cloud CI — note that in the plan.",
    }[kind] + "\nFollow GUIDELINES.md (Noman's build standard) and the docs/ plan if present."
    ctx.log(f"🏗 Banacchi ({kind}): {target}")
    if hasattr(ctx, "event"):
        ctx.event("project", path=str(target))
    res = None
    from . import stacks as _stacks
    if kind != "website" or _stacks.detect(brief):
        # management system / SaaS / app / plugin / any stack: Noman's 7-document process, approval, TDD steps, security agent, review
        from . import sysbuilder
        if llm is None:
            from . import agent
            llm = agent.llm
        try:
            res = sysbuilder.build_system(ctx, target, brief, kind, llm, ws)
        except Exception as ex:
            ctx.log(f"Plan pipeline-e shomossa ({str(ex)[:120]}) — code agent diye banachhi")
            from . import guideline as _gl
            _gl.write_project_files(target, _stacks.detect(brief), brief)
            res = None
    if res is None and kind == "website" and not _stacks.detect(brief) and db.get_setting("site_engine", "kit") == "kit":
        from . import sitebuilder
        if llm is None:
            from . import agent
            llm = agent.llm
        try:
            res = sitebuilder.build_website(ctx, target, brief, llm, ws)
        except Exception as ex:
            ctx.log(f"Site Kit-e shomossa ({ex}) — code agent diye banachhi")
            res = None
        if res and sitebuilder.EXTRA_RX.search(brief):
            ctx.log("➕ Kit-e nai emon feature ache — code agent diye jog korchhi")
            res += "\n\n— Extra feature —\n" + ship.ship(ctx, str(target), (
                "This website was already generated with the DreamOS Site Kit: keep its design system (assets/css/style.css classes: "
                ".section .container .sec-head .card .grid .g2/.g3 .btn .btn-primary .btn-ghost .field .split .checks) and page structure. "
                "Do not restyle or rewrite the existing sections. ADD ONLY the functionality from this brief that the site does not have yet: " + brief), test_cmd)
    if res is None:
        res = ship.ship(ctx, str(target), instr, test_cmd)
    try:
        from . import followup
        followup.remember(ctx.ws_id, target, kind, brief)
    except Exception:
        pass
    files = sorted(str(p.relative_to(target)) for p in target.rglob("*") if p.is_file() and ".git" not in p.parts)
    out = [f"🏗 {kind} project: {target}", f"📄 {len(files)} ta file:"] + [f"  {f}" for f in files[:30]] + ([f"  … aro {len(files) - 30}"] if len(files) > 30 else [])
    out.append("\n— Build —\n" + res[-1500:])
    if kind == "website" and (target / "index.html").is_file():
        out.append("\n— Chokhe dekha check —\n" + sitecheck.check(str(target)))
        if db.get_setting("verify_websites", "1") == "1":
            try:
                from . import verify
                out.append("\n— Speed + security map —\n" + verify.run_all(ctx, target, llm, runner=False, fix=False))
            except Exception as ex:
                out.append(f"\n(Speed map chalate parlam na: {str(ex)[:100]})")
        out.append(f"\nBrowser-e kholo: {(target / 'index.html').resolve().as_uri()}")
    out.append(f"\n⬇ Puro folder zip: [[path:{target}]]")
    out.append("Aro kaj: `code " + str(target) + ": <ki bodlabo>`  |  marketing: `launch " + str(target) + "`")
    return "\n".join(out)
