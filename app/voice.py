"""Voice for any browser/OS: server-side speech-to-text (works when the browser's own mic recognition does not, e.g. Chromium/Linux)
and natural text-to-speech. Free + local: faster-whisper (STT) and edge-tts (neural voices). Optional paid: OpenAI / Gemini."""
import asyncio, base64, hashlib, importlib, re, subprocess, sys, tempfile, threading, time
from pathlib import Path
import httpx
from . import db
from .log import log

LANGS = {"bn": "bn", "en": "en", "hi": "hi", "ar": "ar"}   # first part of the UI lang code
EDGE_VOICES = {"bn": "bn-BD-PradeepNeural", "en": "en-US-AriaNeural", "hi": "hi-IN-SwaraNeural", "ar": "ar-QA-AmalNeural"}
CACHE = db.DATA / "tts_cache"
_model = {"m": None, "name": None, "state": "idle", "err": ""}
INSTALL = {"status": "idle", "log": ""}


def _has(mod):
    try:
        return importlib.util.find_spec(mod) is not None
    except Exception:
        return False


def lang_code(ui_lang):
    return LANGS.get((ui_lang or "en").split("-")[0].lower(), "en")


def status():
    return {"stt": {"whisper": _has("faster_whisper"), "openai": bool(db.get_setting("key_openai")), "gemini": bool(db.get_setting("key_gemini")),
                    "engine": db.get_setting("stt_engine", "auto"), "model": db.get_setting("whisper_model", "small"), "model_state": _model["state"], "model_err": _model["err"]},
            "tts": {"edge": _has("edge_tts"), "openai": bool(db.get_setting("key_openai")), "engine": tts_engine()},
            "install": INSTALL}


# ---------------- speech to text ----------------
def load_model():
    name = db.get_setting("whisper_model", "small")
    if _model["m"] is not None and _model["name"] == name:
        return _model["m"]
    from faster_whisper import WhisperModel
    _model["state"] = "loading"
    try:
        _model["m"] = WhisperModel(name, compute_type="int8")   # first call downloads the model once (~0.5 GB for 'small')
        _model["name"], _model["state"], _model["err"] = name, "ready", ""
    except Exception as e:
        _model["state"], _model["err"] = "error", str(e)[:200]
        raise
    return _model["m"]


def _whisper(audio, lang):
    m = load_model()
    with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as f:
        f.write(audio); p = f.name
    try:
        segs, _ = m.transcribe(p, language=lang_code(lang), vad_filter=True, beam_size=5)
        return " ".join(s.text.strip() for s in segs).strip()
    finally:
        Path(p).unlink(missing_ok=True)


def _openai_stt(audio, lang, ws_id):
    r = httpx.post("https://api.openai.com/v1/audio/transcriptions", timeout=120,
                   headers={"Authorization": "Bearer " + db.get_setting_ws(ws_id, "key_openai")},
                   files={"file": ("a.webm", audio, "audio/webm")}, data={"model": "whisper-1", "language": lang_code(lang)})
    r.raise_for_status()
    return r.json().get("text", "").strip()


def _gemini_stt(audio, lang, ws_id, mime="audio/webm", prompt=None):
    names = {"bn": "Bangla", "en": "English", "hi": "Hindi", "ar": "Arabic"}
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{db.get_setting('model_gemini', 'gemini-3.8-flash')}:generateContent", timeout=120,
                   headers={"x-goog-api-key": db.get_setting_ws(ws_id, "key_gemini")},
                   json={"contents": [{"parts": [{"text": prompt or f"Transcribe this speech exactly as spoken ({names[lang_code(lang)]}, may mix English words). Output ONLY the transcript."},
                                                 {"inline_data": {"mime_type": mime, "data": base64.b64encode(audio).decode()}}]}]})
    r.raise_for_status()
    return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]).strip()


def transcribe(audio, lang="en-US", ws_id=0):
    """Returns (text, engine). Tries the chosen engine, else free local first, then cloud keys."""
    pick = db.get_setting("stt_engine", "auto")
    order = ["whisper", "gemini", "openai"] if pick == "auto" else [pick]
    errs = []
    for e in order:
        try:
            if e == "whisper" and _has("faster_whisper"):
                return _whisper(audio, lang), "whisper"
            if e == "gemini" and db.get_setting_ws(ws_id, "key_gemini"):
                return _gemini_stt(audio, lang, ws_id), "gemini"
            if e == "openai" and db.get_setting_ws(ws_id, "key_openai"):
                return _openai_stt(audio, lang, ws_id), "openai"
        except Exception as ex:
            errs.append(f"{e}: {ex}"); log.warning("stt %s failed: %s", e, ex)
    raise RuntimeError("Kono speech-to-text engine kaj korche na. " + ("; ".join(errs) if errs else "Control center > Voice setup e 'Install voice' chapo (free), ba Gemini/OpenAI key dao."))


# ---------------- text to speech ----------------
def tts_engine():
    pick = db.get_setting("tts_engine", "auto")
    if pick == "auto":
        return "edge" if _has("edge_tts") else ("openai" if db.get_setting("key_openai") else "browser")
    return pick


async def _edge(text, voice, rate):
    import edge_tts
    out = bytearray()
    async for ch in edge_tts.Communicate(text, voice, rate=rate).stream():
        if ch["type"] == "audio":
            out += ch["data"]
    return bytes(out)


_bn_cache = {}
BN_PROMPT = ("Convert the text into natural SPOKEN Bangla written in Bangla script (বাংলা), for a text-to-speech voice. Same meaning — do not add, "
             "drop or answer anything. Write English/tech words the way Bangladeshis say them, in Bangla script (website -> ওয়েবসাইট, client -> ক্লায়েন্ট). "
             "Times and numbers as spoken (4tay -> চারটায়). No emojis, no markdown. Reply with the converted text only.")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u2190-\u21FF\u25A0-\u25FF]")


def _fast_ai(text, ws_id=0):
    """One quick call to the small fast Gemini model (no thinking, short timeout) so the voice is not kept waiting."""
    from . import providers
    k = providers.key("gemini", ws_id)
    if not k:
        return None
    m = db.get_setting("model_gemini_fast", "gemini-3.5-flash-lite") or "gemini-3.5-flash-lite"
    body = {"systemInstruction": {"parts": [{"text": BN_PROMPT}]}, "contents": [{"role": "user", "parts": [{"text": text}]}],
            "generationConfig": {"temperature": 0.2}}
    if m.startswith("gemini-3") and "lite" not in m:
        body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "minimal"}
    wait = float(db.get_setting("tts_ai_timeout", "4") or 4)
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", json=body,
                   headers={"x-goog-api-key": k}, timeout=httpx.Timeout(wait, connect=3))
    r.raise_for_status()
    return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought"))


def to_bangla_script(text, ws_id=0):
    """Banglish (Bangla in English letters) sounds wrong in a Bangla voice, so it is rewritten in Bangla script first:
    the small fast AI (a second or so) and, if that is slow/missing, the instant local converter (banglish.py). Cached."""
    latin = sum(c.isascii() and c.isalpha() for c in text)
    bangla = sum("\u0980" <= c <= "\u09ff" for c in text)
    if latin < 4 or latin < bangla * 2 or db.get_setting("tts_banglish", "1") != "1":
        return text
    k = hashlib.sha1(text.encode()).hexdigest()
    if k in _bn_cache:
        return _bn_cache[k]
    out = ""
    if db.get_setting("tts_bn_engine", "ai") == "ai":
        try:
            out = (_fast_ai(text[:900], ws_id) or "").strip()
        except Exception as e:
            log.info("fast bangla convert skipped: %s", e)
    if not (out and sum("\u0980" <= c <= "\u09ff" for c in out) > 3):
        from . import banglish
        out = banglish.to_bangla(text)
    _bn_cache[k] = out
    if len(_bn_cache) > 500:
        _bn_cache.pop(next(iter(_bn_cache)))
    return out


def synth(text, lang="en-US", ws_id=0):
    """Returns (mp3 bytes, engine) or raises. Short phrases are cached on disk."""
    text = EMOJI.sub(" ", text).strip()[:900]
    eng, lc = tts_engine(), lang_code(lang)
    if lc == "bn" and eng != "browser":
        text = to_bangla_script(text, ws_id)
    if eng == "browser" or not text:
        raise RuntimeError("browser voice")
    voice = db.get_setting(f"tts_voice_{lc}") or EDGE_VOICES[lc]
    rate = db.get_setting("tts_rate", "+0%")
    key = hashlib.sha1(f"{eng}|{voice}|{rate}|{text}".encode()).hexdigest()
    f = CACHE / (key + ".mp3")
    if f.exists():
        return f.read_bytes(), eng
    if eng == "edge":
        data = asyncio.run(_edge(text, voice, rate))
    elif eng == "openai":
        r = httpx.post("https://api.openai.com/v1/audio/speech", timeout=60,
                       headers={"Authorization": "Bearer " + db.get_setting_ws(ws_id, "key_openai")},
                       json={"model": "gpt-4o-mini-tts", "voice": db.get_setting("tts_voice_openai", "coral"), "input": text, "response_format": "mp3"})
        r.raise_for_status(); data = r.content
    else:
        raise RuntimeError("unknown tts engine")
    if not data:
        raise RuntimeError("empty audio")
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)
    for old in sorted(CACHE.glob("*.mp3"), key=lambda p: p.stat().st_mtime)[:-300]:   # keep the cache small
        old.unlink(missing_ok=True)
    return data, eng


# ---------------- one-click install of the free engines ----------------
def install_async():
    if INSTALL["status"] == "running":
        return False
    INSTALL.update(status="running", log="pip install edge-tts faster-whisper ...")

    def work():
        try:
            r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "edge-tts", "faster-whisper"], capture_output=True, text=True, timeout=1500)
            importlib.invalidate_caches()
            if r.returncode != 0:
                INSTALL.update(status="error", log=(r.stderr or r.stdout)[-400:]); return
            INSTALL.update(status="running", log="Speech model download hocche (prothom bar ~0.5GB, kichu minute)...")
            try:
                load_model()
            except Exception as e:
                INSTALL.update(status="error", log=f"Package install holo, kintu model download fail: {e}"); return
            INSTALL.update(status="done", log="Ready: free voice input + natural voice output")
        except Exception as e:
            INSTALL.update(status="error", log=str(e)[:300])
    threading.Thread(target=work, daemon=True).start()
    return True
