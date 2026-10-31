"""Extensions: three open-source projects wired into DreamOS as tools. They run as separate processes in data/ext/, never inside DreamOS.
  hyperframes   (Apache-2.0)  HTML -> MP4 video.  DreamOS's own AI writes the HTML, HyperFrames renders it.
  tradingagents (Apache-2.0)  multi-agent stock/crypto ANALYSIS. Research only: DreamOS never places trades.
  mirofish      (AGPL-3.0)    multi-agent simulation/prediction web app. Run as its own service; DreamOS only starts/stops it and links to it."""
import json, os, re, shutil, subprocess, sys, threading, time, shlex
from pathlib import Path
from . import db, providers
from .log import log

EXT = db.DATA / "ext"
WIN = os.name == "nt"
REG = {
    "hyperframes": {"label": "HyperFrames — AI video maker (HTML→MP4)", "repo": "https://github.com/heygen-com/hyperframes.git", "needs": ["git", "node22", "ffmpeg"], "license": "Apache-2.0"},
    "tradingagents": {"label": "TradingAgents — multi-agent market analysis (research only)", "repo": "https://github.com/TauricResearch/TradingAgents.git", "needs": ["git", "python311"], "license": "Apache-2.0"},
    "mirofish": {"label": "MiroFish — swarm simulation / prediction", "repo": "https://github.com/666ghj/MiroFish.git", "needs": ["git", "node", "uv"], "license": "AGPL-3.0 (separate service)"},
}
JOBS = {k: {"status": "idle", "log": ""} for k in REG}
PROC = {}


def _run(cmd, cwd=None, env=None, timeout=1800):
    return subprocess.run(cmd, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True, timeout=timeout, shell=isinstance(cmd, str))


def _ver(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, shell=WIN)
        return (r.stdout or r.stderr).strip()
    except Exception:
        return ""


def has_need(n):
    if n == "git": return bool(shutil.which("git"))
    if n == "ffmpeg": return bool(shutil.which("ffmpeg"))
    if n == "uv": return bool(shutil.which("uv"))
    if n == "node": return bool(shutil.which("node"))
    if n == "node22":
        m = re.match(r"v?(\d+)", _ver(["node", "-v"]))
        return bool(m and int(m.group(1)) >= 22)
    if n == "python311": return sys.version_info >= (3, 11)
    return False


HINT = {"git": "git install koro (git-scm.com)", "node22": "Node.js 22+ install koro (nodejs.org, LTS)", "node": "Node.js install koro (nodejs.org)",
        "ffmpeg": "FFmpeg install koro (Linux: sudo apt install ffmpeg | Windows: winget install ffmpeg)", "uv": "uv install koro (pip install uv)", "python311": "Python 3.11+ lage"}


def dir_of(n): return EXT / n


def installed(n):
    d = dir_of(n)
    if n == "hyperframes": return (d / "repo" / "skills").exists()
    if n == "tradingagents": return (d / "venv").exists() and (d / "repo").exists() and (d / ".ok").exists()
    if n == "mirofish": return (d / "repo" / "backend").exists() and (d / ".ok").exists()
    return False


def status():
    out = {}
    for n, r in REG.items():
        miss = [HINT[x] for x in r["needs"] if not has_need(x)]
        out[n] = {"label": r["label"], "license": r["license"], "installed": installed(n), "missing": miss,
                  "job": JOBS[n], "running": n in PROC and PROC[n].poll() is None}
    return out


def _venv_py(d): return str(d / "venv" / ("Scripts/python.exe" if WIN else "bin/python"))


def install_async(n):
    if n not in REG or JOBS[n]["status"] == "running":
        return False
    miss = [HINT[x] for x in REG[n]["needs"] if not has_need(x)]
    if miss:
        JOBS[n].update(status="error", log="Age eigulo install koro: " + "; ".join(miss)); return False
    JOBS[n].update(status="running", log="Source nameche (GitHub)…")

    def work():
        try:
            d = dir_of(n); d.mkdir(parents=True, exist_ok=True)
            if not (d / "repo").exists():
                r = _run(["git", "clone", "--depth", "1", REG[n]["repo"], str(d / "repo")], timeout=600)
                if r.returncode: raise RuntimeError("git clone fail: " + r.stderr[-300:])
            if n == "tradingagents":
                JOBS[n]["log"] = "Python venv + packages install hocche (kichu minute)…"
                if not (d / "venv").exists():
                    r = _run([sys.executable, "-m", "venv", str(d / "venv")]); 
                    if r.returncode: raise RuntimeError(r.stderr[-300:])
                r = _run([_venv_py(d), "-m", "pip", "install", "-q", str(d / "repo")], timeout=2400)
                if r.returncode: raise RuntimeError("pip fail: " + r.stderr[-400:])
                (d / ".ok").write_text("1")
            elif n == "mirofish":
                JOBS[n]["log"] = "Node + Python packages install hocche (kichu minute)…"
                repo = d / "repo"
                for cmd, cwd in (("npm install", repo), ("npm install", repo / "frontend"), ("uv sync", repo / "backend")):
                    r = _run(cmd, cwd=cwd, timeout=2400)
                    if r.returncode: raise RuntimeError(f"{cmd} fail: " + (r.stderr or r.stdout)[-400:])
                (d / ".ok").write_text("1")
            elif n == "hyperframes":
                JOBS[n]["log"] = "CLI warm-up hocche…"
                r = _run("npx --yes hyperframes --version", env=_hf_env(), timeout=600)
                if r.returncode: raise RuntimeError("npx hyperframes fail: " + (r.stderr or r.stdout)[-300:])
                try:  # keep a local GSAP copy so renders never depend on a CDN being reachable
                    import httpx
                    g = httpx.get("https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js", timeout=60, follow_redirects=True)
                    if g.status_code == 200 and len(g.content) > 20000: (d / "gsap.min.js").write_bytes(g.content)
                except Exception as e:
                    log.info("gsap cache skipped: %s", e)
            JOBS[n].update(status="done", log="Ready")
        except Exception as e:
            log.warning("ext install %s failed: %s", n, e)
            JOBS[n].update(status="error", log=str(e)[:500])
    threading.Thread(target=work, daemon=True).start()
    return True


# ---------------- HyperFrames: AI writes HTML, HyperFrames renders MP4 ----------------
def _hf_env():
    e = {"HYPERFRAMES_NO_TELEMETRY": "1", "DO_NOT_TRACK": "1", "HYPERFRAMES_SKIP_SKILLS": "1", "CI": "1"}
    bp = db.get_setting("browser_path")
    if bp: e["HYPERFRAMES_BROWSER_PATH"] = bp
    return e


RES = {"portrait": "portrait", "reel": "portrait", "square": "square", "landscape": "landscape", "youtube": "landscape"}


def _contract():
    f = dir_of("hyperframes") / "repo" / "skills" / "hyperframes" / "SKILL.md"
    try:
        t = f.read_text(encoding="utf-8")
        a = t.index("## Contract"); b = t.index("## Keep it editable")
        return t[a:b]
    except Exception:
        return ""


def _extract_html(t):
    m = re.search(r"```(?:html)?\s*(<!doctype.*?</html>)\s*```", t, re.S | re.I) or re.search(r"(<!doctype.*</html>)", t, re.S | re.I)
    return m.group(1) if m else ""


def make_video(run, prompt, fmt="portrait", seconds=10):
    from . import agent
    if not installed("hyperframes"):
        return "HyperFrames install kora nai. Control center > Extensions > Install chapo."
    if not run.need("shell.run", "hyperframes render", "Video render korte HyperFrames (node + ffmpeg) chalano"):
        return "Permission pai nai."
    name = "vid_" + run.id
    proj = EXT / "videos" / name; proj.parent.mkdir(parents=True, exist_ok=True)
    env = _hf_env()
    run.log("Project toiri…")
    r = _run(f'npx --yes hyperframes init "{proj}" --non-interactive --skip-skills --resolution {RES.get(fmt, "portrait")}', env=env, timeout=600)
    if r.returncode or not (proj / "index.html").exists():
        return "init fail: " + (r.stderr or r.stdout)[-400:]
    tpl = (proj / "index.html").read_text(encoding="utf-8")
    sysmsg = ("You write HyperFrames video compositions (HTML rendered to MP4 by seeking a paused GSAP timeline).\n" + _contract() +
              "\nReturn ONE complete index.html in a ```html block, based on the template given. Keep every timed element with class=\"clip\", data-start, data-duration, data-track-index. "
              f"Total length = root data-duration = {seconds} seconds. Use only the GSAP CDN script already in the template, no external images/fonts/network, no Math.random/Date.now. "
              "Make it look professional: strong typography, brand-like colors, clear hierarchy, smooth eased animation, text inside safe margins. If the text is Bangla/Arabic, use a font stack with system fallbacks and dir=rtl for Arabic.")
    user = f"Brief:\n{prompt}\n\nTemplate:\n{tpl}"
    html = ""
    for attempt in range(3):
        run.log(f"AI composition likhche… ({attempt + 1})")
        out = agent.llm(run.ws_id, sysmsg, user, "code")
        if out is None:
            return "AI connect nai (Settings e key dao)."
        html = _extract_html(out)
        if not html:
            user = "Your last reply had no complete ```html document. Return the full index.html.\n\nBrief:\n" + prompt + "\n\nTemplate:\n" + tpl; continue
        g = dir_of("hyperframes") / "gsap.min.js"
        if g.exists():
            shutil.copy(g, proj / "gsap.min.js")
            html = re.sub(r"https://cdn\.jsdelivr\.net/npm/gsap@[\w.\-]+/dist/gsap(\.min)?\.js", "gsap.min.js", html)
        (proj / "index.html").write_text(html, encoding="utf-8")
        c = _run("npx --yes hyperframes check --json", cwd=proj, env=env, timeout=300)
        rep = (c.stdout or "") + (c.stderr or "")
        if c.returncode == 0:
            break
        run.log("Check e issue, AI fix korche…")
        user = f"Fix every error in this composition and return the full index.html.\n\nCheck output:\n{rep[-2500:]}\n\nCurrent file:\n{html}\n\nBrief:\n{prompt}"
    run.log("Render hocche…")
    outp = proj / "out.mp4"
    r = _run(f'npx --yes hyperframes render -q looks -o "{outp}" .', cwd=proj, env=env, timeout=1800)
    if r.returncode or not outp.exists():
        return "Render fail: " + ((r.stderr or "") + (r.stdout or ""))[-700:] + "\n(Chrome na paile Settings e browser_path = Chrome/Chromium er path dao.)"
    ex = db.DATA / "exports"; ex.mkdir(exist_ok=True)
    fn = f"video_{run.id}.mp4"; shutil.copy(outp, ex / fn)
    return f"✅ Video ready: {fn} ({outp.stat().st_size // 1024} KB)\nProject folder (edit korte chaile): {proj}\n[[file:{fn}]]"


# ---------------- TradingAgents: analysis only ----------------
def _ta_env(ws_id):
    e = {"TRADINGAGENTS_NO_UPDATE_CHECK": "1", "TRADINGAGENTS_DATA_DIR": str(dir_of("tradingagents") / "data"), "TRADINGAGENTS_OUTPUT_LANGUAGE": "English"}
    for p in ("claude", "gemini", "openai", "local"):
        if not providers.available(p, ws_id): continue
        m = providers.model_name(p)
        if p == "claude": e.update(TRADINGAGENTS_LLM_PROVIDER="anthropic", ANTHROPIC_API_KEY=providers.key(p, ws_id))
        elif p == "gemini": e.update(TRADINGAGENTS_LLM_PROVIDER="google", GOOGLE_API_KEY=providers.key(p, ws_id))
        elif p == "openai": e.update(TRADINGAGENTS_LLM_PROVIDER="openai", OPENAI_API_KEY=providers.key(p, ws_id))
        else: e.update(TRADINGAGENTS_LLM_PROVIDER="ollama", OLLAMA_BASE_URL=db.get_setting("local_host", "http://127.0.0.1:11434") + "/v1")
        e.update(TRADINGAGENTS_QUICK_THINK_LLM=m, TRADINGAGENTS_DEEP_THINK_LLM=m, TRADINGAGENTS_MAX_DEBATE_ROUNDS="1", TRADINGAGENTS_MAX_RISK_ROUNDS="1")
        return e
    return None


TA_SCRIPT = ("import sys\nfrom tradingagents.default_config import DEFAULT_CONFIG\nfrom tradingagents.graph.trading_graph import TradingAgentsGraph\n"
             "ta=TradingAgentsGraph(debug=False,config=DEFAULT_CONFIG.copy())\n_,d=ta.propagate(sys.argv[1],sys.argv[2])\nprint('<<DECISION>>');print(d)\n")


def analyze(run, ticker, date=None):
    import datetime as dt
    ticker = ticker.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.\-=^]{1,15}", ticker):
        return "Ticker thik na."
    if not installed("tradingagents"):
        return "TradingAgents install kora nai. Control center > Extensions > Install."
    env = _ta_env(run.ws_id)
    if env is None:
        return "AI connect nai: Settings e Claude/GPT/Gemini key ba local model on koro."
    if not run.need("shell.run", f"tradingagents {ticker}", f"{ticker} er market analysis chalano (market data + AI credit khoroch hobe)"):
        return "Permission pai nai."
    date = date or (dt.date.today() - dt.timedelta(days=1)).isoformat()
    run.log(f"{ticker} analysis cholche ({date}) — 5-15 min lagte pare…")
    d = dir_of("tradingagents"); (d / "data").mkdir(exist_ok=True)
    r = _run([_venv_py(d), "-c", TA_SCRIPT, ticker, date], cwd=d / "repo", env=env, timeout=3000)
    out = r.stdout or ""
    if r.returncode or "<<DECISION>>" not in out:
        return "Analysis fail: " + (r.stderr or out)[-700:]
    dec = out.split("<<DECISION>>", 1)[1].strip()
    return (f"📊 {ticker} — AI multi-agent analysis ({date})\n\n{dec}\n\n⚠️ Eta shudhu research/idea, financial advice na. DreamOS kokhono nijei buy/sell kore na. "
            "Siddhanto tomar nijer, nijer risk e.")


# ---------------- MiroFish: start/stop as its own service ----------------
def mf_env(ws_id=1):
    e = {}
    for p, base in (("openai", "https://api.openai.com/v1"), ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/")):
        if providers.available(p, ws_id):
            e.update(LLM_API_KEY=providers.key(p, ws_id), LLM_BASE_URL=base, LLM_MODEL_NAME=providers.model_name(p)); break
    z = db.get_setting("key_zep")
    if z: e["ZEP_API_KEY"] = z
    return e


def mf_start(ws_id=1):
    if not installed("mirofish"): return "Install kora nai."
    if "mirofish" in PROC and PROC["mirofish"].poll() is None: return "Already cholche: http://localhost:3000"
    env = mf_env(ws_id)
    if "LLM_API_KEY" not in env: return "MiroFish er jonno GPT ba Gemini key lage (OpenAI-compatible). Settings e dao."
    if "ZEP_API_KEY" not in env: return "MiroFish er jonno Zep memory key lage (free: app.getzep.com). Settings e key_zep dao."
    repo = dir_of("mirofish") / "repo"
    PROC["mirofish"] = subprocess.Popen("npm run dev", shell=True, start_new_session=not WIN, cwd=repo, env={**os.environ, **env}, stdout=open(dir_of("mirofish") / "run.log", "ab"), stderr=subprocess.STDOUT)
    return "Chalu hocche — 20-30 sec por http://localhost:3000"


def mf_stop():
    p = PROC.pop("mirofish", None)
    if p and p.poll() is None:
        if WIN: subprocess.run(f"taskkill /F /T /PID {p.pid}", shell=True)
        else:
            try:
                import signal; os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            except Exception:
                p.terminate()
    return "Bondho"
