import base64
import json
import time

import pytest

from app import db

WS = 971
TOKEN = "ghp_TESTTOKEN0123456789abcdefTESTTOKEN01"


@pytest.fixture(autouse=True)
def _reset():
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (WS, "t97", time.time()))
    db.x("DELETE FROM connectors WHERE ws_id=?", (WS,))
    from app.tools import connect
    connect.add(WS, "github", "github", "https://api.github.com", {"token": TOKEN})
    yield


class Ctx:
    def __init__(self, allow=True, unattended=False):
        self.ws_id, self.unattended, self.allow, self.asked, self.user = WS, unattended, allow, [], "Noman"

    def need(self, scope, target, why=""):
        self.asked.append((scope, target, why))
        return self.allow

    def log(self, m):
        pass


class Fake:
    """Records every call; routes: (METHOD, url-suffix) -> (status, body) or a callable."""
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, headers, body=None, params=None):
        self.calls.append((method, url, body, params, headers))
        for (m, suf), v in self.routes.items():
            if m == method and url.endswith(suf):
                return v(body) if callable(v) else v
        return 404, {"message": "Not Found"}

    def writes(self):
        return [c for c in self.calls if c[0] != "GET"]


def run(monkeypatch, routes, sub, arg, ctx=None):
    from app import ghwrite
    fk = Fake(routes)
    monkeypatch.setattr(ghwrite, "_call", fk)
    c = ctx or Ctx()
    return ghwrite.run(c, sub, arg), fk, c


PR = {"number": 9, "title": "Add chart", "state": "open", "draft": False, "merged": False, "mergeable": True, "mergeable_state": "clean", "commits": 2, "additions": 30, "deletions": 4,
      "head": {"sha": "abc12345deadbeef", "ref": "feat"}, "base": {"ref": "main"}, "html_url": "https://github.com/o/r/pull/9"}


def test_commands_parse_and_do_not_clash_with_read_commands():
    from app import agent, ghwrite, readconn
    cases = {"github issue new o/r: T | b": "issue", "github comment o/r#3: hi": "comment", "github close o/r#2": "close", "github reopen o/r#2": "reopen",
             "github label o/r#2: bug": "label", "github branch o/r feat": "branch", "github write o/r a.py: x": "write", "github commit o/r a.py: x": "write",
             "github pr new o/r feat -> main: T": "pr", "github review o/r#9 approve": "review", "github merge o/r#9": "merge"}
    for t, k in cases.items():
        assert ghwrite.detect(t)[:2] == ("ghwrite", k), t
        assert agent.detect(t)[0] == "ghwrite", t
    for t in ("github issues o/r", "github prs o/r", "github repos", "github ci o/r", "github file o/r x.py"):
        assert ghwrite.detect(t) is None and agent.detect(t)[0] == "readconn", t


def test_issue_comment_label_close_each_ask_first_and_post_exactly_that(monkeypatch):
    out, fk, c = run(monkeypatch, {("POST", "/repos/o/r/issues"): (201, {"number": 5, "html_url": "https://github.com/o/r/issues/5"})}, "issue", "o/r: Bug in cart | Cart fails on 0 qty")
    assert "Issue #5" in out and c.asked[0][0] == "api.write" and "Bug in cart" in c.asked[0][2] and "Cart fails" in c.asked[0][2]
    assert fk.writes()[0][2] == {"title": "Bug in cart", "body": "Cart fails on 0 qty"}
    assert fk.calls[0][4]["Authorization"] == "Bearer " + TOKEN
    out, fk, c = run(monkeypatch, {("POST", "/repos/o/r/issues/12/comments"): (201, {"html_url": "https://github.com/o/r/issues/12#c1"})}, "comment", "o/r#12: Fixed in v2")
    assert "Comment dilam" in out and fk.writes()[0][2] == {"body": "Fixed in v2"}
    out, fk, c = run(monkeypatch, {("POST", "/repos/o/r/issues/12/labels"): (200, [])}, "label", "o/r#12: bug, urgent")
    assert "bug, urgent" in out and fk.writes()[0][2] == {"labels": ["bug", "urgent"]}
    out, fk, c = run(monkeypatch, {("POST", "/repos/o/r/issues/12/comments"): (201, {}), ("PATCH", "/repos/o/r/issues/12"): (200, {"html_url": "u"})}, "close", "o/r#12: done")
    assert "closed" in out and [w[0] for w in fk.writes()] == ["POST", "PATCH"] and fk.writes()[1][2] == {"state": "closed"}
    out, fk, c = run(monkeypatch, {("PATCH", "/repos/o/r/issues/12"): (200, {"html_url": "u"})}, "reopen", "o/r#12")
    assert fk.writes()[0][2] == {"state": "open"}


def test_nothing_is_sent_without_permission_or_when_unattended(monkeypatch):
    routes = {("POST", "/repos/o/r/issues/1/comments"): (201, {"html_url": "u"})}
    out, fk, c = run(monkeypatch, routes, "comment", "o/r#1: hi", Ctx(allow=False))
    assert "Permission pai nai" in out and fk.calls == []
    out, fk, c = run(monkeypatch, routes, "comment", "o/r#1: hi", Ctx(unattended=True))
    assert "shudhu tumi chat-e thakle" in out and fk.calls == [] and c.asked == []          # no prompt, no call: background tasks can never write


def test_secrets_are_refused_not_posted(monkeypatch):
    key = "sk-proj-abcdefghijklmnopqrstuvwxyz0123"
    for sub, arg in (("comment", f"o/r#1: use {key}"), ("issue", f"o/r: T | token {key}"), ("write", f'o/r a.py: KEY = "{key}"'), ("pr", f"o/r f -> main: T | {key}")):
        out, fk, c = run(monkeypatch, {}, sub, arg)
        assert "secret" in out and fk.writes() == [] and c.asked == [], sub


def test_write_file_defaults_to_a_new_branch_not_main(monkeypatch):
    routes = {("GET", "/repos/o/r"): (200, {"default_branch": "main"}), ("GET", "/repos/o/r/git/ref/heads/main"): (200, {"object": {"sha": "S1"}}),
              ("POST", "/repos/o/r/git/refs"): (201, {}), ("GET", "/repos/o/r/contents/src/a.py"): (404, {}),
              ("PUT", "/repos/o/r/contents/src/a.py"): (201, {"commit": {"html_url": "https://github.com/o/r/commit/1"}})}
    out, fk, c = run(monkeypatch, routes, "write", "o/r src/a.py: print('hi')")
    ref = fk.writes()[0]
    assert ref[1].endswith("/git/refs") and ref[2]["ref"].startswith("refs/heads/dreamos/") and ref[2]["sha"] == "S1"
    put = fk.writes()[1]
    assert put[2]["branch"] == ref[2]["ref"].replace("refs/heads/", "") and base64.b64decode(put[2]["content"]) == b"print('hi')" and "sha" not in put[2]
    assert "github pr new o/r dreamos/" in out
    assert "SOROSORI" not in c.asked[0][2] and "notun, main theke" in c.asked[0][2]


def test_write_file_updates_existing_on_main_only_when_asked_and_warns(monkeypatch):
    routes = {("GET", "/repos/o/r"): (200, {"default_branch": "main"}), ("GET", "/repos/o/r/contents/README.md"): (200, {"sha": "OLD"}),
              ("PUT", "/repos/o/r/contents/README.md"): (200, {"commit": {"html_url": "u"}})}
    out, fk, c = run(monkeypatch, routes, "write", "o/r README.md on main: # Hello")
    assert "SOROSORI `main`" in c.asked[0][2]                                              # the prompt shouts about it
    assert [w[0] for w in fk.writes()] == ["PUT"] and fk.writes()[0][2]["sha"] == "OLD" and fk.writes()[0][2]["branch"] == "main"
    assert "Update README.md" in fk.writes()[0][2]["message"]
    out, fk, c = run(monkeypatch, {("GET", "/repos/o/r"): (200, {"default_branch": "main"}), ("GET", "/repos/o/r/git/ref/heads/main"): (200, {"object": {"sha": "S"}}),
                                   ("POST", "/repos/o/r/git/refs"): (201, {}), ("GET", "/repos/o/r/contents/.github/workflows/ci.yml"): (404, {}),
                                   ("PUT", "/repos/o/r/contents/.github/workflows/ci.yml"): (201, {"commit": {}})}, "write", "o/r .github/workflows/ci.yml: on: push")
    assert "CI workflow" in c.asked[0][2]


def test_write_refuses_secret_files_bad_paths_and_big_content(monkeypatch, tmp_path):
    for arg in ("o/r .env: A=1", "o/r id_rsa: x", "o/r ../x.py: a", "o/r /etc/x: a"):
        out, fk, c = run(monkeypatch, {}, "write", arg)
        assert fk.calls == [] and c.asked == [], arg
    big = tmp_path / "big.py"
    big.write_text("x" * 250_000)
    out, fk, c = run(monkeypatch, {}, "write", f"o/r a.py from {big}")
    assert "onek boro" in out and fk.calls == []
    f = tmp_path / "ok.py"
    f.write_text("print(1)\n")
    routes = {("GET", "/repos/o/r"): (200, {"default_branch": "main"}), ("GET", "/repos/o/r/contents/a.py"): (404, {}), ("PUT", "/repos/o/r/contents/a.py"): (201, {"commit": {}})}
    out, fk, c = run(monkeypatch, routes, "write", f"o/r a.py on dev from {f}")
    assert [a[0] for a in c.asked] == ["files.read", "api.write"] and base64.b64decode(fk.writes()[0][2]["content"]) == b"print(1)\n" and fk.writes()[0][2]["branch"] == "dev"


def test_pr_new_and_review(monkeypatch):
    out, fk, c = run(monkeypatch, {("POST", "/repos/o/r/pulls"): (201, {"number": 11, "html_url": "https://github.com/o/r/pull/11"})}, "pr", "o/r feat -> main draft: Add chart | adds a chart")
    assert "PR #11" in out and fk.writes()[0][2] == {"title": "Add chart", "head": "feat", "base": "main", "body": "adds a chart", "draft": True}
    assert "feat → main (draft)" in c.asked[0][2]
    out, fk, c = run(monkeypatch, {("POST", "/repos/o/r/pulls/9/reviews"): (200, {"html_url": "u"})}, "review", "o/r#9 changes: please add tests")
    assert fk.writes()[0][2] == {"event": "REQUEST_CHANGES", "body": "please add tests"}
    out, fk, c = run(monkeypatch, {("POST", "/repos/o/r/pulls/9/reviews"): (200, {"html_url": "u"})}, "review", "o/r#9 approve")
    assert fk.writes()[0][2]["event"] == "APPROVE"
    assert "kotha likho" in run(monkeypatch, {}, "review", "o/r#9 changes")[0]


def _merge_routes(pr=None, checks=None, put=(200, {"merged": True})):
    return {("GET", "/repos/o/r/pulls/9"): (200, {**PR, **(pr or {})}), ("GET", "/repos/o/r/commits/abc12345deadbeef/check-runs"): (200, {"check_runs": checks if checks is not None else [{"name": "tests", "status": "completed", "conclusion": "success"}]}),
            ("PUT", "/repos/o/r/pulls/9/merge"): put}


def test_merge_happy_path_is_pinned_to_the_commit_you_saw(monkeypatch):
    out, fk, c = run(monkeypatch, _merge_routes(), "merge", "o/r#9 squash")
    assert "Merge hoyeche (squash)" in out and "✅ 1 check pass" in out
    assert fk.writes()[0][2] == {"merge_method": "squash", "sha": "abc12345deadbeef"}
    p = c.asked[0][2]
    assert "MERGE (squash)" in c.asked[0][0] + c.asked[0][1] or "MERGE" in p or "MERGE" in c.asked[0][1]
    assert "Add chart" in p and "feat → main" in p and "abc12345" in p and "fire neya jay na" in p
    out, fk, c = run(monkeypatch, _merge_routes(), "merge", "o/r#9")
    assert fk.writes()[0][2]["merge_method"] == "merge"


@pytest.mark.parametrize("pr,checks,needle", [
    ({"state": "closed"}, None, "bondho"), ({"draft": True}, None, "DRAFT"), ({"merged": True}, None, "agei merge"),
    ({"mergeable": False}, None, "conflict"), ({"mergeable_state": "dirty"}, None, "conflict"),
    (None, [{"name": "tests", "status": "completed", "conclusion": "failure"}], "CI fail"),
    (None, [{"name": "lint", "status": "in_progress", "conclusion": None}], "CI ekhono cholche")])
def test_merge_refuses_unsafe_states_without_asking_or_writing(monkeypatch, pr, checks, needle):
    out, fk, c = run(monkeypatch, _merge_routes(pr, checks), "merge", "o/r#9")
    assert needle in out and fk.writes() == [] and c.asked == []


def test_merge_anyway_overrides_ci_but_is_shown_in_the_prompt(monkeypatch):
    out, fk, c = run(monkeypatch, _merge_routes(checks=[{"name": "tests", "status": "completed", "conclusion": "failure"}]), "merge", "o/r#9 anyway")
    assert "Merge hoyeche" in out and "❌ 1 fail (anyway)" in c.asked[0][2]
    out, fk, c = run(monkeypatch, _merge_routes(), "merge", "o/r#9", Ctx(allow=False))
    assert "Permission pai nai" in out and fk.writes() == []


def test_branch_and_errors_explain_and_never_leak_the_token(monkeypatch):
    routes = {("GET", "/repos/o/r"): (200, {"default_branch": "main"}), ("GET", "/repos/o/r/git/ref/heads/main"): (200, {"object": {"sha": "S"}}), ("POST", "/repos/o/r/git/refs"): (201, {})}
    out, fk, c = run(monkeypatch, routes, "branch", "o/r fix/cart from main")
    assert "Branch `fix/cart`" in out and fk.writes()[0][2] == {"ref": "refs/heads/fix/cart", "sha": "S"}
    assert "thik na" in run(monkeypatch, {}, "branch", "o/r ../evil")[0] or "Ovabe" in run(monkeypatch, {}, "branch", "o/r ../evil")[0]
    out, fk, c = run(monkeypatch, {("POST", "/repos/o/r/issues/1/comments"): (403, {"message": "Resource not accessible " + TOKEN})}, "comment", "o/r#1: hi")
    assert "WRITE permission nai" in out and TOKEN not in out
    out, fk, c = run(monkeypatch, {("POST", "/repos/o/r/issues/1/comments"): (404, {"message": "Not Found"})}, "comment", "o/r#1: hi")
    assert "404" in out


def test_no_connector_means_a_setup_hint():
    from app import ghwrite
    c = Ctx()
    c.ws_id = WS + 5
    assert "connector nai" in ghwrite.run(c, "comment", "o/r#1: hi")


def test_the_only_network_function_is_locked_to_github_and_has_no_delete():
    from app import ghwrite
    for m, u in (("GET", "https://evil.example/x"), ("POST", "http://api.github.com/x"), ("DELETE", "https://api.github.com/repos/o/r"), ("POST", "https://api.github.com.evil.io/x")):
        with pytest.raises(ValueError):
            ghwrite._call(m, u, {})
