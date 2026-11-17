"""AI subtitles — transcribe a video on this PC (local whisper), build an SRT with timings, optionally translate (e.g. Gulf Arabic ↔
Bangla ↔ English for Noman's Reels), and burn the subtitles into the video with ffmpeg. All local; nothing uploaded. This brings the
core of a subtitle plugin straight into DreamOS's video editing."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def _ts(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600); m = int((sec % 3600) // 60); s = int(sec % 60); ms = int((sec - int(sec)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def segments(path, ws_id=0, lang=None):
    """-> list of {start, end, text} using local faster-whisper, or (None, error)."""
    try:
        from faster_whisper import WhisperModel
    except Exception:
        return None, "Transcribe korte `pip install faster-whisper` + ffmpeg lage (ekbar; tarpor local-e chole, free)."
    from . import db
    try:
        model = WhisperModel(db.get_setting("whisper_model", "small"), compute_type="int8")
        segs, info = model.transcribe(str(path), language=lang, vad_filter=True)
        out = [{"start": s.start, "end": s.end, "text": s.text.strip()} for s in segs if s.text.strip()]
        return out, None
    except Exception as ex:
        return None, f"transcribe fail: {str(ex)[:120]}"


def to_srt(segs):
    out = []
    for i, s in enumerate(segs, 1):
        out.append(f"{i}\n{_ts(s['start'])} --> {_ts(s['end'])}\n{s['text']}\n")
    return "\n".join(out)


def translate(segs, target, llm, ws_id=0):
    """Translate each segment's text to the target language, keeping timings. For Gulf Arabic keep the dialect."""
    if not segs or not llm:
        return segs
    joined = "\n".join(f"{i+1}| {s['text']}" for i, s in enumerate(segs))
    sys_ = (f"Translate each numbered subtitle line to {target}. Keep it natural and short (it's a subtitle). For Arabic use the GULF dialect, "
            "not MSA. Reply with the SAME numbered lines, same count, only the translation after '|'. No extra text.")
    try:
        raw = llm(ws_id, sys_, joined[:8000], "write") or ""
    except Exception:
        return segs
    trans = {}
    for ln in raw.splitlines():
        m = re.match(r"\s*(\d+)\s*\|\s*(.+)", ln)
        if m:
            trans[int(m.group(1))] = m.group(2).strip()
    return [{**s, "text": trans.get(i + 1, s["text"])} for i, s in enumerate(segs)]


def burn(video, srt_path, out_path, style=None):
    """Burn (hardcode) subtitles into the video with ffmpeg. Returns (ok, msg)."""
    if not shutil.which("ffmpeg"):
        return False, "ffmpeg nei"
    style = style or "FontName=Arial,FontSize=18,PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,BorderStyle=3,Outline=1,Shadow=0,MarginV=30"
    srt_esc = str(srt_path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    vf = f"subtitles='{srt_esc}':force_style='{style}'"
    try:
        x = subprocess.run(["ffmpeg", "-y", "-i", str(video), "-vf", vf, "-c:a", "copy", "-preset", "veryfast", str(out_path)],
                           capture_output=True, text=True, timeout=1800)
        if x.returncode == 0 and Path(out_path).is_file():
            return True, "ok"
        return False, (x.stderr or "")[-400:]
    except subprocess.TimeoutExpired:
        return False, "timeout"


def make(ctx, video, target_lang="", burn_in=True, llm=None):
    """Full pipeline: transcribe -> SRT (+ translate) -> burn. Returns a report; writes files next to the video."""
    p = Path(video).expanduser()
    if not p.is_file():
        return f"'{video}' naame video pelam na."
    if llm is None:
        from . import agent
        llm = agent.llm
    ws_id = getattr(ctx, "ws_id", 0)
    ctx.log("🎬 Transcribe korchhi (local, PC-tei)…") if hasattr(ctx, "log") else None
    segs, err = segments(p, ws_id)
    if err:
        return err
    if not segs:
        return "Video-te kotha pelam na (audio nei ba chup)."
    if target_lang:
        segs = translate(segs, target_lang, llm, ws_id)
    srt = to_srt(segs)
    srt_path = p.with_suffix(".srt")
    try:
        srt_path.write_text(srt, encoding="utf-8")
    except Exception as ex:
        return f"SRT likhte parlam na: {str(ex)[:100]}"
    made = [str(srt_path)]
    out_report = f"✅ Subtitle banalam ({len(segs)} line)" + (f", {target_lang}-e translate kore" if target_lang else "") + f".\nSRT: {srt_path}"
    if burn_in:
        out_path = p.with_name(p.stem + "-sub" + p.suffix)
        ok, msg = burn(p, srt_path, out_path)
        if ok:
            made.append(str(out_path))
            out_report += f"\n🎬 Subtitle boshano video: {out_path}"
        else:
            out_report += f"\n⚠️ Video-te subtitle boshate parlam na ({msg[:100]}) — SRT ta ache, manually boshate paro."
    return out_report + "\n\n[[details]]\n" + "\n".join("[[path:" + m + "]]" for m in made)


def detect(text):
    m = re.match(r"^\s*(?:subtitle|caption|sub)\s+(.+?)(?:\s+(?:to|te|->)\s+([A-Za-z ]+))?\s*$", text, re.I)
    if m and re.search(r"\.(mp4|mov|mkv|webm|avi|m4v)\b", m.group(1), re.I):
        return ("subtitle", m.group(1).strip(), (m.group(2) or "").strip())
    return None
