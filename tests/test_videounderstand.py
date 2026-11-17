"""Understand a video: keyframe extraction (ffmpeg) + transcript + vision explanation."""
import subprocess
import shutil
import pytest
from app import videounderstand as V, agent, comprehend


class Ctx:
    ws_id = 1


@pytest.fixture
def clip(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg missing")
    v = tmp_path / "t.mp4"
    subprocess.run(["ffmpeg", "-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10", "-y", str(v)], capture_output=True)
    return v


def test_keyframes(clip):
    frames, err = V.keyframes(clip, n=4)
    assert len(frames) >= 2 and not err
    assert V._duration(clip) > 1


def test_explain_uses_vision(clip, monkeypatch):
    seen = {}
    def vis(ws, s, u, task="vision", images=None):
        seen["task"], seen["n"] = task, len(images or [])
        return "the video shows a test pattern"
    monkeypatch.setattr(V, "transcribe", lambda p, ws=0: "")
    out = V.explain(Ctx(), str(clip), "", vis)
    assert "test pattern" in out and seen["task"] == "vision" and seen["n"] >= 2


def test_explain_missing_file():
    assert "pelam na" in V.explain(Ctx(), "/no/such.mp4", "", lambda *a, **k: "")


def test_routing_and_comprehend_video(tmp_path, monkeypatch):
    assert agent.detect("watch ~/x.mp4") == ("watch_video", "~/x.mp4")
    # comprehend routes a video path to videounderstand
    v = tmp_path / "a.mp4"; v.write_bytes(b"x")
    monkeypatch.setattr(V, "explain", lambda ctx, p, q, llm: "VIDEO EXPLAINED")
    assert comprehend.explain(Ctx(), str(v), llm=lambda *a, **k: "") == "VIDEO EXPLAINED"
