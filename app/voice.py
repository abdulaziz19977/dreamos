"""Voice for any browser/OS: server-side speech-to-text (works when the browser's own mic recognition does not, e.g. Chromium/Linux)
and natural text-to-speech. Free + local: faster-whisper (STT) and edge-tts (neural voices). Optional paid: OpenAI / Gemini."""
import asyncio, base64, hashlib, importlib, re, subprocess, sys, tempfile, threading, time
from pathlib import Path
import httpx
from . import db
from .log import log

LANGS = {"bn": "bn", "en": "en", "hi": "hi", "ar": "ar"}   # first part of the UI lang code
EDGE_VOICES = {"bn": "bn-BD-PradeepNeural", "en": "en-US-AriaNeural", "hi": "hi-IN-SwaraNeural", "ar": "ar-QA-AmalNeural"}
# Bangla voice choices the user can pick (edge-tts, bn-BD = Bangladeshi accent). "Shadhin Bangla" = natural Bangladeshi male.
BN_VOICES = {
    "shadhin": ("Shadhin Bangla", "bn-BD-PradeepNeural"),       # Bangladeshi male (default)
    "nabanita": ("Nabanita (meye)", "bn-BD-NabanitaNeural"),    # Bangladeshi female
    "pradeep": ("Pradeep (chhele)", "bn-BD-PradeepNeural"),
    "bashkar": ("Bashkar (India Bangla)", "bn-IN-BashkarNeural"),
    "tanishaa": ("Tanishaa (India Bangla, meye)", "bn-IN-TanishaaNeural"),
}


def bn_voices_list():
    cur = db.get_setting("tts_voice_bn", "") or EDGE_VOICES["bn"]
    out = ["🎙 Bangla voice (bachte: `voice bangla <naam>`):"]
    for k, (label, vid) in BN_VOICES.items():
        out.append(f"{'🟢' if vid == cur else '⚪'} {k} — {label}")
    return "\n".join(out)


def set_bn_voice(name):
    k = (name or "").strip().lower().replace(" ", "").replace("bangla", "") or "shadhin"
    k = {"shadhinbangla": "shadhin", "free": "shadhin"}.get(k, k)
    if k not in BN_VOICES:
        return "Oi voice nei. Ache: " + ", ".join(BN_VOICES) + f". Jemon `voice bangla shadhin`."
    label, vid = BN_VOICES[k]
    db.set_setting("tts_voice_bn", vid)
    db.set_setting("tts_engine_bn", "edge")
    return f"✅ Bangla voice set korlam: {label} ({vid}). Voice-e kichu bolle ekhon ei kontho-e shunbe."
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
    from . import cloudslots
    return {"stt": {"whisper": _has("faster_whisper"), "groq": bool(cloudslots.key_for("groq")), "openai": bool(db.get_setting("key_openai")), "gemini": bool(db.get_setting("key_gemini")),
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


def audio_mime(b):
    if b[:4] == b"RIFF":
        return "audio/wav"
    if b[:3] == b"ID3" or b[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if b[:4] == b"OggS":
        return "audio/ogg"
    if b[4:8] == b"ftyp":
        return "audio/mp4"
    return "audio/webm"


def _gemini_stt(audio, lang, ws_id, mime=None, prompt=None):
    """Gemini listens. A busy model (503/429) moves on to the next Gemini model instead of failing after a long wait."""
    names = {"bn": "Bangla", "en": "English", "hi": "Hindi", "ar": "Arabic"}
    body = {"contents": [{"parts": [{"text": prompt or f"Transcribe this speech exactly as spoken ({names[lang_code(lang)]}, may mix English words). Output ONLY the transcript."},
                                    {"inline_data": {"mime_type": mime or audio_mime(audio), "data": base64.b64encode(audio).decode()}}]}]}
    chain = list(dict.fromkeys([db.get_setting("model_gemini", "gemini-3.8-flash"), "gemini-3.6-flash", "gemini-3.5-flash-lite"]))
    last = None
    for m in chain:
        try:
            r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", timeout=httpx.Timeout(45, connect=10),
                           headers={"x-goog-api-key": db.get_setting_ws(ws_id, "key_gemini")}, json=body)
        except httpx.TimeoutException:
            last = RuntimeError(f"{m}: deri"); continue
        if r.status_code in (404, 429, 500, 503) and m != chain[-1]:
            last = RuntimeError(f"{m}: HTTP {r.status_code}"); continue
        r.raise_for_status()
        return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought")).strip()
    raise last or RuntimeError("Gemini STT fail")


CHECK_SAMPLES = ["Shuprobhat Noman! Aj tomar duita kaj ache. Prothom ta client meeting, bikal 4:30 PM e.",
                 "Tomar website er SEO report ready. Update kore Facebook page e post korbo, naki age tumi dekhbe?",
                 "Marketing campaign er budget 5000 taka, conversion tracking ar Google Analytics check kore PDF invoice pathabo."]
CHECK_PROMPT = ("You are a strict Bangladeshi voice coach. Listen to this Bangla speech (it contains English work words). Reply with ONE JSON object only: "
                '{"heard": "exact transcript in Bangla script", "accent_score": 1-10 (10 = sounds exactly like a native Bangladeshi from Dhaka), '
                '"english_words_score": 1-10 (10 = English words said the way Bangladeshis say them), "wrong": ["word -> how it sounded / what is off"], '
                '"note": "one short line"}')


def check(ws_id=0, samples=None):
    """Voice self-check: speak the samples with the real voice, then let Gemini listen and judge the accent."""
    import json as _j
    out = []
    for t in (samples or CHECK_SAMPLES)[:5]:
        row = {"text": t, "spoken": bn_for_voice(t, ws_id)}
        try:
            audio, eng = synth(t, "bn-BD", ws_id)
            row["engine"] = eng
        except Exception as e:
            row["error"] = f"voice: {e}"; out.append(row); continue
        if not db.get_setting_ws(ws_id, "key_gemini"):
            row["error"] = "Gemini key nai, tai shune bichar kora gelo na"; out.append(row); continue
        try:
            raw = _gemini_stt(audio, "bn-BD", ws_id, prompt=CHECK_PROMPT)
            m = re.search(r"\{.*\}", raw, re.S)
            row.update(_j.loads(m.group(0)) if m else {"heard": raw})
        except Exception as e:
            row["error"] = f"shona gelo na: {e}"
        out.append(row)
    return out


def _groq_stt(audio, lang, key):
    """Groq Whisper large-v3: free 8 hours of audio a day, about a second for a short sentence."""
    ext = {"audio/mpeg": "mp3", "audio/wav": "wav", "audio/ogg": "ogg", "audio/mp4": "m4a"}.get(audio_mime(audio), "webm")
    r = httpx.post("https://api.groq.com/openai/v1/audio/transcriptions", timeout=httpx.Timeout(40, connect=10),
                   headers={"Authorization": "Bearer " + key},
                   data={"model": db.get_setting("groq_stt_model", "whisper-large-v3"), "language": lang_code(lang), "response_format": "json",
                         "prompt": "Bangla ar English mishano kotha: client, meeting, website, task." if lang_code(lang) == "bn" else ""},
                   files={"file": (f"speech.{ext}", audio, audio_mime(audio))})
    r.raise_for_status()
    return (r.json().get("text") or "").strip()


def transcribe(audio, lang="en-US", ws_id=0):
    """Returns (text, engine). Tries the chosen engine, else free local first, then cloud keys."""
    pick = db.get_setting("stt_engine", "auto")
    order = ["whisper", "groq", "gemini", "openai"] if pick == "auto" else [pick]
    errs = []
    for e in order:
        try:
            if e == "whisper" and _has("faster_whisper"):
                return _whisper(audio, lang), "whisper"
            if e == "groq":
                from . import cloudslots
                gk = cloudslots.key_for("groq")
                if gk:
                    return _groq_stt(audio, lang, gk), "groq"
                continue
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
BN_PROMPT = ("Rewrite the text as natural SPOKEN Bangla in Bangla script (বাংলা), exactly how a Bangladeshi from Dhaka would say it out loud "
             "(standard cholito bhasha, Bangladeshi words: 'পানি', 'আচ্ছা', 'ঠিক আছে'; not Kolkata forms). Same meaning — do not add, drop or answer anything. "
             "Write English/tech words in Bangla letters the way Bangladeshis say them — Bangladeshi English: t/d as ট/ড, British-style vowels "
             "(website -> ওয়েবসাইট, client -> ক্লায়েন্ট, update -> আপডেট, doctor -> ডক্টর, class -> ক্লাস, marketing -> মার্কেটিং, PDF -> পিডিএফ). "
             "Write numbers, times and money as spoken words (4tay -> চারটায়, 10:30 PM -> রাত সাড়ে দশটা, 3 ta -> তিনটা, ৳500 -> পাঁচশো টাকা). "
             "Short sentences with commas for natural pauses. No emojis, no markdown. Reply with the rewritten text only.")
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
    if db.get_setting("tts_bn_convert", "fast") == "ai":      # default: instant local converter (AI adds ~1-2 s per sentence)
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


def bn_for_voice(text, ws_id=0):
    """Text -> what a Bangladeshi would actually say: Bangla script, English words in Bangla letters, numbers/times as words."""
    from . import banglish, bn_speech
    t = bn_speech.normalize(to_bangla_script(text, ws_id))      # times first, so "10:00 PM" is not read as letters
    if db.get_setting("tts_banglish", "1") == "1":
        t = banglish.to_bangla(t)            # leftover Latin words (task titles, names) -> Bangla letters, so no English accent mid-sentence
    return bn_speech.normalize(t)


GEMINI_STYLE = ("Read this aloud in Bangla with a natural Bangladeshi accent (Dhaka standard, cholito bhasha), warm and friendly, "
                "like a helpful colleague talking — relaxed conversational speed, natural pauses at commas: ")


def _wav(pcm, rate=24000):
    import struct
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) +
            b"data" + struct.pack("<I", len(pcm)) + pcm)


def _gemini_tts(text, ws_id=0):
    from . import providers
    k = providers.key("gemini", ws_id)
    if not k:
        raise RuntimeError("gemini key nai")
    m = db.get_setting("tts_gemini_model", "gemini-2.5-flash-preview-tts") or "gemini-2.5-flash-preview-tts"
    female = any(x in (db.get_setting("tts_voice_bn", "") or "") for x in ("Nabanita", "Tanishaa"))
    vname = db.get_setting("tts_gemini_voice", "") or ("Kore" if female else "Puck")
    body = {"contents": [{"parts": [{"text": GEMINI_STYLE + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": vname}}}}}
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", json=body,
                   headers={"x-goog-api-key": k}, timeout=httpx.Timeout(25, connect=5))
    r.raise_for_status()
    part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
    rate = int((re.search(r"rate=(\d+)", part.get("mimeType", "")) or [0, 24000])[1])
    return _wav(base64.b64decode(part["data"]), rate)


def plan(text, lang="en-US", ws_id=0):
    """Decide what will be said and how (no audio yet). -> dict or raises 'browser voice'."""
    text = EMOJI.sub(" ", text).strip()[:900]
    eng, lc = tts_engine(), lang_code(lang)
    if lc == "bn" and eng != "browser":
        text = bn_for_voice(text, ws_id)
    if eng == "browser" or not text:
        raise RuntimeError("browser voice")
    voice = db.get_setting(f"tts_voice_{lc}") or EDGE_VOICES[lc]
    # Bangla neural voice sounds more natural (less hurried) a little slower than its default
    rate = db.get_setting(f"tts_rate_{lc}") or db.get_setting("tts_rate", "") or ("-6%" if lc == "bn" else "+0%")
    if not re.match(r"^[+-]\d{1,2}%$", rate):
        rate = "-6%" if lc == "bn" else "+0%"
    use_gem = lc == "bn" and db.get_setting("tts_engine_bn", "edge") == "gemini"
    key = hashlib.sha1(f"{eng}|{use_gem}|{voice}|{rate}|{text}".encode()).hexdigest()
    return {"text": text, "eng": eng, "voice": voice, "rate": rate, "gem": use_gem, "key": key, "ws": ws_id}


def cache_file(p):
    return CACHE / (p["key"] + ".mp3")


def save_cache(p, data):
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_file(p).write_bytes(data)
    for old in sorted(CACHE.glob("*.mp3"), key=lambda x: x.stat().st_mtime)[:-300]:   # keep the cache small
        old.unlink(missing_ok=True)


def render(p):
    """The whole audio for a plan (used when it cannot be streamed). -> (bytes, engine)"""
    f = cache_file(p)
    if f.exists():
        return f.read_bytes(), p["eng"]
    data, eng = b"", p["eng"]
    if p["gem"]:
        try:
            data, eng = _gemini_tts(p["text"], p["ws"]), "gemini"
        except Exception as e:
            log.info("gemini voice skipped (%s), using edge", e)
            data, eng = b"", p["eng"]
    if data:
        pass
    elif eng == "edge":
        data = asyncio.run(_edge(p["text"], p["voice"], p["rate"]))
    elif eng == "openai":
        r = httpx.post("https://api.openai.com/v1/audio/speech", timeout=60,
                       headers={"Authorization": "Bearer " + db.get_setting_ws(p["ws"], "key_openai")},
                       json={"model": "gpt-4o-mini-tts", "voice": db.get_setting("tts_voice_openai", "coral"), "input": p["text"], "response_format": "mp3"})
        r.raise_for_status(); data = r.content
    else:
        raise RuntimeError("unknown tts engine")
    if not data:
        raise RuntimeError("empty audio")
    save_cache(p, data)
    return data, eng


def synth(text, lang="en-US", ws_id=0):
    """Returns (audio bytes — mp3, or wav for the Gemini voice — , engine) or raises. Phrases are cached on disk."""
    return render(plan(text, lang, ws_id))


# Streaming: the browser asks for an id (instant), then plays /voice/stream/<id> while the audio is still being made,
# so the first word is heard ~1 second after the sentence is ready instead of after the whole sentence is synthesized.
JOBS = {}


def prepare(text, lang="en-US", ws_id=0):
    import uuid
    p = plan(text, lang, ws_id)
    now = time.time()
    for k in [k for k, v in JOBS.items() if now - v["ts"] > 300]:
        JOBS.pop(k, None)
    jid = uuid.uuid4().hex
    JOBS[jid] = p | {"ts": now}
    return jid, p


async def stream(jid):
    """Async generator of mp3 chunks for a prepared job (edge voice streams; others are sent whole)."""
    p = JOBS.get(jid)
    if not p:
        return
    f = cache_file(p)
    if f.exists():
        yield f.read_bytes(); return
    if p["eng"] == "edge" and not p["gem"]:
        import edge_tts
        buf = bytearray()
        async for ch in edge_tts.Communicate(p["text"], p["voice"], rate=p["rate"]).stream():
            if ch["type"] == "audio":
                buf += ch["data"]
                yield bytes(ch["data"])
        if buf:
            save_cache(p, bytes(buf))
        return
    from starlette.concurrency import run_in_threadpool
    data, _ = await run_in_threadpool(render, p)
    yield data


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
