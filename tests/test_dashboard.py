"""Project dashboard: aggregates projects, sites, queue, runs, health — read-only."""
import pytest
from app import dashboard as D, agent, db


def test_data_shape(monkeypatch):
    monkeypatch.setattr(db, "q", lambda sql, args=(), one=False: (
        [{"id": 1, "name": "ShopNow", "kind": "own", "client": None, "folder": "/x"},
         {"id": 2, "name": "ClientA", "kind": "client", "client": "Acme", "folder": None}] if "FROM workspaces" in sql
        else ({"c": 3} if "COUNT(*) c FROM runs" in sql else
              ({"c": 2} if "agent_queue" in sql else
               ({"text": "did seo", "status": "done", "ts": 1000} if "FROM runs WHERE ws_id" in sql else
                ({"name": "agent_queue"} if "sqlite_master" in sql else None))))))
    from app import siteguard, wpagent, pcdoctor
    monkeypatch.setattr(siteguard, "sites", lambda: [{"name": "shopnow", "urls": ["https://shopnowbd.net"]}])
    monkeypatch.setattr(wpagent, "_sites", lambda: [{"name": "shop", "url": "https://x.com"}])
    monkeypatch.setattr(pcdoctor, "history", lambda: [{"score": 88}])
    d = D.data()
    assert len(d["projects"]) == 2
    assert d["projects"][0]["runs"] == 3 and d["projects"][0]["pending"] == 2
    assert d["wp_sites"][0]["name"] == "shop" and d["guard_sites"][0]["name"] == "shopnow"
    assert d["pc_health"] == 88


def test_text_summary(monkeypatch):
    monkeypatch.setattr(D, "data", lambda ws=None: {
        "projects": [{"name": "ShopNow", "kind": "own", "client": None, "runs": 5, "pending": 1, "last": "seo", "last_status": "done", "last_ts": 1000},
                     {"name": "ClientA", "kind": "client", "client": "Acme", "runs": 2, "pending": 0, "last": "", "last_ts": 0}],
        "wp_sites": [{"name": "shop", "url": "x"}], "guard_sites": [{"name": "sg", "url": "y"}], "pc_health": 90, "generated": 1})
    t = D.text()
    assert "2 (1 nijer, 1 client)" in t and "ShopNow" in t and "Acme" in t
    assert "WordPress" in t and "PC health: 90" in t and "1 ta pending" in t


@pytest.mark.parametrize("text", ["dashboard", "overview", "project gula", "status board"])
def test_routing(text):
    assert agent.detect(text) == ("dashboard",)
