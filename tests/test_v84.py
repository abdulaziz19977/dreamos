import json
import subprocess

from app import arabic, changelog, db, invoicepdf, pluginrelease, reconcile, trackers


class Ctx:
    def __init__(self, ws_id=0, allow=True):
        self.ws_id, self.unattended, self.allow, self.asked = ws_id, False, allow, []

    def need(self, scope, target, why=""):
        self.asked.append((scope, target))
        return self.allow

    def log(self, m):
        pass


# ---------------------------------------------------------------- arabic
def _reset_ar(ws=71):
    arabic.ensure()
    db.x("DELETE FROM arabic_seen WHERE ws_id=?", (ws,))


def test_arabic_detect():
    assert arabic.detect("arabic coffee 5") == ("arabic", "coffee", 5, True)
    assert arabic.detect("arabic words food") == ("arabic", "food", 10, True)
    assert arabic.detect("arabic seen") == ("arabic_seen",)
    assert arabic.detect("arabic reset") == ("arabic_reset",)
    assert arabic.detect("arabic starter 4") == ("arabic", "", 4, False)
    assert arabic.detect("arabic is a language that I really want to learn properly") is None


def test_fix_roman_only_3_and_7_digits():
    assert arabic.fix_roman("5alas 9a7 6ayyib 8ali") == "khalas sa7 tayyib ghali"
    assert arabic.fix_roman("3afwan") == "3afwan"
    assert arabic.fix_roman("ma2na") == "mana"


def test_starter_set_is_valid():
    keys = set()
    for e, ar, roman, en, _topic in arabic.STARTER:
        assert arabic.has_harakat(ar), ar
        assert roman.lower() == arabic.fix_roman(roman), roman
        assert not any(d in roman for d in "245689"), roman
        k = arabic.key_of(ar)
        assert k not in keys, f"duplicate {ar}"
        keys.add(k)
    assert len(arabic.STARTER) >= 30


def test_clean_item_rejects_bare_arabic_and_mixed():
    ok = arabic.clean_item({"emoji": "☕", "ar": "قَهْوَة", "roman": "gahwa", "en": "coffee"})
    assert ok and ok["reel"] == ""
    assert arabic.clean_item({"ar": "قهوة", "roman": "gahwa", "en": "coffee"}) is None          # no harakat
    assert arabic.clean_item({"ar": "قَهْوَة coffee", "roman": "gahwa", "en": "coffee"}) is None  # latin inside Arabic
    assert arabic.clean_item({"ar": "قَهْوَة", "roman": "", "en": "coffee"}) is None


def test_generate_starter_no_repeat_across_calls():
    _reset_ar()
    seen_all = []
    for _ in range(3):
        items, _n = arabic.generate(71, "daily", 10, None, use_ai=False)
        assert len(items) == 10
        arabic.mark(71, items, "daily")
        seen_all += [arabic.key_of(i["ar"]) for i in items]
    assert len(seen_all) == len(set(seen_all)) == 30


def test_generate_with_fake_ai_filters_seen_and_fixes_digits():
    _reset_ar()
    arabic.mark(71, [{"ar": "قَهْوَة", "roman": "gahwa", "en": "coffee"}], "food")

    def llm(ws, sys_, usr, task):
        assert "already used" in usr
        return json.dumps([
            {"emoji": "☕", "ar": "قَهْوَة", "roman": "gahwa", "en": "coffee", "reel": "x"},          # seen -> dropped
            {"emoji": "🍵", "ar": "شَاي", "roman": "shaay", "en": "tea", "reel": "Say shaay!"},
            {"emoji": "🫘", "ar": "خُبْز", "roman": "5ubz", "en": "bread", "reel": "Bread time"},     # 5 -> kh
        ])
    items, notes = arabic.generate(71, "food", 2, llm)
    assert [i["roman"] for i in items] == ["shaay", "khubz"]
    assert notes == []


def test_generate_falls_back_to_starter_when_ai_short():
    _reset_ar()
    items, notes = arabic.generate(71, "greetings", 5, lambda *a: "not json")
    assert len(items) == 5 and any("starter" in n for n in notes)


def test_run_writes_file_and_tracks():
    _reset_ar()
    out = arabic.run(Ctx(71), "greetings", 5, None, use_ai=False)
    assert "[[path:" in out and "3 = ع, 7 = ح" in out
    assert "5 ta" in arabic.seen_text(71) or "5 ta word" in arabic.seen_text(71)
    assert "khali" in arabic.reset(71)
    assert "use hoy ni" in arabic.seen_text(71)


# ---------------------------------------------------------------- changelog
def _git_repo(tmp_path, msgs):
    r = str(tmp_path)
    subprocess.run(["git", "init", "-q", r], check=True)
    for i, m in enumerate(msgs):
        (tmp_path / f"f{i}.txt").write_text(str(i))
        subprocess.run(["git", "-C", r, "add", "-A"], check=True)
        subprocess.run(["git", "-C", r, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", m], check=True)
    return r


def test_classify():
    assert changelog.classify("feat(ui): add dark mode") == ("new", "add dark mode")
    assert changelog.classify("fix: crash on login")[0] == "fix"
    assert changelog.classify("Added bkash support")[0] == "new"
    assert changelog.classify("Fixed typo in header")[0] == "fix"
    assert changelog.classify("Improve speed of search")[0] == "improve"
    assert changelog.classify("random thing")[0] == "other"


def test_group_drops_noise_and_dupes():
    g = changelog.group(["Merge branch x", "bump version 1.2.3", "feat: add export", "feat: add export", "fix: login bug", "1.0.5"])
    assert g["new"] == ["Add export"] and g["fix"] == ["Login bug"]


def test_changelog_since_tag_and_notes(tmp_path):
    r = _git_repo(tmp_path, ["initial commit", "feat: first"])
    subprocess.run(["git", "-C", r, "tag", "v1.0.0"], check=True)
    (tmp_path / "g.txt").write_text("x")
    subprocess.run(["git", "-C", r, "add", "-A"], check=True)
    subprocess.run(["git", "-C", r, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "fix: coupon rounding"], check=True)
    out = changelog.run(r)
    assert "Coupon rounding" in out and "First" not in out and "🐛" in out
    assert changelog.notes(r) == "Coupon rounding"
    assert "First" in changelog.run(r, "5")
    assert "git repo na" in changelog.run(str(tmp_path / "nope"))


def test_release_uses_git_notes(tmp_path):
    r = _git_repo(tmp_path, ["feat: shiny widget"])
    (tmp_path / "p.php").write_text("<?php\n/*\nPlugin Name: P\nVersion: 1.0.0\n*/\n")
    (tmp_path / "readme.txt").write_text("=== P ===\nStable tag: 1.0.0\n== Changelog ==\n")
    out = pluginrelease.release(Ctx(), r, "patch", "")
    assert "Release ready" in out
    assert "Shiny widget" in (tmp_path / "readme.txt").read_text()


# ---------------------------------------------------------------- invoice pdf
def test_parse_items_and_cmd():
    assert invoicepdf.parse_items("Logo design 5000; Hosting 2,000") == [("Logo design", 5000.0), ("Hosting", 2000.0)]
    p = invoicepdf.parse_cmd("Rahim: Logo 5000; SEO 3000 due 2026-12-05 usd")
    assert p == {"customer": "Rahim", "items": [("Logo", 5000.0), ("SEO", 3000.0)], "due": "2026-12-05", "currency": "USD"}
    assert invoicepdf.parse_cmd("Karim 4500 for Website")["items"] == [("Website", 4500.0)]
    assert "Format" in invoicepdf.parse_cmd("Karim")


def test_invoice_detect():
    assert invoicepdf.detect("invoice pdf Rahim: Logo 5000") == ("invoice_pdf", "Rahim: Logo 5000")
    assert invoicepdf.detect("invoice pdf DLIT-2026-004") == ("invoice_regen", "DLIT-2026-004")
    assert invoicepdf.detect("invoice mark DLIT-2026-004 paid") == ("invoice_mark", "DLIT-2026-004")
    assert invoicepdf.detect("invoice pay info: bKash 017") == ("invoice_payinfo", "bKash 017")
    assert invoicepdf.detect("invoice add: x | 5") is None


def test_invoice_pdf_roundtrip():
    ws = 72
    trackers.ensure()
    db.x("DELETE FROM records WHERE ws_id=?", (ws,))
    invoicepdf.set_pay_info("bKash 01700000000 (Personal)")
    c = Ctx(ws)
    out = invoicepdf.create(c, "Rahim: Logo 5000; Hosting 2000 due 2026-12-05")
    assert "DLIT-" in out and "7,000" in out and "[[path:" in out
    path = out.split("[[path:")[1].split("]]")[0]
    data = open(path, "rb").read()
    assert path.endswith(".pdf") and data[:5] == b"%PDF-" and len(data) > 1500
    no = out.split("Invoice ")[1].split(" ")[0]
    out2 = invoicepdf.create(c, "Karim 100 for x")
    assert no != out2.split("Invoice ")[1].split(" ")[0]                    # numbers keep counting
    assert "paid hishebe" in invoicepdf.mark_paid(c, no)
    assert "[[path:" in invoicepdf.regenerate(c, no)
    assert "naame invoice nei" in invoicepdf.mark_paid(c, "DLIT-1999-001")
    assert invoicepdf.create(Ctx(ws, allow=False), "A 5") == "DENIED"


# ---------------------------------------------------------------- reconcile
BKASH = """Account Statement
Date,TrxID,Counterparty,Type,Status,Credit,Debit,Balance
2026-11-10 10:01,9AB1,01711111111 Rahim Uddin,Received Money,Completed,7000,0,9000
2026-11-11 12:30,9AB2,01822222222,Received Money,Completed,5000,0,14000
2026-11-12 09:00,9AB3,Grocery,Payment,Completed,0,1200,12800
2026-11-12 09:30,9AB4,01933333333 Salma,Received Money,Failed,3000,0,12800
2026-11-13 18:00,9AB5,01944444444 Nobody,Received Money,Completed,999,0,13799
"""


def test_read_statement_filters_debits_and_failed():
    pays, notes = reconcile.read_statement(BKASH)
    assert [p["amount"] for p in pays] == [7000.0, 5000.0, 999.0]
    assert pays[0]["trx"] == "9AB1" and "Rahim" in pays[0]["who"]


def test_parse_amount():
    assert reconcile.parse_amount("৳ 1,250.50") == 1250.5
    assert reconcile.parse_amount("(300)") == -300
    assert reconcile.parse_amount("Tk 500") == 500
    assert reconcile.parse_amount("abc") is None


def test_reconcile_end_to_end(tmp_path):
    ws = 73
    trackers.ensure()
    db.x("DELETE FROM records WHERE ws_id=?", (ws,))
    from app import clients
    clients.ensure()
    db.x("DELETE FROM invoices")
    db.x("DELETE FROM clients WHERE name IN ('Rahim Uddin','Karim','Zara')")
    c = Ctx(ws)
    invoicepdf.create(c, "Rahim Uddin: Logo 5000; Hosting 2000")          # 7000, name in statement -> sure
    invoicepdf.create(c, "Karim 5000 for Site")                           # 5000, name not in statement -> maybe
    invoicepdf.create(c, "Zara 123 for Misc")                              # unpaid
    f = tmp_path / "bkash.csv"
    f.write_text(BKASH, encoding="utf-8")
    out = reconcile.run(c, str(f))
    assert "3 ta received payment" in out and "1 sure" in out and "1 maybe" in out and "1 unmatched" in out
    assert "invoice mark DLIT-" in out and "Karim" in out and "Zara" in out and "999" in out
    assert ("files.read", str(f)) in c.asked
    assert reconcile.run(Ctx(ws, allow=False), str(f)) == "DENIED"
    assert "file nei" in reconcile.run(c, str(tmp_path / "x.csv"))
    assert reconcile.detect("reconcile ~/Downloads/bkash.csv") == ("reconcile", "~/Downloads/bkash.csv")


def test_reconcile_no_header():
    pays, notes = reconcile.read_statement("hello\nworld")
    assert pays == [] and notes
