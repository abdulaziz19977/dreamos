"""Understand a video / screen recording — DreamOS samples keyframes (ffmpeg), transcribes the audio (local whisper if installed),
and the vision model explains what happens: a bug repro, a tutorial, a demo, a Reel. Read-only; runs on this PC."""
import base64
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".gif"}


def _duration(path):
    try:
        x = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30)
        return float((x.stdout or "0").strip() or 0)
    except Exception:
        return 0.0


def keyframes(path, n=6):
    """Extract up to n keyframes spread across the video. -> list of jpg Paths in a temp dir."""
    if not shutil.which("ffmpeg"):
        return [], "ffmpeg nei"
    dur = _duration(path)
    d = Path(tempfile.mkdtemp(prefix="dos_vid_"))
    out = []
    if dur <= 0:
        # unknown duration: just grab frames at a fixed low fps
        subprocess.run(["ffmpeg", "-i", str(path), "-vf", "fps=1", "-frames:v", str(n), "-q:v", "3", str(d / "f_%02d.jpg")],
                       capture_output=True, timeout=120)
    else:
        step = max(dur / (n + 1), 0.5)
        for i in range(1, n + 1):
            t = step * i
            f = d / f"f_{i:02d}.jpg"
            subprocess.run(["ffmpeg", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1", "-q:v", "3", str(f)],
                           capture_output=True, timeout=60)
    out = sorted(d.glob("f_*.jpg"))
    return out, ("" if out else "frame ber kora gelo na")


def transcribe(path, ws_id=0):
    try:
        from . import meeting
        txt, _eng = meeting.transcribe_file(str(path), ws_id)
        return (txt or "").strip()[:6000]
    except Exception:
        return ""


def explain(ctx, path, question="", llm=None):
    p = Path(path).expanduser()
    if not p.is_file():
        return f"'{path}' naame video pelam na."
    if llm is None:
        from . import agent
        llm = agent.llm
    ws_id = getattr(ctx, "ws_id", 0)
    frames, err = keyframes(p)
    if err and not frames:
        return f"Video porte parlam na: {err}"
    imgs = []
    for f in frames[:6]:
        try:
            imgs.append({"mime": "image/jpeg", "b64": base64.b64encode(f.read_bytes()).decode()})
        except Exception:
            pass
    tr = transcribe(p, ws_id)
    sys_ = ("You are shown several keyframes (in order) from a video, plus its audio transcript if any. Explain what happens in the video "
            "step by step and answer the user's question. Be concrete (what's on screen, what the person does, any error shown). Banglish.")
    usr = (question or "Ei video-te ki hochche bujhiye dao.") + (f"\n\nAUDIO TRANSCRIPT:\n{tr}" if tr else "\n\n(audio transcript nei)")
    try:
        ans = llm(ws_id, sys_, usr, "vision", images=imgs) or ""
    except Exception as ex:
        return f"Video bujhte parlam na ({str(ex)[:100]}). {len(imgs)} frame + {'transcript ache' if tr else 'transcript nei'}."
    return (ans.strip() or "Video ta bujhte parlam na.") + f"\n\n[[details]]\n{len(imgs)} keyframe dekhlam" + (f", {len(tr)} akkhor-er transcript" if tr else "") + "."


def detect(text):
    m = re.match(r"^\s*(?:watch|video bujhao|video dekho|dekho video)\s+(.+)$", text, re.I)
    if m:
        return ("watch_video", m.group(1).strip())
    return None
