"""Code agent: delegates real coding work (websites, SaaS, plugins) to the Claude Code CLI if it is installed on this PC.
Safety: always takes a git snapshot first so any change can be rolled back; needs the 'code.agent' permission for that folder."""
import shutil, subprocess
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "data" / "ecc-laravel-pack"


def _git(args, cwd):
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=120)


def code_task(ctx, folder, instruction):
    p = Path(folder).expanduser()
    if not p.is_dir():
        return f"Folder nai: {p}"
    exe = shutil.which("claude")
    if not exe:
        return ("Claude Code CLI install nai. Install: https://claude.com/claude-code (npm install -g @anthropic-ai/claude-code), "
                "tarpor ekbar terminal e `claude` chalie login koro. Tarpor ei tool kaj korbe.")
    if not ctx.need("code.agent", str(p), f"'{p}' folder e code kaj korte: {instruction[:140]}"):
        return "DENIED"
    if not shutil.which("git"):
        return "git install nai — safety snapshot nite parchhi na, tai code agent chalacchi na. Git install koro."
    if _git(["rev-parse", "--is-inside-work-tree"], p).returncode != 0:
        _git(["init"], p)
    _git(["add", "-A"], p)
    snap = _git(["-c", "user.name=DreamOS", "-c", "user.email=dreamos@local", "commit", "-m", "DreamOS snapshot before code task", "--allow-empty"], p)
    ctx.log("📸 git snapshot niyechi (rollback: git reset --hard HEAD~1 ba git log dekho)")
    try:
        from .. import blueprints, skills
        hits, sk = blueprints.match(instruction), skills.match(instruction, 3)
        hint = ("\n\nRelevant team blueprints (read them first, follow their patterns, avoid their listed bugs): "
                + ", ".join(str(blueprints.DIR / f"{h['name']}.md") for h in hits)) if hits else ""
        hint += ("\n\nRelevant expert skills (read and follow their method; do not run their scripts): "
                 + ", ".join(str(skills.DIR / h["source"] / h["name"] / "SKILL.md") for h in sk)) if sk else ""
        from .. import stacks
        st = [str(stacks.DIR / f"{n}.md") for n in stacks.detect(instruction, p)]
        hint += ("\n\nNoman's build guideline: follow GUIDELINES.md in this folder if it exists, and "
                 + str(blueprints.DIR / "dreamlance-build-standard.md") + " + " + str(blueprints.DIR / "uiux-standard.md")
                 + (", stack packs: " + ", ".join(st) if st else "") + ".")
        from .. import guideline as _gl
        if _gl.custom():
            hint += "\nNoman's own extra rules (must follow):\n" + _gl.custom()[:2000]
        hits = hits or [{"name": "house-rules"}]
        extra = (["--add-dir", str(blueprints.DIR)] if hits else []) + (["--add-dir", str(skills.DIR)] if sk else [])
        extra += ["--add-dir", str(stacks.DIR)] if st else []
        r = subprocess.run([exe, "-p", instruction + hint] + extra if hint else [exe, "-p", instruction],
                           cwd=p, capture_output=True, text=True, timeout=1500)
    except subprocess.TimeoutExpired:
        return "Code agent 25 minute er moddhe shesh hoyni (timeout). Snapshot ache."
    out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr[-1500:]) if r.returncode else "")
    diff = _git(["status", "--short"], p).stdout.strip()  # includes NEW files, unlike git diff
    return f"{out[-5000:]}\n\n--- Changed files ---\n{diff or '(kono file bodlayni)'}\n(Live deploy tumi korba — ami kori na.)"


def install_pack(ctx, folder):
    """Copy the ECC Laravel pack (5 skills, 4 reviewer agents, PHP rules; MIT, github.com/affaan-m/ECC) into <folder>/.claude.
    Only adds files, never overwrites, never touches settings or hooks. The Claude Code CLI then picks them up automatically."""
    p = Path(folder).expanduser()
    if not p.is_dir():
        return f"Folder nai: {p}"
    if not ctx.need("files.write", str(p), f"'{p}/.claude' e Laravel skill/reviewer pack (ECC, MIT) copy korte"):
        return "DENIED"
    added, skipped = [], []
    src = PACK / "claude"  # no leading dot: dot-folders are blocked by some sync tools; installed as .claude
    for f in sorted(src.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(src)
        dst = p / ".claude" / rel
        if dst.exists():
            skipped.append(str(rel)); continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst); added.append(str(rel))
    lic = p / ".claude" / "ECC-LICENSE-MIT.txt"
    if not lic.exists():
        shutil.copy2(PACK / "LICENSE-MIT", lic)
    return (f"✅ {len(added)} file add holo, {len(skipped)} age theke chilo (touch kora hoyni).\n"
            f"Folder: {p}/.claude\nSkills: laravel-patterns, laravel-security, laravel-tdd, laravel-verification, security-review\n"
            "Agents: php-reviewer, security-reviewer, database-reviewer, bengali-reviewer\n"
            "Notun Claude Code session e eta kaj korbe. Git e commit korte hole tumi koro.")


REVIEW_PROMPT = ("Do a READ-ONLY review of this project. Use the security-reviewer and php-reviewer agents and the laravel-security / laravel-verification skills if available. "
                 "Check auth, authorization (tenant isolation), mass assignment, SQL injection, XSS, CSRF, file upload, secrets in code, webhook signature checks, and queue/cron safety. "
                 "Do NOT edit, create or delete any file and do not run shell commands. Output: a prioritized list (Critical/High/Medium/Low) with file:line, why it matters, and the exact fix. "
                 "Extra focus from the user: ")


def review(ctx, folder, focus=""):
    p = Path(folder).expanduser()
    if not p.is_dir():
        return f"Folder nai: {p}"
    exe = shutil.which("claude")
    if not exe:
        return "Claude Code CLI install nai (npm install -g @anthropic-ai/claude-code, tarpor `claude` chalie login koro)."
    if not ctx.need("code.agent", str(p), f"'{p}' er code read-only review korte (kono file bodlabe na)"):
        return "DENIED"
    try:
        from .. import skills as _sk
        rv = _sk.match(focus or "code review security", 2) or _sk.match("", 2, ["code-reviewer", "senior-security"])
        rvh = (" Also follow these review playbooks: " + ", ".join(str(_sk.DIR / h["source"] / h["name"] / "SKILL.md") for h in rv) + ".") if rv else ""
        r = subprocess.run([exe, "-p", REVIEW_PROMPT + (focus or "none") + rvh, "--add-dir", str(_sk.DIR), "--allowedTools", "Read,Grep,Glob", "--disallowedTools", "Edit,Write,Bash,NotebookEdit"],
                           cwd=p, capture_output=True, text=True, timeout=1500)
    except subprocess.TimeoutExpired:
        return "Review 25 minute er moddhe shesh hoyni (timeout)."
    out = (r.stdout or "").strip() or (r.stderr or "")[-1500:]
    changed = _git(["status", "--short"], p).stdout.strip() if (p / ".git").exists() else ""
    return out[-6000:] + ("\n\n⚠️ Kono file bodlaye gese, check koro:\n" + changed if changed else "\n\n(Kono file bodlayni — read-only review.)")
