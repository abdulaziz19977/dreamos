"""Business trackers: licences/sales, leads (CRM), invoice drafts — stored in DreamOS, invoices are drafts only."""
import pytest
from app import trackers as T, agent, db


@pytest.fixture(autouse=True)
def clean():
    T.ensure()
    db.x("DELETE FROM records WHERE ws_id=888")
    yield
    db.x("DELETE FROM records WHERE ws_id=888")


def test_licences():
    assert "Kono licence" in T.licences(888)
    T.licence_add(888, "DreamRank", "Acme", "2000", "2027-01-01")
    T.licence_add(888, "DreamLMS", "Beta", "3000", "")
    out = T.licences(888)
    assert "DreamRank" in out and "Acme" in out and "5000" in out      # income total


def test_leads_crm():
    r = T.lead_add(888, "Rahim", "wants Gulf course")
    rid = int(r.split("#")[1].split(":")[0])
    T.lead_note(888, rid, "called, interested")
    T.lead_stage(888, rid, "won")
    assert "WON" in T.leads(888) and "Rahim" in T.leads(888)
    show = T.lead_show(888, rid)
    assert "called, interested" in show and "won" in show
    assert T.counts(888)["leads_won"] == 1


def test_quotation_is_draft():
    out = T.invoice_draft(888, "Acme", "5000", "plugin setup", "Quotation")
    assert "DLIT-" in out and "Acme" in out and "Draft" in out and "DreamLance IT" in out and "5000" in out


def test_counts():
    T.licence_add(888, "X", "Y")
    T.lead_add(888, "Z")
    c = T.counts(888)
    assert c["licences"] == 1 and c["leads"] == 1


@pytest.mark.parametrize("text,want0", [
    ("licence add DreamRank Acme 2000", "lic_add"),
    ("licences", "lic_list"),
    ("lead add Rahim: note", "lead_add"),
    ("lead note 2: x", "lead_note"),
    ("lead stage 2 won", "lead_stage"),
    ("leads", "lead_list"),
    ("quote Acme 5000 for setup", "quote"),
])
def test_routing(text, want0):
    assert agent.detect(text)[0] == want0
