import os, tempfile
os.environ.setdefault("DREAMOS_DATA", tempfile.mkdtemp(prefix="dreamos_test_"))
from app import db
db.init()
import pytest


@pytest.fixture(autouse=True)
def _clean_keys():
    """Never leak API keys between tests (a stray key would make a test call the real network)."""
    db.x("DELETE FROM settings WHERE key LIKE 'key_%' OR key LIKE '%:key_%' OR key='meta_token'")
    yield
