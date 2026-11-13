"""Noman's build guideline — followed by every build (website, management system, SaaS, app, plugin …).

  1. house-rules.md               team conventions (identity, stacks, releases, safety)
  2. dreamlance-build-standard.md  Noman's process: plan → PRD → TRD → UX flow → schema → logic → build plan with prompts,
                                   TDD + unit/integration tests, security agent after each feature, encryption,
                                   compression (zstd → Brotli → Gzip), cache + performance checklist
  3. uiux-standard.md             UI/UX rules (for anything with screens)
  4. Noman's own extra rules       `guideline add: <rule>` or Control center → Build guideline (saved in the data folder)
Every new project also gets GUIDELINES.md + CLAUDE.md + AGENTS.md, so Claude Code / Codex / Cursor follow the same rules."""
import re
from pathlib import Path
from . import db, blueprints

UI_RX = re.compile(r"\b(ui|ux|screen|page|dashboard|admin|frontend|front-end|website|web app|app|mobile|react|vue|angular|next|swift|kotlin|"
                   r"design|form|table|panel|portal|saas|management|pos|crm|erp|plugin|theme)\b", re.I)


def _file():
    return db.DATA / "guideline.md"


def custom():
    f = _file()
    return f.read_text(encoding="utf-8").strip() if f.is_file() else ""


def set_custom(text):
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text((text or "").strip() + "\n", encoding="utf-8")


def add(rule):
    rule = re.sub(r"\s+", " ", rule or "").strip()
    if len(rule) < 4:
        return "Rule ta likho: `guideline add: protita form-e Bangla + English label`"
    cur = custom()
    set_custom((cur + "\n" if cur else "") + f"- {rule}")
    return f"✅ Guideline-e jog holo: {rule}\nEkhon theke proti build-e eta mene chalbe. Shob dekhte: `guideline`"


def _doc(name):
    p = blueprints.DIR / f"{name}.md"
    if not p.is_file():
        return ""
    txt = p.read_text(encoding="utf-8")
    return re.sub(r"^tags:.*$\n?", "", txt, flags=re.M).strip()


def block(task_text="", ui=None):
    """Full rules for the AI prompt."""
    ui = bool(UI_RX.search(task_text or "")) if ui is None else ui
    parts = [_doc("house-rules"), _doc("dreamlance-build-standard")]
    if ui:
        parts.append(_doc("uiux-standard"))
    c = custom()
    if c:
        parts.append("# Noman's own extra rules (highest priority after safety)\n" + c)
    body = "\n\n".join(p for p in parts if p)
    return ("NOMAN'S BUILD GUIDELINE (follow it in this task; it is the owner's standard, not optional):\n" + body + "\n") if body else ""


def write_project_files(target, stack_names=(), brief=""):
    """GUIDELINES.md (+ stack packs) and CLAUDE.md / AGENTS.md pointers in a project folder."""
    from . import stacks
    t = Path(target)
    g = block(brief, ui=True) + "\n\n" + stacks.render(list(stack_names), budget=12000)
    (t / "GUIDELINES.md").write_text("# Build guideline for this project (DreamLance IT — Noman)\n\n" + g, encoding="utf-8")
    ptr = ("# Instructions for coding agents\n\nRead and follow GUIDELINES.md (Noman's build standard + stack packs) before any change.\n"
           "The plan documents are in docs/ (01-plan … 07-build-plan). Build step by step from docs/07-build-plan.md, tests first (TDD),\n"
           "keep docs updated, never commit secrets, never publish or deploy to production by yourself.\n")
    for n in ("CLAUDE.md", "AGENTS.md"):
        p = t / n
        if not p.exists():
            p.write_text(ptr, encoding="utf-8")


def show():
    c = custom()
    return ("📐 Build guideline — proti website / system / SaaS / app / plugin build-e DreamOS eta mene chole:\n"
            "1. Full plan → 2. PRD → 3. TRD (stack bachai) → 4. Web/App flow (UI/UX) → 5. Backend schema → 6. Logic structure → 7. Build plan with prompts\n"
            "• Unit + integration test, TDD, proti feature-er por security agent system bhangar cheshta kore, encryption\n"
            "• Compression (zstd → Brotli → Gzip → normal) + cache + performance checklist (index, N+1, pagination, CDN, lazy load, Lighthouse …)\n"
            "• UI/UX standard: design tokens, skeleton/empty/error state, section kokhono lege thakbe na, mobile-first\n\n"
            + ("Tomar nijer rule:\n" + c if c else "Tomar nijer kono extra rule nai. Jog korte: `guideline add: <rule>`"))


def detect(text):
    if re.match(r"^\s*(guideline|guidelines|build guideline|amar guideline)\s*$", text, re.I):
        return ("guideline_show",)
    m = re.match(r"^\s*(?:guideline add|guideline jog koro|rule add)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("guideline_add", m.group(1).strip())
    return None
