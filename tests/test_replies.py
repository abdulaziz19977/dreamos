"""Short replies: one headline (done / the one problem / why it failed), buttons, everything else folded."""
from app import replies, agentcore, db


def test_long_success_report_becomes_one_line():
    long = ("✅ Site update holo (3 page): hero boro\nBrowser-e kholo: file:///x/index.html\n" + "\n".join(f"line {i}" for i in range(30))
            + "\n[[path:/x/docs/preview-desktop.jpg]]\n(Claude · 40K in / 2K out token)")
    out = replies.shape(long)
    head = replies.short_part(out)
    assert head.startswith("✅ Site update holo") and "line 5" not in head and "file:///" not in head and "token" not in head
    assert "[[path:/x/docs/preview-desktop.jpg]]" in head                     # downloads stay visible
    assert "line 29" in out.split("[[details]]")[1]                           # nothing is lost


def test_problem_line_wins_over_first_line():
    txt = "🛡 Site Guard — shop: 🔴 2 critical\n120 file dekhechi\n❌ Ekhono thik hoy ni — page-e code dekhachhe\n• uploads/x.php — webshell\n" + "x\n" * 20
    head = replies.short_part(replies.shape(txt))
    assert head.startswith("❌ Ekhono thik hoy ni") and "uploads/x.php" in head


def test_short_and_full_style_untouched():
    assert replies.shape("✅ Hoye geche.") == "✅ Hoye geche."
    db.set_setting("reply_style", "full")
    long = "a\n" * 40
    assert replies.shape(long) == long.strip()
    db.set_setting("reply_style", "short")


def test_agent_headlines():
    class J:
        project = "/p"
    j = J()
    j.outcome = "ok"
    assert agentcore.headline(j, "x") == "✅ Thik korechi — ekbar dekhe nao."
    j.outcome, j.issue = "partial", "index.html: page-e code / object lekha dekhachhe"
    assert agentcore.headline(j, "x").startswith("⚠️ Korechi, kintu ekta jinish baki: index.html")
    j.outcome, j.issue = "fail", "AI uttor dicchhe na (Gemini HTTP 400)"
    h = agentcore.headline(j, "x")
    assert h.startswith("❌ Kaj shesh hoy ni") and "Thik korechi" not in h


def test_gemini_failover_turns_get_a_signature():
    hist = [{"role": "user", "content": "x"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "read_file", "args": {"path": "a"}},
                                                                 {"id": "c2", "name": "list_files", "args": {}}]},
            {"role": "tool", "id": "c1", "name": "read_file", "content": "A"}, {"role": "tool", "id": "c2", "name": "list_files", "content": "B"}]
    g = agentcore.to_gemini(hist)
    parts = g[1]["parts"]
    assert parts[0]["thoughtSignature"] == "skip_thought_signature_validator" and "thoughtSignature" not in parts[1]
