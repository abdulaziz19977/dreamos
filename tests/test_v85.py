import json
import time

from app import benchmark, db, exporter, phone, replydraft, trackers


class Ctx:
    def __init__(self, ws_id=0, allow=True):
        self.ws_id, self.unattended, self.allow, self.asked = ws_id, False, allow, []

    def need(self, scope, target, why=""):
        self.asked.append((scope, target))
        return self.allow

    def log(self, m):
        pass


# ---------------------------------------------------------------- reply drafts
def test_classify_and_language():
    assert replydraft.classify("apnar software-er dam koto?")[0] == "price"
    assert replydraft.classify("amar license key pai nai")[0] == "licence"
    assert replydraft.classify("I want a demo please")[0] == "demo"
    assert replydraft.classify("refund chai, apnara protarona korecho")[0] == "refund"          # sensitive beats complaint
    assert replydraft.classify("I will go to the police and a lawyer")[0] == "legal"
    assert replydraft.classify("blah")[0] == "general"
    assert replydraft.language("আপনার দাম কত?") == "Bangla"
    assert replydraft.language("apni kobe kaj korben") == "Banglish"
    assert replydraft.language("How much is it?") == "English"


def test_detect_reply():
    assert replydraft.detect("draft reply: koto dam") == ("reply_draft", "koto dam", "")
    assert replydraft.detect("draft reply whatsapp: koto dam") == ("reply_draft", "koto dam", "whatsapp")
    assert replydraft.detect("draft reply WA - hi") == ("reply_draft", "hi", "whatsapp")
    assert replydraft.detect("draft something") is None


def test_draft_template_when_no_ai_and_flags_sensitive():
    out = replydraft.draft(Ctx(95), "amar taka ferot chai, ami refund chai", "", None)
    assert "⚠️" in out and "[fill:" in out and "pathai ni" in out
    out = replydraft.draft(Ctx(95), "koto dam?", "email", None)
    assert "price" in out and "⚠️ Sensitive" not in out


def test_draft_uses_docs_facts_and_ai():
    from app import docs
    docs.ensure()
    db.x("DELETE FROM doc_chunks WHERE ws_id=96")
    db.x("INSERT INTO doc_chunks(ws_id, source, chunk) VALUES(96,'price.txt','DreamSchool price: 12000 taka per year, includes support.')")
    seen = {}

    def llm(ws, sys_, usr, task):
        seen["usr"], seen["sys"] = usr, sys_
        return "SHORT: DreamSchool 12000 taka/year.\nFRIENDLY: ...\nFORMAL: ... [fill: demo link]"
    out = replydraft.draft(Ctx(96), "DreamSchool price koto?", "", llm)
    assert "12000 taka per year" in seen["usr"] and "Banglish" in seen["sys"]
    assert "[fill: demo link]" in out and "Boshate hobe" in out and "docs add" not in out


# ---------------------------------------------------------------- export
def test_export_detect():
    assert exporter.detect("export leads") == ("export", "leads", "xlsx")
    assert exporter.detect("export invoices csv") == ("export", "invoices", "csv")
    assert exporter.detect("export all to xlsx") == ("export", "all", "xlsx")
    assert exporter.detect("export licence") == ("export", "licences", "xlsx")
    assert exporter.detect("export the world") is None


def _seed(ws):
    trackers.ensure()
    db.x("DELETE FROM records WHERE ws_id=?", (ws,))
    trackers.lead_add(ws, "Karim", "wants demo")
    trackers.licence_add(ws, "DreamCart", "Rahim", "5000", "2026-12-31")


def test_export_xlsx_roundtrip():
    import openpyxl
    ws = 97
    _seed(ws)
    c = Ctx(ws)
    out = exporter.run(c, "all", "xlsx")
    assert "Export ready" in out and ("files.write", "exports") in c.asked
    path = out.split("[[path:")[1].split("]]")[0]
    wb = openpyxl.load_workbook(path)
    assert set(wb.sheetnames) >= {"leads", "licences", "invoices"}
    lic = list(wb["licences"].iter_rows(values_only=True))
    assert lic[0][1] == "Product" and lic[1][1] == "DreamCart" and lic[1][3] == 5000.0          # amount is a real number
    assert wb["leads"].freeze_panes == "A2"
    assert exporter.run(Ctx(ws, allow=False), "leads", "xlsx") == "DENIED"
    assert "Ki export korbo" in exporter.run(c, "nonsense", "xlsx")


def test_export_csv_and_empty():
    ws = 98
    trackers.ensure()
    db.x("DELETE FROM records WHERE ws_id=?", (ws,))
    assert "kono data nei" in exporter.run(Ctx(ws), "leads", "xlsx")
    _seed(ws)
    out = exporter.run(Ctx(ws), "licences", "csv")
    p = out.split("[[path:")[1].split("]]")[0]
    assert p.endswith(".csv") and "DreamCart" in open(p, encoding="utf-8-sig").read()


# ---------------------------------------------------------------- benchmark
def test_benchmark_all_routes_ok_and_tracks_history():
    from app import agent
    db.x("DELETE FROM bench_hist") if db.q("SELECT name FROM sqlite_master WHERE name='bench_hist'") else None
    out = benchmark.run(None, agent.detect)
    assert "✅ Shob command thik" in out, out
    out2 = benchmark.run(None, agent.detect)
    assert "ager run" in out2 and "Notun bhanga" not in out2
    assert "Benchmark history" in benchmark.history()


def test_benchmark_catches_a_stolen_command():
    from app import agent
    benchmark.run(None, agent.detect)

    def stealing(text):
        if text == "digest":
            return ("something_else",)
        return agent.detect(text)
    out = benchmark.run(None, stealing)
    assert "❌ `digest`" in out and "Notun bhanga" in out and "something_else" in out


def test_benchmark_survives_a_crashing_detect():
    def boom(text):
        raise ValueError("x")
    res, ms = benchmark.run_cases(boom, [("digest", "digest"), ("hello", None)])
    assert res[0][2].startswith("ERROR") and not res[0][3] and not res[1][3]


def test_benchmark_detect():
    assert benchmark.detect("benchmark") == ("benchmark",)
    assert benchmark.detect("benchmark history") == ("benchmark_history",)
    assert benchmark.detect("benchmark my laptop") is None


# ---------------------------------------------------------------- phone
def test_phone_data_shape():
    d = phone.data(1, [{"id": "abc", "pending": {"label": "Write files", "risk": "medium", "why": "x" * 500}, "text": "do it"}])
    assert {c["k"] for c in d["cards"]} >= {"queue", "leads", "cost", "sites"}
    assert d["waiting"][0]["id"] == "abc" and len(d["waiting"][0]["why"]) == 200
    assert any(q["cmd"] == "digest" for q in d["quick"])
    assert "unpaid_n" in d["money"]
    json.dumps(d)


def test_phone_page_and_api():
    from fastapi.testclient import TestClient
    from app import main
    c = TestClient(main.app)
    r = c.get("/m")
    assert r.status_code == 200 and "viewport" in r.text and "/api/phone" in r.text
    assert c.get("/api/phone").status_code == 401                      # token required
    r = c.get("/api/phone?ws=1", headers={"x-token": main.TOKEN})
    assert r.status_code == 200 and "cards" in r.json()
