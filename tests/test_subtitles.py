"""AI subtitles: SRT timing, translation keeps timings, ffmpeg burn, pipeline, routing."""
import subprocess
import shutil
import pytest
from app import subtitles as S, agent


def test_srt_and_timestamps():
    assert S._ts(3661.5) == "01:01:01,500"
    segs = [{"start": 0.0, "end": 2.5, "text": "Hello"}, {"start": 2.5, "end": 5.0, "text": "World"}]
    srt = S.to_srt(segs)
    assert "00:00:00,000 --> 00:00:02,500" in srt and "1\n" in srt and "World" in srt


def test_translate_keeps_timings():
    segs = [{"start": 0, "end": 1, "text": "hi"}, {"start": 1, "end": 2, "text": "bye"}]
    out = S.translate(segs, "Bangla", lambda ws, s, u, t="write": "1| হাই\n2| বাই")
    assert out[0]["text"] == "হাই" and out[1]["text"] == "বাই" and out[0]["start"] == 0
    # llm junk → originals kept
    out2 = S.translate(segs, "Bangla", lambda *a, **k: "garbage")
    assert out2[0]["text"] == "hi"


def test_burn(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg missing")
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=10", "-y", str(v)], capture_output=True)
    srt = tmp_path / "v.srt"; srt.write_text(S.to_srt([{"start": 0, "end": 2, "text": "Hi"}]))
    out = tmp_path / "out.mp4"
    ok, msg = S.burn(v, srt, out)
    assert ok and out.is_file()


def test_make_pipeline(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg missing")
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=5", "-y", str(v)], capture_output=True)
    monkeypatch.setattr(S, "segments", lambda p, ws=0, lang=None: ([{"start": 0, "end": 1, "text": "hello"}], None))

    class Ctx:
        ws_id = 1
        def log(self, *a, **k): pass
    out = S.make(Ctx(), str(v), "", True, lambda *a, **k: "")
    assert "Subtitle banalam" in out and (tmp_path / "v.srt").is_file()


def test_make_missing_video():
    class Ctx: ws_id = 1
    assert "pelam na" in S.make(Ctx(), "/no.mp4", "", True, lambda *a, **k: "")


@pytest.mark.parametrize("text,want", [
    ("subtitle ~/r.mp4", ("subtitle", "~/r.mp4", "")),
    ("subtitle ~/r.mp4 to Gulf Arabic", ("subtitle", "~/r.mp4", "Gulf Arabic")),
    ("voice bangla shadhin", ("voice_bn", "shadhin")),
    ("voice bangla", ("voice_bn", "")),
    ("conversation on", ("convo", True)),
])
def test_routing(text, want):
    assert agent.detect(text) == want


def test_bangla_voice_set():
    from app import voice
    assert "Shadhin" in voice.set_bn_voice("shadhin")
    assert "shadhin" in voice.bn_voices_list().lower()
    assert "nei" in voice.set_bn_voice("notavoice")
