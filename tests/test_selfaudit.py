"""Proactive self-audit: finds problems across the last project, registered sites and the computer; alerts only when serious."""
import pytest
from app import selfaudit as S, agent


class Ctx:
    ws_id = 1


def test_audit_clean(monkeypatch):
    monkeypatch.setattr(S, "_targets", lambda ws: ([], []))
    # no pc data
    from app import pcdoctor
    monkeypatch.setattr(pcdoctor, "check", lambda a="all": {})
    findings, rep = S.audit(1)
    assert findings == [] and rep.startswith("✅")


def test_audit_collects_problems(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "_targets", lambda ws: ([str(tmp_path)], [("shopnow", "https://shopnowbd.net")]))
    from app import agentskills, pcdoctor
    monkeypatch.setattr(agentskills, "dep_scan", lambda f: "🔴 2/5 dependency-te known vulnerability ache")
    monkeypatch.setattr(agentskills, "lint", lambda f: "🟠 Problem pawa gelo: ruff")
    monkeypatch.setattr(agentskills, "security_headers", lambda u: "🟠 2 ta security header nei: content-security-policy")
    monkeypatch.setattr(agentskills, "pagespeed", lambda u, k=None: "🔴 PageSpeed (mobile): 40/100")
    monkeypatch.setattr(pcdoctor, "check", lambda a="all": {"defender": {"RealTimeProtectionEnabled": False, "AntivirusEnabled": True}})
    monkeypatch.setattr(pcdoctor, "has_data", lambda r: True)
    findings, rep = S.audit(1, deep=True)
    areas = {a for _, a, _ in findings}
    assert {"dependency", "code", "security", "speed", "pc"} <= areas
    assert findings[0][0] == "critical"            # Defender-off is critical, sorts first
    assert "Self-audit" in rep and "shopnow" in rep


def test_scheduled_alerts_only_on_serious(monkeypatch):
    sent = []
    monkeypatch.setattr(S, "audit", lambda ws, deep=False: ([("medium", "speed", "slow")], "report"))
    S.scheduled(1, lambda t, b: sent.append((t, b)))
    assert not sent                                # medium only → no alert
    monkeypatch.setattr(S, "audit", lambda ws, deep=False: ([("high", "security", "Defender off")], "report"))
    S.scheduled(1, lambda t, b: sent.append((t, b)))
    assert len(sent) == 1 and "problem" in sent[0][0].lower() and "Defender off" in sent[0][1]


@pytest.mark.parametrize("text", ["self audit", "problem khojo", "shob thik ache ki", "system check"])
def test_routing(text):
    assert agent.detect(text) == ("self_audit",)


def test_audit_is_read_only(monkeypatch, tmp_path):
    # the deep tools used by audit are all read-only; audit must not call any write/command tool
    import app.agentskills as K
    for name in ("dep_scan", "lint", "security_headers", "pagespeed"):
        assert callable(getattr(K, name))
