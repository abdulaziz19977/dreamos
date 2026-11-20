"""Offline wake-word — say "ok Don" and DreamOS answers, even when you are not touching the page. Recognition runs ON THIS PC (Vosk, no internet,
no cloud): the microphone audio is never recorded, saved or sent anywhere; it is only matched against the wake phrases.

  wake on         start listening (owner only; saved, so it also starts when DreamOS starts)
  wake off        stop listening
  wake status     is it on, what it listens for, what is missing
  wake setup      pip install vosk sounddevice (asks permission)
One-time model: download "vosk-model-small-en-us-0.15" from https://alphacephei.com/vosk/models , unzip so that the folder
  <DreamOS data>/models/vosk/vosk-model-small-en-us-0.15   exists (or set setting wake_model to the model folder). DreamOS does not download it for you,
  because the model provider publishes no checksum to verify it.
The phrases come from the assistant's name (Settings → assistant_name): "ok <name>", "okay <name>", "hey <name>". The open DreamOS page polls /api/wake and,
when the word is heard, does the same as typing "ok Don" (the greeting + today's tasks). The page must be open (it can be minimised); a tab closed = nobody to answer.
"""
import json
import re
import threading
import time
from pathlib import Path

from . import db

STATE = {"on": False, "events": [], "thread": None, "stop": None, "err": "", "listening_since": 0}
LOCK = threading.Lock()
RATE, BLOCK = 16000, 4000
COOLDOWN = 4.0


def name():
    try:
        from . import persona
        return persona.name().lower()
    except Exception:
        return "don"


def phrases():
    n = name()
    return [f"ok {n}", f"okay {n}", f"hey {n}"]


def norm(t):
    return re.sub(r"[^a-z0-9ঀ-৿ ]+", " ", str(t or "").lower()).split()


def matches(text, phr=None):
    """True when a recognised text contains a wake phrase as whole words."""
    words = " " + " ".join(norm(text)) + " "
    return any(" " + " ".join(norm(p)) + " " in words for p in (phr or phrases()))


def model_dir():
    custom = db.get_setting("wake_model", "").strip()
    if custom and Path(custom).is_dir():
        return Path(custom)
    base = db.DATA / "models" / "vosk"
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if d.is_dir() and ((d / "am").is_dir() or (d / "conf").is_dir()):
                return d
    return None


def missing_packages():
    out = []
    for mod in ("vosk", "sounddevice"):
        try:
            __import__(mod)
        except Exception:
            out.append(mod)
    return out


def fire():
    with LOCK:
        STATE["events"].append(time.time())
        del STATE["events"][:-20]


def poll(since=0.0):
    with LOCK:
        ev = [t for t in STATE["events"] if t > since]
    return {"on": STATE["on"], "events": ev, "now": time.time(), "phrases": phrases() if STATE["on"] else []}


def listen_loop(read, recognizer, stop, on_wake, phr=None, clock=time.time):
    """Core loop (kept free of any hardware so it can be tested): read() -> bytes|None. Returns when stop is set or read() returns None."""
    last = -1e9
    while not stop.is_set():
        data = read()
        if data is None:
            break
        if not data:
            continue
        try:
            if recognizer.AcceptWaveform(data):
                txt = json.loads(recognizer.Result()).get("text", "")
            else:
                txt = json.loads(recognizer.PartialResult()).get("partial", "")
        except Exception:
            continue
        if txt and matches(txt, phr) and clock() - last >= COOLDOWN:
            last = clock()
            try:
                on_wake()
            finally:
                try:
                    recognizer.Reset()
                except Exception:
                    pass


def _open_hardware():
    """-> (read, recognizer, closer). Imports are here so the rest works without the packages."""
    import sounddevice as sd
    import vosk
    md = model_dir()
    try:
        vosk.SetLogLevel(-1)
    except Exception:
        pass
    rec = vosk.KaldiRecognizer(vosk.Model(str(md)), RATE, json.dumps(phrases() + ["[unk]"]))
    stream = sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, dtype="int16", channels=1)
    stream.start()

    def read():
        buf, _over = stream.read(BLOCK)
        return bytes(buf)

    def close():
        try:
            stream.stop(); stream.close()
        except Exception:
            pass
    return read, rec, close


def start(opener=None):
    """-> (ok, message). `opener` is for tests."""
    if STATE["on"]:
        return True, "Aage-i chalu ache."
    if opener is None:
        miss = missing_packages()
        if miss:
            return False, "Package nai: " + ", ".join(miss) + ". `wake setup` bolo (ba `pip install vosk sounddevice`)."
        if not model_dir():
            return False, ("Voice model nai. https://alphacephei.com/vosk/models theke 'vosk-model-small-en-us-0.15' nambao, unzip kore ei folder-e rakho:\n"
                           f"  {db.DATA / 'models' / 'vosk'}\\vosk-model-small-en-us-0.15\n(ba setting wake_model-e model folder-er path dao). Tarpor abar `wake on`.")
    try:
        read, rec, close = (opener or _open_hardware)()
    except Exception as e:
        STATE["err"] = f"{type(e).__name__}: {str(e)[:160]}"
        return False, f"Mic/engine chalu hoy ni: {STATE['err']} (mic permission / onno app mic ধরে রেখেছে?)"
    stop = threading.Event()
    STATE.update(on=True, stop=stop, err="", listening_since=time.time())

    def work():
        try:
            listen_loop(read, rec, stop, fire)
        except Exception as e:
            STATE["err"] = f"{type(e).__name__}: {str(e)[:160]}"
        finally:
            close()
            STATE["on"] = False

    t = threading.Thread(target=work, daemon=True, name="wakeword")
    STATE["thread"] = t
    t.start()
    return True, "ok"


def stop():
    ev = STATE.get("stop")
    if ev:
        ev.set()
    t = STATE.get("thread")
    if t and t.is_alive():
        t.join(2)
    STATE["on"] = False


def boot():
    """Called at startup: resume listening when you left it on. Never raises."""
    try:
        if db.get_setting("wake_on") == "1":
            start()
    except Exception:
        pass


# ------------------------------------------------------------------ commands
RX = re.compile(r"^\s*wake(?:\s*-?\s*word)?\s+(on|off|status|setup)\s*[.!]*\s*$", re.I)


def detect(text):
    m = RX.match(text or "")
    return ("wake_" + m.group(1).lower(),) if m and len(text) < 60 else None


def _owner_only(ctx):
    try:
        from . import profile
        if getattr(ctx, "user", None) and ctx.user != profile.owner():
            return "⛔ Eta shudhu admin (Noman) korte pare."
    except Exception:
        pass
    return ""


def install_packages(ctx, runner=None):
    import subprocess
    import sys
    if not ctx.need("pc.install", "pip: vosk sounddevice", "Offline wake-word-er jonno Python package install (vosk, sounddevice — PyPI theke)"):
        return "⛔ Permission pai nai."
    run = runner or (lambda: subprocess.run([sys.executable, "-m", "pip", "install", "-q", "vosk", "sounddevice"], capture_output=True, text=True, timeout=900))
    try:
        r = run()
    except Exception as e:
        return f"Install hoy ni: {type(e).__name__}: {str(e)[:160]}"
    if getattr(r, "returncode", 1) != 0:
        return "Install fail:\n" + str((getattr(r, "stderr", "") or getattr(r, "stdout", ""))[-300:])
    import importlib
    importlib.invalidate_caches()
    return "✅ vosk + sounddevice install hoyeche. Ekhon voice model lagbe — `wake status` dekho, tarpor `wake on`."


def run(ctx, it):
    k = it[0]
    if k == "wake_status":
        miss, md = missing_packages(), model_dir()
        lines = [("🎙 Wake-word: CHALU — " + ", ".join(f"“{p}”" for p in phrases()) + " shunche (offline)") if STATE["on"] else "🎙 Wake-word: bondho",
                 f"Package: {'✅ ache' if not miss else '❌ nai: ' + ', '.join(miss) + ' (`wake setup`)'}",
                 f"Model: {'✅ ' + md.name if md else '❌ nai (`wake on` bolle kothay rakhte hobe bole dibo)'}"]
        if STATE["err"]:
            lines.append("Last error: " + STATE["err"])
        lines.append("Note: DreamOS page khola thakte hobe (minimise thakleo cholbe) — tahole-i uttor dibe.")
        return "\n".join(lines)
    bad = _owner_only(ctx)
    if bad:
        return bad
    if k == "wake_setup":
        return install_packages(ctx)
    if k == "wake_off":
        stop()
        db.set_setting("wake_on", "0")
        return "🎙 Wake-word bondho — mic ar shunche na."
    ok, msg = start()
    if not ok:
        return "⚠️ Wake-word chalu hoy ni. " + msg
    db.set_setting("wake_on", "1")
    return ("🎙 Wake-word chalu. Bolo " + " / ".join(f"“{p}”" for p in phrases()) + ".\n"
            "Mic ei PC-te-i shuna hocche (offline); kono audio save ba pathano hoy na. DreamOS page khola thakte hobe. Bondho: `wake off`.")
