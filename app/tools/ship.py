"""ship: one command for the whole job — build + test + fix (dev loop) -> commit -> deploy to STAGING -> report.
Production is never touched here: after you check staging, you run `deploy <production-target>` yourself."""
import re
from . import devloop, deploy, code


def ship(ctx, folder, instruction, test_cmd=None, staging=None, llm=None):
    ctx.log("1/3 build + test + fix")
    res = devloop.dev_task(ctx, folder, instruction, test_cmd, llm=llm)
    if res in ("DENIED",) or res.startswith("Folder nai") or res.startswith("AI connect nai"):
        return res
    passed = "✅ test PASS" in res
    if not passed:
        return res + "\n\n⛔ Test pass hoyni, tai commit/deploy korlam na. Upore dekho, ba abar `ship` chalao."
    code._git(["add", "-A"], folder)
    msg = "DreamOS ship: " + re.sub(r"\s+", " ", instruction)[:60]
    c = code._git(["-c", "user.name=DreamOS", "-c", "user.email=dreamos@local", "commit", "-m", msg], folder)
    ctx.log("2/3 commit: " + ("ok" if c.returncode == 0 else "(kichu commit korar chhilo na)"))
    if not staging:
        return res + "\n\n✅ Test pass, commit korechi. Staging target dile (`| staging: <naam>`) deploy-o kore dibo."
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
