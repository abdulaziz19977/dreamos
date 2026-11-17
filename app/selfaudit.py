"""Proactive self-audit — DreamOS checks Noman's own work for problems before he asks: the last project it built (lint + dependency
CVEs + raw-code-on-page), his registered sites (security headers + PageSpeed), and the computer's health. Read-only; it reports and,
run as a weekly routine, alerts only when something is actually wrong. It never changes anything by itself."""
import time
from pathlib import Path


def _targets(ws_id):
    projects, sites = [], []
    try:
        from . import followup
        lp = followup.last(ws_id)
        if lp and Path(lp["path"]).is_dir():
            projects.append(lp["path"])
    except Exception:
        pass
    try:
        from . import projects as _pj
        ws = _pj.get(ws_id)
        if ws and ws.get("folder") and Path(ws["folder"]).expanduser().is_dir():
            f = str(Path(ws["folder"]).expanduser())
            if f not in projects:
                projects.append(f)
    except Exception:
        pass
    try:
        from . import siteguard
        for s in siteguard.sites()[:4]:
            url = (s.get("urls") or [None])[0] or (("https://" + s["host"]) if s.get("host") else None)
            if url:
                sites.append((s["name"], url))
    except Exception:
        pass
    return projects[:2], sites[:3]


def audit(ws_id, deep=False):
    """-> (findings, report_text). findings: list of (severity, area, text). deep=True also runs PageSpeed (slower/network)."""
    from . import agentskills
    findings = []
    lines = []

    # 1) code projects + 2) live sites — all checks run in PARALLEL (read-only, safe) so a big audit is fast
    projects, sites = _targets(ws_id)
    from . import parallel, db

    def _project(folder):
        name, out = Path(folder).name, []
        try:
            ds = agentskills.dep_scan(folder)
            if ds.startswith("🔴"):
                out.append(("high", "dependency", f"{name}: {ds.splitlines()[0]}"))
        except Exception:
            pass
        try:
            lt = agentskills.lint(folder)
            if lt.startswith("🟠"):
                out.append(("medium", "code", f"{name}: {lt.splitlines()[0]}"))
        except Exception:
            pass
        try:
            from .tools import sitecheck
            if any(Path(folder).glob("*.html")):
                issues, _ = sitecheck.static_check(folder)
                if [i for i in issues if "code / object" in i]:
                    out.append(("high", "page", f"{name}: page-e kacha code/object dekhacche"))
        except Exception:
            pass
        return out

    def _site(ns):
        name, url = ns
        out = []
        try:
            sh = agentskills.security_headers(url)
            if sh.startswith("🟠"):
                out.append(("medium", "security", f"{name}: {sh.splitlines()[0].replace('🟠 ', '')}"))
        except Exception:
            pass
        if deep:
            try:
                ps = agentskills.pagespeed(url, db.get_setting("key_pagespeed"))
                if ps.startswith("🔴"):
                    out.append(("medium", "speed", f"{name}: {ps.splitlines()[0].replace('🔴 ', '')}"))
            except Exception:
                pass
        return out

    for _it, res in parallel.pmap(_project, projects) + parallel.pmap(_site, sites):
        if isinstance(res, list):
            findings.extend(res)

    # 3) computer health
    try:
        from . import pcdoctor
        r = pcdoctor.check("all")
        if pcdoctor.has_data(r):
            probs = pcdoctor.problems(r)
            for sev, text, _fix in probs:
                if sev in ("critical", "high"):
                    findings.append((sev, "pc", text))
    except Exception:
        pass

    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings.sort(key=lambda x: order.get(x[0], 9))
    if not findings:
        checked = f"{len(projects)} project, {len(sites)} site, computer"
        return findings, f"✅ Self-audit: boro kono problem pai ni ({checked} check korlam)."
    icon = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}
    head = f"🔎 Self-audit: {len(findings)} ta jinish dekhar moto:"
    lines = [f"{icon.get(s, '•')} [{area}] {t}" for s, area, t in findings]
    tips = "\n\nThik korte: project-er jonno `security <folder>: full check` / `code <folder>: fix`, site-er jonno `seo: <site>`, computer-er jonno `pc check`."
    return findings, head + "\n" + "\n".join(lines) + tips


def run(ctx, deep=False):
    ws_id = getattr(ctx, "ws_id", 0)
    _, report = audit(ws_id, deep=deep)
    return report


def scheduled(ws_id, notify):
    """Weekly routine entry: audit and alert ONLY if there are real problems."""
    findings, report = audit(ws_id, deep=True)
    serious = [f for f in findings if f[0] in ("critical", "high")]
    if serious and notify:
        notify("🔎 DreamOS self-audit: problem pawa gelo", "\n".join(f"{s.upper()} [{a}] {t}" for s, a, t in serious[:6]) + "\nDreamOS-e `self audit` likho.")
    return report


def detect(text):
    import re
    if re.match(r"^\s*(self\s*audit|selfaudit|problem\s*khoj\w*|problem\s*ache\s*ki|shob\s*thik\s*ache\s*ki|kono\s*problem\s*ache\s*ki|system\s*check)\s*$", text, re.I):
        return ("self_audit",)
    return None
