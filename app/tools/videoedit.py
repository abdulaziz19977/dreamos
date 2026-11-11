"""Video editing agent (runs on THIS PC: ffmpeg + local Whisper, no upload, no credit).
 reel <video file>              silence cut -> 9:16 (blurred background) -> Bangla/English subtitles burned in -> thumbnail -> post caption
 video subtitle <video file>    subtitles only (.srt + a copy with subtitles burned in)
 video cut <video file>         remove silent parts only
Output: <data>/exports/video/<name>-<time>/ (or the project folder's videos/), every file with a ⬇ button.
Needs: ffmpeg; subtitles need faster-whisper (Control center > Voice setup installs it). Encoding: H.264 CRF 20, preset veryfast."""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from .. import db

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]


def _ff(args, timeout=3600):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-y"] + args, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError("ffmpeg: " + (r.stderr or "")[-400:])
    return r.stderr


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)], capture_output=True, text=True, timeout=60)
    d = json.loads(r.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    a = any(s.get("codec_type") == "audio" for s in d.get("streams", []))
    return {"w": int(v.get("width") or 0), "h": int(v.get("height") or 0), "dur": float(d.get("format", {}).get("duration") or 0), "audio": a}


def silences(path, noise="-35dB", min_len=0.6):
    err = _ff(["-i", str(path), "-af", f"silencedetect=noise={noise}:d={min_len}", "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    return list(zip(starts, ends + [None] * (len(starts) - len(ends))))


def keep_ranges(sil, dur, pad=0.15, min_keep=0.3):
    keep, cur = [], 0.0
    for s, e in sil:
        e = dur if e is None else e
        a, b = cur, min(dur, s + pad)
        if b - a >= min_keep:
            keep.append((round(a, 3), round(b, 3)))
        cur = max(cur, e - pad)
    if dur - cur >= min_keep:
        keep.append((round(cur, 3), round(dur, 3)))
    while len(keep) > 120:                                   # very many tiny cuts: merge the closest neighbours
        i = min(range(len(keep) - 1), key=lambda k: keep[k + 1][0] - keep[k][1])
        keep[i:i + 2] = [(keep[i][0], keep[i + 1][1])]
    return keep


def cut_silence(src, dst, info):
    if not info["audio"]:
        shutil.copy(src, dst)
        return 0.0
    keep = keep_ranges(silences(src), info["dur"])
    removed = info["dur"] - sum(b - a for a, b in keep)
    if removed < 1.0 or not keep:
        shutil.copy(src, dst)
        return 0.0
    parts, labels = [], ""
    for i, (a, b) in enumerate(keep):
        parts.append(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[v{i}];[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{i}]")
        labels += f"[v{i}][a{i}]"
    fc = ";".join(parts) + f";{labels}concat=n={len(keep)}:v=1:a=1[v][a]"
    script = Path(dst).with_suffix(".filter.txt")
    script.write_text(fc)
    _ff(["-i", str(src), "-filter_complex_script", str(script), "-map", "[v]", "-map", "[a]"] + ENC + [str(dst)])
    script.unlink(missing_ok=True)
    return removed


def vertical(src, dst, info):
    w, h = info["w"], info["h"]
    if h and w and abs(w / h - 9 / 16) < 0.02:
        vf = "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2"
        _ff(["-i", str(src), "-vf", vf] + ENC + [str(dst)])
        return
    fc = ("[0:v]split=2[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:2[b];"
          "[fg]scale=1080:-2[f];[b][f]overlay=(W-w)/2:(H-h)/2[v]")
    _ff(["-i", str(src), "-filter_complex", fc, "-map", "[v]", "-map", "0:a?"] + ENC + [str(dst)])


def _ts(t):
    h, rem = divmod(max(0, t), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}"


def transcribe(path, lang="auto"):
    """-> list of (start, end, text). Local faster-whisper, short lines for vertical video."""
    from .. import voice
    m = voice.load_model()
    segs, _ = m.transcribe(str(path), language=None if lang == "auto" else lang, vad_filter=True, beam_size=5, word_timestamps=True)
    out = []
    for s in segs:
        words = list(getattr(s, "words", None) or [])
        if not words:
            out.append((s.start, s.end, s.text.strip()))
            continue
        line, start = [], words[0].start
        for wd in words:
            line.append(wd.word.strip())
            if len(" ".join(line)) > 32 or wd is words[-1]:
                out.append((start, wd.end, " ".join(line).strip()))
                line, start = [], wd.end
    return [x for x in out if x[2]]


def write_srt(lines, path):
    path.write_text("\n".join(f"{i}\n{_ts(a)} --> {_ts(b)}\n{t}\n" for i, (a, b, t) in enumerate(lines, 1)), encoding="utf-8")


def burn(src, srt, dst, vertical_video=True):
    style = ("FontName=Noto Sans Bengali,FontSize=%d,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H80000000,"
             "BorderStyle=1,Outline=3,Shadow=0,Bold=1,Alignment=2,MarginV=%d") % ((13, 90) if vertical_video else (18, 40))
    work = Path(dst).parent
    shutil.copy(srt, work / "subs_tmp.srt")
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-y", "-i", str(Path(src).resolve()), "-vf", f"subtitles=subs_tmp.srt:force_style='{style}'"] + ENC +
                           [str(Path(dst).resolve())], cwd=work, capture_output=True, text=True, timeout=3600)
        if r.returncode:
            raise RuntimeError("ffmpeg subtitles: " + r.stderr[-300:])
    finally:
        (work / "subs_tmp.srt").unlink(missing_ok=True)


def thumbnail(src, dst, dur):
    _ff(["-ss", f"{max(0.0, dur * 0.3):.2f}", "-i", str(src), "-frames:v", "1", "-q:v", "2", str(dst)])


def _out_dir(ctx, name):
    ws = db.q("SELECT folder FROM workspaces WHERE id=?", (ctx.ws_id,), one=True) or {}
    base = Path(ws["folder"]) / "videos" if ws.get("folder") and Path(ws["folder"]).is_dir() else db.DATA / "exports" / "video"
    d = base / f"{re.sub(r'[^a-zA-Z0-9]+', '-', name)[:40]}-{time.strftime('%Y%m%d-%H%M')}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def run(ctx, path, mode="reel", llm=None):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        return "ffmpeg install nai. Linux: `sudo apt install ffmpeg` · Windows: `winget install ffmpeg`. Tarpor abar bolo."
    src = Path(str(path).strip().strip('"')).expanduser()
    if not src.is_file() or src.suffix.lower() not in VIDEO_EXT:
        return f"Video file pai ni: {src}  (mp4, mov, mkv, webm)"
    if not ctx.need("files.read", str(src.parent), f"Video edit korte '{src.name}' porte (ei PC-tei, kothao upload hobe na)"):
        return "DENIED"
    info = probe(src)
    if not info["w"]:
        return "Eta video file mone hocche na (video stream nai)."
    out = _out_dir(ctx, src.stem)
    files, notes, cur = [], [], src
    t0 = time.time()
    if mode in ("reel", "cut"):
        ctx.log("1/4 chup thaka jaygagulo kete bad dichhi…")
        cut = out / "1-cut.mp4"
        removed = cut_silence(cur, cut, info)
        notes.append(f"✂️ {removed:.1f} second chup jayga bad dilam" if removed else "✂️ Kata-r moto chup jayga pai ni")
        cur = cut
        if mode == "cut":
            files.append(cut)
    srt = None
    if mode in ("reel", "subtitle") and info["audio"]:
        ctx.log("2/4 kotha theke subtitle banachhi (local Whisper)…")
        try:
            lines = transcribe(cur, db.get_setting("video_lang", "auto"))
            srt = out / f"{src.stem}.srt"
            write_srt(lines, srt)
            files.append(srt)
            notes.append(f"💬 {len(lines)} line subtitle")
        except ModuleNotFoundError:
            notes.append("💬 Subtitle hoy ni: faster-whisper nai (Control center > Voice setup > Install)")
        except Exception as e:
            notes.append(f"💬 Subtitle hoy ni: {str(e)[:150]}")
    if mode == "reel":
        ctx.log("3/4 9:16 reel format…")
        vert = out / "2-vertical.mp4"
        vertical(cur, vert, info)
        cur = vert
    if srt and mode in ("reel", "subtitle"):
        ctx.log("4/4 subtitle video-te boshachhi…")
        final = out / (f"{src.stem}-reel.mp4" if mode == "reel" else f"{src.stem}-subtitled.mp4")
        try:
            burn(cur, srt, final, vertical_video=(mode == "reel"))
            cur = final
        except Exception as e:
            notes.append(f"Subtitle boshano jay ni ({str(e)[:120]}); .srt alada dilam")
    if mode == "reel":
        final = out / f"{src.stem}-reel.mp4"
        if cur != final:
            shutil.copy(cur, final)
        files.insert(0, final)
        thumb = out / "thumbnail.jpg"
        try:
            thumbnail(final, thumb, probe(final)["dur"])
            files.append(thumb)
        except Exception:
            pass
    elif mode == "subtitle" and cur != src:
        files.insert(0, cur)
    for tmp in ("1-cut.mp4", "2-vertical.mp4"):
        p = out / tmp
        if p.exists() and p not in files:
            p.unlink()
    if srt and llm and mode == "reel":
        try:
            from .. import quality
            txt = " ".join(l.split("\n", 2)[-1] for l in srt.read_text(encoding="utf-8").split("\n\n"))[:4000]
            cap, _ = quality.smart(ctx.ws_id, "Write a social media post caption for this Reel in the same language as the transcript: hook line, 2-3 short lines "
                                   "of value, soft CTA, 8 relevant hashtags. No invented claims.", "Transcript:\n" + txt, "write", llm=llm)
            if cap:
                (out / "caption.txt").write_text(cap, encoding="utf-8")
                files.append(out / "caption.txt")
                notes.append("📝 Caption:\n" + cap[:600])
        except Exception:
            pass
    dur = probe(files[0])["dur"] if files and files[0].suffix == ".mp4" else 0
    head = f"🎬 Video ready ({int(time.time() - t0)}s): {out}" + (f"\nLength: {info['dur']:.0f}s → {dur:.0f}s" if dur else "")
    return head + "\n" + "\n".join(notes) + "\n\n" + "\n".join(f"[[path:{f}]]" for f in files) + "\n\nPost kora tumi korba — ami kothao upload kori na."
