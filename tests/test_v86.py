from app import skills

NAMES = {"replica-recon", "replica-architect", "replica-design", "replica-build", "replica-backend", "replica-test",
         "replica-diff", "replica-entrepreneur", "replica-brand", "replica-launch", "replica-deploy"}


def test_replica_skills_installed_and_attributed():
    its = {i["name"]: i for i in skills.load() if i["source"] == "replica-skill"}
    assert set(its) == NAMES
    assert all(i["desc"] and len(i["body"]) > 500 for i in its.values())
    notice = (skills.DIR / "NOTICE.md").read_text(encoding="utf-8")
    assert "Jakeschincariol/replica-skill" in notice and (skills.DIR / "replica-skill" / "LICENSE").is_file()


def test_replica_skills_match_clone_requests():
    assert skills.match("I want to clone this app, reverse engineer how it works", 2)[0]["name"] == "replica-recon"
    assert skills.match("what do people hate about this app, read the reviews", 2)[0]["name"] == "replica-entrepreneur"
    assert skills.match("rebrand my clone and pick a name", 2)[0]["name"] == "replica-brand"


def test_no_scripts_shipped_with_skills():
    d = skills.DIR / "replica-skill"
    assert not [p for p in d.rglob("*") if p.suffix in (".py", ".sh", ".ts", ".js")]
