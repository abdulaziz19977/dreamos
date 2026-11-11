"""Phase 2: video editing agent (real ffmpeg on a tiny synthetic clip), eval set, Don's conversation memory."""
import datetime as dt, json, shutil, subprocess, time
import pytest
from app import db, agent, evals, recall, persona, tasks
from app.tools import videoedit as ve


class Ctx:
    ws_id = 1
    def __init__(self, allow=True): self.allow, self.asked, self.logs = allow, [], []
    def need(self, scope, target, why):
        self.asked.append(scope); return self.allow
    def log(self, m): self.logs.append(m)


def test_keep_ranges_math():
    assert ve.keep_ranges([(2.0, 4.0)], 6.0) == [(0.0, 2.15), (3.85, 6.0)]
    assert ve.keep_ranges([(0.0, 1.0)], 5.0) == [(0.85, 5.0)]
    assert len(ve.keep_ranges([(i + 0.5, i + 0.9) for i in range(300)], 301.0)) <= 120
    assert ve._ts(3725.5) == "01:02:05,500"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg")
def test_reel_pipeline_real_ffmpeg(tmp_path, monkeypatch):
    src = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=6", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=6", "-af", "volume=enable='between(t,2,4)':volume=0", "-shortest", "-c:v", "libx264",
                    "-preset", "veryfast", "-c:a", "aac", str(src)], capture_output=True, check=True)
    monkeypatch.setattr(ve, "transcribe", lambda p, lang="auto": [(0.0, 1.5, "আসসালামু আলাইকুম"), (1.6, 3.5, "আজ DreamOS দেখবো")])
    c = Ctx()
    out = ve.run(c, str(src), "reel", llm=lambda ws, s, u, t="write": "Hook\n#dreamos")
    assert "chup jayga bad dilam" in out and "2 line subtitle" in out and c.asked == ["files.read"]
    reel = next(p for p in (db.DATA / "exports" / "video").rglob("talk-reel.mp4"))
    info = ve.probe(reel)
    assert (info["w"], info["h"]) == (1080, 1920) and 3.5 < info["dur"] < 5.0
    assert (reel.parent / "thumbnail.jpg").exists() and (reel.parent / "talk.srt").read_text(encoding="utf-8").startswith("1\n00:00:00,000")
    assert not (reel.parent / "1-cut.mp4").exists() and f"[[path:{reel}]]" in out
    assert "pai ni" in ve.run(c, str(tmp_path / "nope.mp4"))
    assert ve.run(Ctx(allow=False), str(src)) == "DENIED"


def test_video_detect():
    assert agent.detect("reel ~/Videos/class.mp4") == ("videoedit", "~/Videos/class.mp4", "reel")
    assert agent.detect("video subtitle /home/noman/a b.mov") == ("videoedit", "/home/noman/a b.mov", "subtitle")
    assert agent.detect("video cut x.mkv") == ("videoedit", "x.mkv", "cut")


def test_eval_run_hard_checks_judge_and_history(monkeypatch):
    evals.ensure()
    assert len(db.q("SELECT * FROM evals")) >= 10
    assert evals.hard_checks("x" * 800, {"max_chars": 700}) and not evals.hard_checks("use ?-> here", {"must": ["\\?->|optional\\("]})
    def llm(ws, system, user, task="write"):
        if "strict senior reviewer" in system:
            return '{"score": 8, "missing": ["CTA weak"], "good": "ok"}'
        return "answer with nonce current_user_can sanitize_text_field ?-> tk"
    c = Ctx()
    out = evals.command(c, "eval_run", (), llm)
    assert out.startswith("🧪 Eval:") and "self-judged" in out and c.asked == ["api.call"]
    assert "/10" in evals.command(c, "eval_history", (), llm)
    assert "add holo" in evals.command(c, "eval_add", ("Client-ke delivery late-er message likho", "polite, notun tarikh"), llm)
    assert agent.detect("eval") == ("eval_run",) and agent.detect("eval compare") == ("eval_compare",)
    assert agent.detect("eval add: job text here | rubric") == ("eval_add", "job text here", "rubric") and agent.detect("evals") == ("eval_list",)
    out2 = evals.command(c, "eval_run", (), llm)
    assert "ager bar theke" in out2
    assert evals.command(Ctx(allow=False), "eval_run", (), llm) == "DENIED"


def test_recall_daylog_followup_and_show(monkeypatch):
    ws = db.x("INSERT INTO workspaces(name,created) VALUES('Recall WS',0)")
    y = tasks.now().date() - dt.timedelta(days=1)
    a = dt.datetime.combine(y, dt.time(15), recall.BD).timestamp()
    for i, (r, t) in enumerate([("user", "Rahim-er site-er price 25000 tk fix korlam, phone 01712345678"), ("assistant", "ok"),
                                ("user", "kal invoice pathate hobe mone rekho"), ("assistant", "thik ache")]):
        db.x("INSERT INTO messages(ws_id,role,content,ts) VALUES(?,?,?,?)", (ws, r, t, a + i))
    seen = []
    def llm(ws_id, s, u, t="simple"):
        seen.append(u)
        return "- Decision: Rahim site price 25000 tk\n- Follow-up: Rahim-ke invoice pathano"
    assert "Decision" in recall.summarize_day(ws, y, llm)
    assert "01712345678" not in seen[0]                                    # masked before the AI
    assert recall.summarize_day(ws, y, llm) == "" and len(seen) == 1         # once per day
    assert recall.followup_line(ws) == "Kal bolechhile: Rahim-ke invoice pathano"
    assert "Rahim site price" in recall.show(ws, "day")
    persona.greet(ws)
    t, sp = persona.followup(ws, "valo")
    assert "💭 Kal bolechhile" in t
    assert agent.detect("kal ki kotha holo") == ("recall", "day") and agent.detect("shoptaher summary") == ("recall", "week")
    assert db.q("SELECT 1 FROM memories WHERE ws_id=? AND kind='daylog'", (ws,), one=True)
