"""GitHub WRITE actions — issues, comments, PRs, reviews, merge, branches, files. Every single action asks YOU first (permission `api.write`, with exactly
what will be posted / merged / committed), and never runs in an unattended (scheduled / background) task.

  github issue new owner/repo: Title | body             open an issue
  github comment owner/repo#12: text                     comment on an issue or PR
  github close owner/repo#12   /  github reopen owner/repo#12
  github label owner/repo#12: bug, urgent                add labels
  github branch owner/repo new-name [from main]          make a branch
  github write owner/repo path/file.py [on branch]: <content>      commit a file (create or update)
  github write owner/repo path/file.py [on branch] from C:\\x\\f.py  same, content from a file on your PC (asks file permission)
  github pr new owner/repo feature -> main [draft]: Title | body   open a pull request
  github review owner/repo#9 approve|changes|comment: text         review a PR
  github merge owner/repo#9 [merge|squash|rebase] [anyway]         merge a PR

Safety rails (on top of the permission prompt):
 • `github write` without `on <branch>` commits to a NEW branch (dreamos/<time>), never straight to the default branch; committing to the default branch
   needs you to say `on main` explicitly and the prompt warns you. Workflow files (.github/workflows) get an extra warning; .env / key files are refused.
 • Text/content containing an API key / token / password is REFUSED (nothing is posted) — secretscan runs before every write.
 • `merge` first looks at the PR: closed / draft / conflicts / failing or still-running CI are refused (CI-failing only with the word `anyway`); the merge
   is pinned to the commit you saw, so a late push cannot sneak in. Default method = merge commit.
 • Not here, on purpose: deleting repos / branches / files, force-push, changing settings, secrets, collaborators, releases.
 • Needs a token with write rights (classic: `repo`; fine-grained: Contents / Issues / Pull requests = Read and write) on the `github` connector.
"""
import base64
import json
import re
import time
from pathlib import Path

import httpx

from . import readconn, secretscan, vault
from .readconn import GH, _row, _scrub, _short

REPO = r"([\w.\-]{1,100}/[\w.\-]{1,100})"
REF = REPO + r"\s*#?\s*(\d{1,7})"
MAX_TEXT = 8000
MAX_FILE = 200_000
METHOD = {"merge": "merge", "squash": "squash", "rebase": "rebase"}
EVENT = {"approve": "APPROVE", "changes": "REQUEST_CHANGES", "comment": "COMMENT"}


def _call(method, url, headers, body=None, params=None):
    """The ONE network call of this module. Only api.github.com, only GET/POST/PUT/PATCH (no DELETE exists here). Replaced by a fake in tests."""
    if not url.startswith(GH + "/") or method not in ("GET", "POST", "PUT", "PATCH"):
        raise ValueError("host/method allowed na")
    r = httpx.request(method, url, headers=headers, params=params, json=body, timeout=40, follow_redirects=False)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text


def _hdr(row):
    sec = json.loads(vault.dec(row["secret_json"]) or "{}")
    return {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + sec.get("token", ""), "X-GitHub-Api-Version": "2022-11-28"}


def _err(row, st, body, what):
    msg = body.get("message") if isinstance(body, dict) else str(body)[:150]
    hint = ""
    if st in (401, 403):
        hint = " — token-e WRITE permission nai (classic: repo · fine-grained: Contents/Issues/Pull requests = Read and write)."
    elif st == 404:
        hint = " — repo/number thik nai, ba token-er oi repo-te access nai."
    elif st == 422:
        hint = " — GitHub data ta grohon kore ni (jemon branch ager theke ache, ba PR-e kono poriborton nai)."
    elif st in (405, 409):
        hint = " — ekhon kora jabe na (conflict / protected branch / required check baki)."
    return _scrub(row, f"{what}: HTTP {st} {_short(msg, 160)}{hint}")


def _secrets_in(*texts):
    for t in texts:
        f = secretscan.scan_text(t or "")
        if f:
            return f"⛔ Text-e secret mone hocche ({f[0][1]}, line {f[0][0]}) — kichu pathaini. Key/token soriye abar bolo."
    return ""


def _gate(ctx, action, repo, detail):
    """Permission prompt that shows EXACTLY what will happen. -> '' when allowed, else the refusal text."""
    if getattr(ctx, "unattended", False):
        return "⛔ GitHub-e likha shudhu tumi chat-e thakle hoy (scheduled/background kaje kokhono na)."
    if not ctx.need("api.write", f"github {action} {repo}", f"GitHub-e LIKHBO — {action} · {repo}\n{detail[:700]}"):
        return "⛔ Permission pai nai — GitHub-e kichu likhini."
    return ""


def _split(arg, sep=":"):
    """'owner/repo#12: text' -> ('owner/repo#12', 'text')"""
    head, _, tail = arg.partition(sep)
    return head.strip(), tail.strip()


def _ref(text):
    m = re.match(r"^\s*" + REF + r"\s*$", text or "")
    return (m.group(1), int(m.group(2))) if m else (None, None)


def _def_branch(row, repo):
    st, d = _call("GET", f"{GH}/repos/{repo}", _hdr(row))
    return (d.get("default_branch") or "main") if st == 200 and isinstance(d, dict) else None


def _sha(row, repo, branch):
    st, d = _call("GET", f"{GH}/repos/{repo}/git/ref/heads/{branch}", _hdr(row))
    return d["object"]["sha"] if st == 200 and isinstance(d, dict) and d.get("object") else None


# ------------------------------------------------------------------ actions
def issue_new(ctx, row, arg):
    head, tail = _split(arg)
    m = re.match(r"^\s*" + REPO + r"\s*$", head)
    title, _, body = tail.partition("|")
    title, body = title.strip(), body.strip()
    if not m or not title:
        return "Ovabe: `github issue new owner/repo: Title | body`"
    repo = m.group(1)
    bad = _secrets_in(title, body)
    if bad:
        return bad
    g = _gate(ctx, "issue new", repo, f"Title: {title}\n\n{body}")
    if g:
        return g
    st, d = _call("POST", f"{GH}/repos/{repo}/issues", _hdr(row), {"title": title[:250], "body": body[:MAX_TEXT]})
    return f"✅ Issue #{d['number']} khola holo — {repo}\n🔗 {d['html_url']}" if st == 201 and isinstance(d, dict) else _err(row, st, d, "Issue")


def comment(ctx, row, arg):
    head, text = _split(arg)
    repo, n = _ref(head)
    if not repo or not text:
        return "Ovabe: `github comment owner/repo#12: tomar kotha`"
    bad = _secrets_in(text)
    if bad:
        return bad
    g = _gate(ctx, "comment", f"{repo}#{n}", text)
    if g:
        return g
    st, d = _call("POST", f"{GH}/repos/{repo}/issues/{n}/comments", _hdr(row), {"body": text[:MAX_TEXT]})
    return f"✅ Comment dilam — {repo}#{n}\n🔗 {d['html_url']}" if st == 201 and isinstance(d, dict) else _err(row, st, d, "Comment")


def set_state(ctx, row, arg, state):
    head, text = _split(arg)
    repo, n = _ref(head)
    if not repo:
        return f"Ovabe: `github {'close' if state == 'closed' else 'reopen'} owner/repo#12`"
    bad = _secrets_in(text)
    if bad:
        return bad
    g = _gate(ctx, "close" if state == "closed" else "reopen", f"{repo}#{n}", text or "(kono comment nai)")
    if g:
        return g
    if text:
        st, d = _call("POST", f"{GH}/repos/{repo}/issues/{n}/comments", _hdr(row), {"body": text[:MAX_TEXT]})
        if st != 201:
            return _err(row, st, d, "Comment")
    st, d = _call("PATCH", f"{GH}/repos/{repo}/issues/{n}", _hdr(row), {"state": state})
    return f"✅ {repo}#{n} ekhon {state}\n🔗 {d['html_url']}" if st == 200 and isinstance(d, dict) else _err(row, st, d, "State")


def label(ctx, row, arg):
    head, text = _split(arg)
    repo, n = _ref(head)
    labels = [x.strip()[:50] for x in re.split(r"[,\n]", text) if x.strip()][:10]
    if not repo or not labels:
        return "Ovabe: `github label owner/repo#12: bug, urgent`"
    g = _gate(ctx, "label", f"{repo}#{n}", "Labels: " + ", ".join(labels))
    if g:
        return g
    st, d = _call("POST", f"{GH}/repos/{repo}/issues/{n}/labels", _hdr(row), {"labels": labels})
    return f"✅ Label dilam: {', '.join(labels)} — {repo}#{n}" if st == 200 else _err(row, st, d, "Label")


def branch(ctx, row, arg):
    m = re.match(r"^\s*" + REPO + r"\s+([\w./\-]{1,100})(?:\s+from\s+([\w./\-]{1,100}))?\s*$", arg)
    if not m:
        return "Ovabe: `github branch owner/repo new-name [from main]`"
    repo, name, base = m.group(1), m.group(2), m.group(3)
    if ".." in name or name.startswith(("/", "-")) or name.endswith((".lock", "/")):
        return "Branch-er naam thik na."
    g = _gate(ctx, "branch", repo, f"Notun branch `{name}` (from {base or 'default branch'})")
    if g:
        return g
    return _mk_branch(row, repo, name, base)


def _mk_branch(row, repo, name, base=None):
    base = base or _def_branch(row, repo)
    sha = _sha(row, repo, base) if base else None
    if not sha:
        return f"`{base}` branch pai nai — {repo} thik ache?"
    st, d = _call("POST", f"{GH}/repos/{repo}/git/refs", _hdr(row), {"ref": f"refs/heads/{name}", "sha": sha})
    return f"✅ Branch `{name}` banalam ({base} theke) — {repo}" if st == 201 else _err(row, st, d, "Branch")


def write_file(ctx, row, arg):
    m = re.match(r"^\s*" + REPO + r"\s+(\S+)(?:\s+on\s+([\w./\-]{1,100}))?\s*(?::(.*)|\s+from\s+(.+))\s*$", arg, re.S | re.I)
    if not m:
        return "Ovabe: `github write owner/repo path/file.py [on branch]: <content>` ba `… from C:\\file.py`"
    repo, raw, on, inline, src = m.group(1), m.group(2), m.group(3), m.group(4), (m.group(5) or "").strip().strip("\"'")
    path = raw.rstrip("/")
    if raw.startswith(("/", "\\")) or not path or ".." in path.replace("\\", "/").split("/") or len(path) > 200:
        return "File path thik na."
    if secretscan.BAD_FILES.search(path) and not secretscan.SAFE_ENV.search(path):
        return f"⛔ `{path}` secret-er file (.env/key) — GitHub-e kokhono commit korbo na."
    if src:
        p = Path(src).expanduser()
        if not p.is_file() or p.stat().st_size > MAX_FILE:
            return f"File nai ba onek boro (max 200 KB): {p}"
        if not ctx.need("files.read", str(p.parent), f"GitHub-e commit-er jonno {p.name} poRte"):
            return "⛔ File poRar permission pai nai."
        try:
            content = p.read_text(encoding="utf-8")
        except Exception:
            return "File text (utf-8) na — binary commit kora jay na."
    else:
        content = inline or ""
        content = re.sub(r"^[ \t]*\n", "", content, count=1) if re.match(r"^[ \t]*\n", content) else (content[1:] if content.startswith(" ") else content)
        content = re.sub(r"^```\w*\n(.*?)\n?```\s*$", r"\1", content, flags=re.S)
    if not content.strip() or len(content) > MAX_FILE:
        return "Content khali ba onek boro (max 200 KB)."
    bad = _secrets_in(content)
    if bad:
        return bad
    default = _def_branch(row, repo)
    if not default:
        return f"{repo} khuje pai nai ba token-er access nai."
    new_branch = not on
    target = on or "dreamos/" + time.strftime("%Y%m%d-%H%M%S")
    warn = []
    if target == default:
        warn.append(f"⚠ SOROSORI `{default}` (default branch) e commit hobe")
    if path.startswith(".github/workflows/"):
        warn.append("⚠ Eta CI workflow file — merge hole GitHub Actions-e code chalate pare")
    g = _gate(ctx, "write file", repo, "\n".join(warn + [f"File: {path}", f"Branch: {target}{' (notun, ' + default + ' theke)' if new_branch else ''}", f"Size: {len(content)} char", "---", content[:450]]))
    if g:
        return g
    if new_branch:
        r = _mk_branch(row, repo, target, default)
        if not r.startswith("✅"):
            return r
    st, cur = _call("GET", f"{GH}/repos/{repo}/contents/{path}", _hdr(row), params={"ref": target})
    body = {"message": f"{'Update' if st == 200 else 'Add'} {path} (via DreamOS)", "content": base64.b64encode(content.encode("utf-8")).decode(), "branch": target}
    if st == 200 and isinstance(cur, dict) and cur.get("sha"):
        body["sha"] = cur["sha"]
    elif st not in (404,):
        return _err(row, st, cur, f"{path} dekhte")
    st, d = _call("PUT", f"{GH}/repos/{repo}/contents/{path}", _hdr(row), body)
    if st not in (200, 201) or not isinstance(d, dict):
        return _err(row, st, d, "Commit")
    out = f"✅ `{path}` commit holo — {repo} · branch `{target}`\n🔗 {d.get('commit', {}).get('html_url', '')}"
    if new_branch:
        out += f"\n\nEkhon PR khulte: `github pr new {repo} {target} -> {default}: Title | body`"
    return out


def pr_new(ctx, row, arg):
    m = re.match(r"^\s*" + REPO + r"\s+([\w./\-]{1,100})\s*(?:->|→|to)\s*([\w./\-]{1,100})(\s+draft)?\s*:(.*)$", arg, re.S | re.I)
    if not m:
        return "Ovabe: `github pr new owner/repo feature -> main [draft]: Title | body`"
    repo, head, base, draft = m.group(1), m.group(2), m.group(3), bool(m.group(4))
    title, _, body = m.group(5).partition("|")
    title, body = title.strip(), body.strip()
    if not title:
        return "PR-er Title likho."
    bad = _secrets_in(title, body)
    if bad:
        return bad
    g = _gate(ctx, "pr new", repo, f"{head} → {base}{' (draft)' if draft else ''}\nTitle: {title}\n\n{body}")
    if g:
        return g
    st, d = _call("POST", f"{GH}/repos/{repo}/pulls", _hdr(row), {"title": title[:250], "head": head, "base": base, "body": body[:MAX_TEXT], "draft": draft})
    return f"✅ PR #{d['number']} khola holo ({head} → {base})\n🔗 {d['html_url']}" if st == 201 and isinstance(d, dict) else _err(row, st, d, "PR")


def review(ctx, row, arg):
    head, text = _split(arg)
    m = re.match(r"^\s*" + REPO + r"\s*#?\s*(\d{1,7})\s+(approve|changes|comment)\s*$", head, re.I)
    if not m:
        return "Ovabe: `github review owner/repo#9 approve|changes|comment: kotha`"
    repo, n, kind = m.group(1), int(m.group(2)), m.group(3).lower()
    if kind != "approve" and not text:
        return "changes/comment-e kotha likho."
    bad = _secrets_in(text)
    if bad:
        return bad
    g = _gate(ctx, f"review {kind}", f"{repo}#{n}", text or "(kono kotha nai)")
    if g:
        return g
    st, d = _call("POST", f"{GH}/repos/{repo}/pulls/{n}/reviews", _hdr(row), {"event": EVENT[kind], "body": text[:MAX_TEXT]})
    return f"✅ Review dilam ({kind}) — {repo}#{n}\n🔗 {d.get('html_url', '')}" if st == 200 and isinstance(d, dict) else _err(row, st, d, "Review")


def merge(ctx, row, arg):
    m = re.match(r"^\s*" + REF + r"((?:\s+(?:merge|squash|rebase|anyway))*)\s*$", arg, re.I)
    if not m:
        return "Ovabe: `github merge owner/repo#9 [merge|squash|rebase] [anyway]`"
    repo, n, opts = m.group(1), int(m.group(2)), m.group(3).lower().split()
    method = next((METHOD[o] for o in opts if o in METHOD), "merge")
    anyway = "anyway" in opts
    h = _hdr(row)
    st, pr = _call("GET", f"{GH}/repos/{repo}/pulls/{n}", h)
    if st != 200 or not isinstance(pr, dict):
        return _err(row, st, pr, f"{repo}#{n}")
    if pr.get("merged"):
        return f"{repo}#{n} agei merge hoye gese."
    if pr.get("state") != "open":
        return f"{repo}#{n} bondho (closed) — merge kora jay na."
    if pr.get("draft"):
        return f"{repo}#{n} ekhono DRAFT — age 'ready for review' koro, tarpor merge."
    if pr.get("mergeable") is False or pr.get("mergeable_state") == "dirty":
        return f"⛔ {repo}#{n}-e merge conflict ache — age conflict thik koro."
    sha = pr["head"]["sha"]
    st, cs = _call("GET", f"{GH}/repos/{repo}/commits/{sha}/check-runs", h, params={"per_page": 50})
    runs = cs.get("check_runs", []) if st == 200 and isinstance(cs, dict) else []
    failed = [r["name"] for r in runs if r.get("conclusion") in ("failure", "timed_out", "cancelled", "action_required")]
    running = [r["name"] for r in runs if r.get("status") != "completed"]
    if failed and not anyway:
        return f"⛔ CI fail kore ache: {', '.join(failed[:5])}. Tao merge korte chaile: `github merge {repo}#{n} anyway`"
    if running and not anyway:
        return f"⏳ CI ekhono cholche: {', '.join(running[:5])}. Shesh hole abar bolo (ba `anyway`)."
    ci = "CI: " + (f"❌ {len(failed)} fail (anyway)" if failed else f"✅ {len(runs)} check pass" if runs else "kono check nai")
    g = _gate(ctx, f"MERGE ({method})", f"{repo}#{n}", f"{pr['title']}\n{pr['head']['ref']} → {pr['base']['ref']} · {pr.get('commits', '?')} commit, +{pr.get('additions', '?')}/-{pr.get('deletions', '?')}\n{ci}\nCommit: {sha[:8]}\n⚠ Merge fire neya jay na (revert PR lagbe).")
    if g:
        return g
    st, d = _call("PUT", f"{GH}/repos/{repo}/pulls/{n}/merge", h, {"merge_method": method, "sha": sha})
    return f"✅ Merge hoyeche ({method}) — {repo}#{n} → {pr['base']['ref']}\n{ci}" if st == 200 and isinstance(d, dict) and d.get("merged") else _err(row, st, d, "Merge")


# ------------------------------------------------------------------ commands
RX = re.compile(r"^\s*github\s+(issue\s+new|comment|close|reopen|label|branch|write|commit|pr\s+new|pull\s+new|review|merge)\b\s*(.*)$", re.I | re.S)
KEY = {"issue new": "issue", "comment": "comment", "close": "close", "reopen": "reopen", "label": "label", "branch": "branch", "write": "write", "commit": "write",
       "pr new": "pr", "pull new": "pr", "review": "review", "merge": "merge"}


def detect(text):
    t = (text or "").strip()
    if len(t) > 12_000:
        return None
    m = RX.match(t)
    if not m:
        return None
    return ("ghwrite", KEY[re.sub(r"\s+", " ", m.group(1).lower())], m.group(2).strip())


def run(ctx, sub, arg):
    row, miss = _row(ctx, "github", "token (WRITE permission shoho) dao")
    if miss:
        return miss
    try:
        return {"issue": issue_new, "comment": comment, "label": label, "branch": branch, "write": write_file, "pr": pr_new, "review": review, "merge": merge}[sub](ctx, row, arg) \
            if sub not in ("close", "reopen") else set_state(ctx, row, arg, "closed" if sub == "close" else "open")
    except httpx.HTTPError as e:
        return f"GitHub-e connect hoy ni: {type(e).__name__}"
    except Exception as e:
        return _scrub(row, f"GitHub write fail: {type(e).__name__}: {str(e)[:150]}")
