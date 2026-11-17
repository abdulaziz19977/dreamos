"""Spelling-mistake tolerance: typo'd commands still work, but only when the correction yields a real command."""
import pytest
from app import fuzzy, agent


@pytest.mark.parametrize("typo,canon", [
    ("pc chek", "pc check"),
    ("self adit", "self audit"),
    ("instal: vlc", "install: vlc"),
    ("trase last", "trace last"),
    ("secrity ~/app: full check", "security ~/app: full check"),
    ("bujao ~/x", "bujhao ~/x"),
    ("softwre update", "software update"),
])
def test_correct_fixes_command_words(typo, canon):
    assert fuzzy.correct(typo) == canon


def test_resolve_only_when_it_yields_a_command():
    it, c = fuzzy.resolve("self adit", agent.detect)
    assert it == ("self_audit",) and c == "self audit"
    # gibberish that does not become a command is left alone
    it, c = fuzzy.resolve("random kichu ekta lekha", agent.detect)
    assert it is None and c == "random kichu ekta lekha"


def test_correct_leaves_normal_text_mostly_alone():
    # a normal sentence's non-command words are not mangled (only close command words change)
    out = fuzzy.correct("ami kemon achi bolo")
    assert "ami" in out and "kemon" in out          # not turned into commands


def test_does_not_touch_already_valid_command():
    it, c = fuzzy.resolve("seo: shopnowbd.net", agent.detect)
    assert it is None and c == "seo: shopnowbd.net"  # already valid → untouched
