import json
import pytest
from app import db
from app.tools import meta


class Ctx:
    ws_id = 1
    def __init__(self, ok=True): self.ok = ok; self.asked = []
    def need(self, scope, target, why): self.asked.append(scope); return self.ok


class FakeResp:
    def __init__(self, d, code=200): self._d, self.status_code, self.text = d, code, json.dumps(d)
    def json(self): return self._d


@pytest.fixture
def calls(monkeypatch):
    log = []
    def fake_post(url, data=None, files=None, timeout=0):
        log.append((url, dict(data or {}), files))
        if url.endswith("/adimages"):
            return FakeResp({"images": {"x.png": {"hash": "HASH1"}}})
        return FakeResp({"id": "ID" + str(len(log))})
    monkeypatch.setattr(meta.httpx, "post", fake_post)
    db.set_setting("meta_token", "TOK")
    return log


def test_full_chain_all_paused(calls, tmp_path):
    img = tmp_path / "x.png"; img.write_bytes(b"\x89PNG")
    c = Ctx()
    out = meta.create_draft(c, "123", "Rahim", "OUTCOME_TRAFFIC", 50000, page_id="999", link="https://x.com",
                            copy={"message": "hi", "headline": "H", "cta": "SHOP_NOW"}, image_path=str(img))
    assert "Ad ID" in out and c.asked == ["ads.draft"]
    paths = [u.split("/", 4)[-1] for u, _, _ in calls]
    assert paths == ["act_123/campaigns", "act_123/adsets", "act_123/adimages", "act_123/adcreatives", "act_123/ads"]
    for url, data, _ in calls:
        if url.split("/")[-1] in ("campaigns", "adsets", "ads"):
            assert data["status"] == "PAUSED"
        assert "ACTIVE" not in json.dumps(data)
    adset = calls[1][1]; assert adset["campaign_id"] == "ID1" and adset["daily_budget"] == 50000


def test_partial_without_page(calls):
    out = meta.create_draft(Ctx(), "act_123", "N")
    assert "Ad set" in out and "baki" in out and len(calls) == 2


def test_guard_blocks_active(calls):
    with pytest.raises(meta.MetaError):
        meta._post(1, "act_1/campaigns", {"status": "ACTIVE"})


def test_denied(calls):
    assert meta.create_draft(Ctx(False), "1", "N") == "DENIED" and not calls


def test_per_workspace_token(calls):
    db.set_setting_ws(7, "meta_token", "CLIENT7")
    class C7(Ctx): ws_id = 7
    meta.create_draft(C7(), "1", "N")
    assert calls[0][1]["access_token"] == "CLIENT7"
