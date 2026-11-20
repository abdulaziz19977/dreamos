import os, tempfile
os.environ.setdefault("DREAMOS_DATA", tempfile.mkdtemp(prefix="dreamos_test_"))
from app import db
db.init()
import pytest


@pytest.fixture(autouse=True)
def _clean_keys():
    """Never leak API keys between tests (a stray key would make a test call the real network)."""
    db.x("DELETE FROM settings WHERE key LIKE 'key_%' OR key LIKE '%:key_%' OR key='meta_token'")
    db.set_setting("ship_engine", "dreamos")      # never start the real Claude Code CLI from tests
    db.set_setting("sys_verify", "0")             # no real app start / Lighthouse / scanners unless a test turns it on
    db.set_setting("verify_websites", "0")
    db.set_setting("llm_cache", "off")            # tests that need the cache turn it on themselves
    db.set_setting("auto_learn", "0")             # auto-memory is on by default in the app; tests that exercise it turn it on
    db.set_setting("mistake_ai", "0")             # no background AI post-mortems from tests
    db.set_setting("chat_web", "off")             # no live web lookups from tests (they would hit the network)
    db.set_setting("bandit_routing", "off")       # Thompson sampling is random; tests that exercise it turn it on themselves
    yield


@pytest.fixture(autouse=True)
def _reset_local():
    db.x("DELETE FROM settings WHERE key IN ('local_enabled','local_kind','model_local','model_local_vision','trained_model')")
    from app import learn
    learn._down_until = 0.0
    yield
