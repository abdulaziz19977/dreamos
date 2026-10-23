"""Collect everything possible from a video URL: metadata, captions, optional local transcription, page text."""
import re
from pathlib import Path
import httpx
from .. import db
from . import browser


def _vtt_to_text(raw):
    out, last = [], ""
    for ln in raw.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith(("WEBVTT", "NOTE", "Kind:", "Language:")) or "-->" in ln or ln.isdigit():
            continue
        ln = re.sub(r"<[^>]+>", "", ln)
        if ln != last:
            out.append(ln)
            last = ln
    return " ".join(out)


def _info(url, cookies=None):
    import yt_dlp
    opts = {"quiet": True, "skip_download": True, "noprogress": True}
    if cookies:
        opts["cookiefile"] = cookies
    with yt_dlp.YoutubeDL(opts) as y:
        return y.extract_info(url, download=False)


def _captions(info):
    for key in ("subtitles", "automatic_captions"):
        subs = info.get(key) or {}
        for lang in list(subs.keys()):
            for f in subs[lang]:
                if f.get("ext") in ("vtt", "srv1", "json3") and f.get("url") and f["ext"] == "vtt":
                    try:
                        r = httpx.get(f["url"], timeout=30)
                        return lang, _vtt_to_text(r.text)
                    except Exception:
                        pass
    return None, ""


def _transcribe(url, cookies=None):
    """Optional: needs `pip install yt-dlp faster-whisper` + ffmpeg. Runs on THIS PC, no cloud, no credit."""
    import yt_dlp
    from faster_whisper import WhisperModel
    d = db.DATA / "media"
    d.mkdir(exist_ok=True)
    opts = {"quiet": True, "format": "bestaudio/best", "outtmpl": str(d / "a.%(ext)s"), "noprogress": True}
    if cookies:
        opts["cookiefile"] = cookies
    with yt_dlp.YoutubeDL(opts) as y:
        y.extract_info(url, download=True)
    f = next(d.glob("a.*"))
    m = WhisperModel(db.get_setting("whisper_model", "small"), compute_type="int8")
    segs, info = m.transcribe(str(f))
    text = " ".join(s.text.strip() for s in segs)
    for x in d.glob("a.*"):
        x.unlink()
    return info.language, text


def collect(ctx, url):
    res = {"url": url, "notes": []}
    if not ctx.need("browser.read", url, f"Video/page dekhte: {url}"):
        return {"error": "DENIED"}
    # 1) look at the page in the real (logged-in) browser
    browser.open_url(ctx, url)
    if browser.needs_login(ctx):
        ctx.wait_login("Browser window e login koro, tarpor 'Login hoye gese' bolo/chapo.")
        browser.open_url(ctx, url)
    pg = browser.read_page(ctx, scroll=2)
    if isinstance(pg, dict):
        res.update(page_title=pg["title"], page_text=pg["text"])
    # 2) metadata + captions via yt-dlp (optional dependency)
    try:
        import yt_dlp  # noqa
        ck = browser.export_cookies(ctx) if "facebook" in url or "instagram" in url else None
        info = _info(url, ck)
        res.update(title=info.get("title"), uploader=info.get("uploader"), duration=info.get("duration"),
                   description=(info.get("description") or "")[:3000], view_count=info.get("view_count"),
                   like_count=info.get("like_count"), upload_date=info.get("upload_date"))
        lang, cap = _captions(info)
        if cap:
            res.update(transcript=cap[:30000], transcript_lang=lang, transcript_source="captions")
        elif db.get_setting("transcribe", "0") == "1":
            try:
                lang, tx = _transcribe(url, ck)
                res.update(transcript=tx[:30000], transcript_lang=lang, transcript_source="local whisper")
            except Exception as e:
                res["notes"].append(f"Local transcription hoyni: {e}")
        else:
            res["notes"].append("Caption nai. Settings e 'transcribe=1' dile local Whisper diye kotha text kora jabe (install: faster-whisper + ffmpeg).")
    except ImportError:
        res["notes"].append("yt-dlp install nai (pip install yt-dlp) — shudhu page er text/caption/comment pawa gese.")
    except Exception as e:
        res["notes"].append(f"yt-dlp fail: {e}")
    return res
