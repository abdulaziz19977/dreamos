"""Code agent: delegates real coding work (websites, SaaS, plugins) to the Claude Code CLI if it is installed on this PC.
Safety: always takes a git snapshot first so any change can be rolled back; needs the 'code.agent' permission for that folder."""
import shutil, subprocess
from pathlib import Path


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
        r = subprocess.run([exe, "-p", instruction], cwd=p, capture_output=True, text=True, timeout=1500)
    except subprocess.TimeoutExpired:
        return "Code agent 25 minute er moddhe shesh hoyni (timeout). Snapshot ache."
    out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr[-1500:]) if r.returncode else "")
    diff = _git(["status", "--short"], p).stdout.strip()  # includes NEW files, unlike git diff
    return f"{out[-5000:]}\n\n--- Changed files ---\n{diff or '(kono file bodlayni)'}\n(Live deploy tumi korba — ami kori na.)"
