"""ship: one command for the whole job — build + test + fix (dev loop) -> commit -> deploy to STAGING -> report.
Production is never touched here: after you check staging, you run `deploy <production-target>` yourself."""
import re
from . import devloop, deploy, code


CLAUDE_FAIL = re.compile(r"Failed to authenticate|OAuth session expired|Invalid API key|Please run /login|not logged in|/login|"
                         r"credit balance is too low|usage limit|rate limit reached|authentication_error", re.I)


def _claude_build(ctx, folder, instruction, test_cmd):
    """Claude Code CLI (your Claude plan, flat cost, top-model coding) writes the code; DreamOS runs the tests itself.
    Returns the result text, or None to fall back to DreamOS's own dev loop."""
    import shutil, subprocess, os
    from pathlib import Path
    from .. import db
    eng = db.get_setting("ship_engine", "auto")
    if eng == "dreamos" or not shutil.which("claude"):
        return None
    p = Path(folder).expanduser()
    test = (test_cmd or devloop.detect_test_cmd(p) or "").strip()
    if not test:
        return None                 # without tests we can't prove it works: the dev loop asks for them
    ctx.log("Claude Code diye build korchi (tomar Claude plan)")
    res = code.code_task(ctx, folder, instruction + f"\n\nWhen done, make sure this test command passes: {test}")
    if res == "DENIED" or res.startswith(("Folder nai", "git install", "Claude Code CLI install nai")):
        return res if res == "DENIED" or res.startswith("Folder nai") else None
    if CLAUDE_FAIL.search(res) or "(kono file bodlayni)" in res:
        why = "login-er meyad shesh / login nai" if CLAUDE_FAIL.search(res) else "kono file bodlay ni"
        ctx.log(f"⚠️ Claude Code kaj korlo na ({why}) — DreamOS-er nijer AI diye korchi. Thik korte terminal-e `claude` chalie /login koro.")
        ctx.claude_note = f"(Claude Code {why}, tai DreamOS-er nijer AI diye banalam. Claude diye korate chaile terminal-e `claude` likhe /login koro.)"
        return None
    if not ctx.need("shell.run", test, f"Test chalate ('{p}' e): {test}"):
        return res + "\n\n❌ test FAIL (test chalanor permission dao ni)"
    try:
        x = subprocess.run(test, shell=True, cwd=p, capture_output=True, text=True, timeout=600, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    except subprocess.TimeoutExpired:
        return res + "\n\n❌ test FAIL (10 minute timeout)"
    out = (x.stdout + ("\n" + x.stderr if x.stderr else ""))[-2500:]
    return res + ("\n\n✅ test PASS — Claude Code" if x.returncode == 0 else f"\n\n❌ test FAIL (last run)\n{out}")


def ship(ctx, folder, instruction, test_cmd=None, staging=None, llm=None):
    ctx.log("1/3 build + test + fix")
    res = _claude_build(ctx, folder, instruction, test_cmd) if llm is None else None
    if res is None:
        res = devloop.dev_task(ctx, folder, instruction, test_cmd, llm=llm)
        note = getattr(ctx, "claude_note", "")
        if note:
            res = note + "\n\n" + res
    if res in ("DENIED",) or res.startswith("Folder nai") or res.startswith("AI connect nai"):
        return res
    passed = "✅ test PASS" in res
    if not passed:
        return res + "\n\n⛔ Test pass hoyni, tai commit/deploy korlam na. Upore dekho, ba abar `ship` chalao."
    from .. import db
    msg = "DreamOS ship: " + re.sub(r"\s+", " ", instruction)[:60]
    pr_note = ""
    if db.get_setting("git_mode", "commit") == "pr":
        pr_note = open_pr(ctx, folder, instruction, msg)
        if pr_note.startswith("⛔"):
            return res + "\n\n" + pr_note
    else:
        code._git(["add", "-A"], folder)
        c = code._git(["-c", "user.name=DreamOS", "-c", "user.email=dreamos@local", "commit", "-m", msg], folder)
        ctx.log("2/3 commit: " + ("ok" if c.returncode == 0 else "(kichu commit korar chhilo na)"))
    if pr_note:
        res += "\n\n" + pr_note
    hint = f"\n💡 Marketing: `launch {folder}` — landing copy, ad, reel, email, promo video brief ready kore dibo (shob draft)."
    if not staging:
        return res + "\n\n✅ Test pass, commit korechi. Staging target dile (`| staging: <naam>`) deploy-o kore dibo." + hint
    ctx.log(f"3/3 staging deploy: {staging}")
    t = deploy.targets()
    st = next((x for x in t if x["name"] == staging.lower()), None)
    if not st:
        return res + f"\n\nStaging target '{staging}' nai (`deploy targets` dekho)."
    from pathlib import Path
    if Path(st["local_path"]).resolve() != Path(folder).expanduser().resolve():
        return res + f"\n\n⛔ Staging target '{staging}' onno folder er ({st['local_path']}). Bhul project deploy hobe, tai korlam na."
    if st["env"] != "staging":
        return res + "\n\n⛔ `ship` shudhu STAGING e deploy kore. Production tumi nije `deploy <naam>` diye koro."
    return res + "\n\n— Staging —\n" + deploy.deploy(ctx, staging)


def open_pr(ctx, folder, instruction, msg):
    """git_mode=pr: new branch -> commit -> push -> Pull Request (gh CLI, or the 'github' connector). Merging is the human's."""
    import shutil, time as _t
    slug = re.sub(r"[^a-z0-9]+", "-", instruction.lower())[:40].strip("-") or "change"
    br = f"dreamos/{slug}-{int(_t.time()) % 100000}"
    base = code._git(["rev-parse", "--abbrev-ref", "HEAD"], folder).stdout.strip() or "main"
    for args in (["checkout", "-b", br], ["add", "-A"], ["-c", "user.name=DreamOS", "-c", "user.email=dreamos@local", "commit", "-m", msg]):
        r = code._git(args, folder)
        if r.returncode and "nothing to commit" not in (r.stdout + r.stderr):
            return f"⛔ git {' '.join(args[:2])} fail: {(r.stderr or r.stdout)[-300:]}"
    if not ctx.need("api.write", f"github push {br}", f"Branch '{br}' push kore Pull Request khulte (merge tumi korba)"):
        return "⛔ PR permission pai nai (commit branch e ache: " + br + ")"
    from .. import secretscan
    leak = secretscan.guard(folder)
    if leak:
        return leak + f"\n(commit branch e ache: {br}, push hoyni)"
    r = code._git(["push", "-u", "origin", br], folder)
    if r.returncode:
        return f"⛔ git push fail: {(r.stderr or r.stdout)[-300:]}"
    body = f"{instruction}\n\nTests passed in DreamOS dev loop. Review and merge yourself.\n\nPrepared by Noman (DreamLance IT) with DreamOS."
    if shutil.which("gh"):
        import subprocess
        p = subprocess.run(["gh", "pr", "create", "--base", base, "--head", br, "--title", msg[:70], "--body", body], cwd=folder, capture_output=True, text=True, timeout=120)
        if p.returncode == 0:
            code._git(["checkout", base], folder)
            return f"🔀 Pull Request: {p.stdout.strip()[-200:]} (merge tumi korba)"
    code._git(["checkout", base], folder)
    return f"🔀 Branch '{br}' push korechi. `gh` CLI nai, tai GitHub e giye PR khulo (base: {base})."
