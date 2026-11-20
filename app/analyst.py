"""Data analysis in chat — "analyze <file>: <question>" (CSV / Excel / JSON). The AI writes a short Python script, you SEE the code in the
permission prompt, and only after your OK it runs on your PC and the real output comes back (no guessing numbers from a big paste).

  analyze C:\\data\\sales.csv: kon mashe sob cheye beshi bikri?       (also: analyse / data: / bishleshon:)
  an attached .csv/.xlsx/.json + "analyze koro / total koto / average / top 5 / chart data" in chat does the same

How it runs:  your file is loaded for the script as `rows` (list of dicts) and `columns`, plus `df` (pandas) when pandas is installed.
The script may only use pandas / numpy / math / statistics / json / csv / datetime / collections / re / itertools (+ matplotlib.pyplot for ONE chart);
it is checked before it is shown (no file access, no network, no os/sys/subprocess, no eval/exec) and runs in layers:
  1. AST allowlist (imports, names, attributes)      2. runtime import guard (the script itself can import only the allowlist)
  3. network sockets disabled inside the process      + `unshare -rn` (own empty network namespace) when this Linux allows it
  4. CPU / memory / file-size limits (Linux/macOS)    5. throw-away temp folder, whitelisted env, 30 s kill, output capped
A chart: the script calls plt.savefig("name.png") (a literal file name, nothing else); the PNG is checked and shown inline in chat.
Honest limit: this is the strictest a plain Python process can be on Windows, but it is NOT a container — on Windows there is no kernel-level
network/memory jail without Docker. The real gate is still YOU reading the code in the permission prompt. `analysis sandbox` lists what is active.
"""
import ast
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import db

PLOT_MODULES = {"matplotlib", "matplotlib.pyplot"}
ALLOWED_IMPORTS = {"matplotlib", "pandas", "numpy", "math", "statistics", "json", "csv", "datetime", "collections", "re", "itertools", "decimal", "fractions", "calendar", "functools", "operator"}
BAD_NAMES = {"open", "exec", "eval", "compile", "__import__", "input", "breakpoint", "globals", "locals", "vars", "getattr", "setattr", "delattr", "exit", "quit", "memoryview"}
BAD_ATTRS = {"read_csv", "read_excel", "read_json", "read_html", "read_sql", "read_parquet", "read_pickle", "read_clipboard", "to_csv", "to_excel", "to_json", "to_pickle",
             "to_parquet", "to_sql", "to_clipboard", "load", "loads_file", "system", "popen", "remove", "unlink", "rmdir", "rmtree", "mkdir", "write_text", "write_bytes",
             "read_text", "read_bytes", "urlopen", "connect", "fromfile", "tofile", "savetxt", "loadtxt", "genfromtxt", "save", "savez", "eval", "query_file",
             "imread", "imsave", "rc_file", "rc_file_defaults", "os", "sys", "subprocess", "builtins", "importlib", "io", "shutil", "pathlib", "socket", "ctypes",
             "listdir", "walk", "scandir", "environ", "getenv", "putenv", "modules", "spawn", "fork", "startfile", "show", "ion", "get_backend", "switch_backend",
             "animation", "FuncAnimation", "ArtistAnimation", "cbook", "testing", "sphinxext", "tests", "print_figure", "print_png", "print_pdf", "print_svg",
             "print_jpg", "print_jpeg", "print_tif", "print_tiff", "print_raw", "print_rgba", "print_ps", "print_eps", "print_webp", "memmap", "fromregex", "DataSource",
             "HDFStore", "ExcelWriter", "to_xml", "to_hdf", "to_feather", "to_stata", "to_gbq", "to_orc", "to_latex"}
TEXT_OUT = {"to_string", "to_markdown", "to_html"}
EXT = {".csv", ".tsv", ".xlsx", ".xlsm", ".json"}
MAX_ROWS = 200_000
TIMEOUT = 30
MAX_OUT = 5000
MAX_PNG = 2_000_000
MAX_CHARTS = 3
PNG_RX = re.compile(r"^[A-Za-z0-9_\-]{1,40}\.png$")

SYS = ("You write ONE short Python script (max 40 lines) that answers a question about a dataset. The data is ALREADY loaded: `rows` = list of dicts "
       "(every value is a str/int/float/None), `columns` = list of column names" + "{pandas}" + ". Rules: print() the final numbers/tables you need — plain text, "
       "short. No file access, no network, no input(). {plot} Allowed imports: pandas, numpy, math, statistics, json, csv, datetime, collections, re, "
       "itertools. Convert numeric text carefully (strip commas / currency, handle empty). If a column you need does not exist, print which columns exist. "
       "Output ONLY the code, no explanation, no markdown fence.")


PLOT_ON = ("If a chart helps (or is asked for): `import matplotlib.pyplot as plt`, draw ONE clear chart with a title and axis labels, "
           "`plt.tight_layout()` then `plt.savefig('chart.png')` (file name = letters/digits/_/- + .png, a literal string) — never plt.show(), never another path.")
PLOT_OFF = "No plotting (matplotlib is not installed)."


def has_matplotlib():
    import importlib.util
    return importlib.util.find_spec("matplotlib") is not None


def check_code(code):
    """-> error string or '' when the script is acceptable."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"syntax error line {e.lineno}"
    ok_save = set()
    nodes = list(ast.walk(tree))
    for n in nodes:
        if isinstance(n, ast.Import):
            for a in n.names:
                root = a.name.split(".")[0]
                if root not in ALLOWED_IMPORTS or (root == "matplotlib" and a.name not in PLOT_MODULES):
                    return f"import '{a.name}' allowed na"
        elif isinstance(n, ast.ImportFrom):
            mod = n.module or ""
            if mod.split(".")[0] not in ALLOWED_IMPORTS or n.level:
                return f"import '{n.module}' allowed na"
            if mod.split(".")[0] == "matplotlib" and (mod not in PLOT_MODULES or (mod == "matplotlib" and any(a.name != "pyplot" for a in n.names))):
                return f"import '{n.module}' allowed na"
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "savefig":
            a0 = n.args[0] if n.args else None
            if not (isinstance(a0, ast.Constant) and isinstance(a0.value, str) and PNG_RX.match(a0.value)):
                return "savefig-e shudhu 'name.png' (letters/digits/_/-) dewa jabe"
            if len(n.args) > 1 or any(k.arg in ("fname", "format", "metadata", "backend") for k in n.keywords):
                return "savefig-e shudhu file-er naam dewa jabe"
            ok_save.add(id(n.func))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in TEXT_OUT:
            if n.args or any(k.arg in ("buf", "path_or_buf", "fname", "path", "excel_writer") for k in n.keywords):
                return f"'.{n.func.attr}()' file-e likhte parbe na (shudhu print korte parbe)"
        elif isinstance(n, ast.Name) and (n.id in BAD_NAMES or (n.id.startswith("_") and len(n.id) > 1)):
            return f"'{n.id}' allowed na"
        elif isinstance(n, ast.Attribute):
            if n.attr.startswith("__") or n.attr in BAD_ATTRS or n.attr.startswith("read_"):
                return f"'.{n.attr}' allowed na"
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and ("__" in n.value and "import" in n.value):
            return "suspicious string"
    for n in nodes:                                  # savefig may only be CALLED directly (no `f = plt.savefig` tricks)
        if isinstance(n, ast.Attribute) and n.attr == "savefig" and id(n) not in ok_save:
            return "savefig shudhu sorasori call kora jabe"
    return ""


def load_rows(path):
    """-> (rows, columns). Raises ValueError with a readable message."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".csv", ".tsv"):
        with open(p, newline="", encoding="utf-8-sig", errors="replace") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            except Exception:
                dialect = csv.excel_tab if ext == ".tsv" else csv.excel
            rows = [dict(r) for _, r in zip(range(MAX_ROWS), csv.DictReader(f, dialect=dialect))]
    elif ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        head = [str(h) if h is not None else f"col{i}" for i, h in enumerate(next(it, []))]
        rows = [{h: v for h, v in zip(head, r)} for _, r in zip(range(MAX_ROWS), it)]
        wb.close()
    elif ext == ".json":
        j = json.loads(p.read_text(encoding="utf-8", errors="replace"))
        if isinstance(j, dict):
            j = next((v for v in j.values() if isinstance(v, list)), [j])
        rows = [r if isinstance(r, dict) else {"value": r} for r in j[:MAX_ROWS]]
    else:
        raise ValueError(f"{ext} file porte parbo na (csv / xlsx / json)")
    cols = list(rows[0].keys()) if rows else []
    if not rows:
        raise ValueError("file-e kono row nai")
    return rows, [str(c) for c in cols]


def has_pandas():
    import importlib.util
    return importlib.util.find_spec("pandas") is not None


def profile_text(rows, cols):
    lines = [f"{len(rows)} rows, {len(cols)} columns: " + ", ".join(cols[:40])]
    for r in rows[:3]:
        lines.append(json.dumps({k: (str(v)[:30] if v is not None else None) for k, v in list(r.items())[:20]}, ensure_ascii=False, default=str))
    return "\n".join(lines)


PRELUDE = '''import json as _j
rows = _j.load(open("_data.json", encoding="utf-8"))
del _j
columns = list(rows[0].keys()) if rows else []
try:
    import numpy as np
    import pandas as pd
    df = pd.DataFrame(rows)
except Exception:
    pd = None
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import io as _w
    _f = plt.figure(); _f.add_subplot(111).plot([0, 1]); _f.savefig(_w.BytesIO(), format="png"); plt.close(_f)   # warm the Agg backend BEFORE the guards
    del _w, _f
except Exception:
    pass


def _install():
    import builtins as _b, io as _io, os as _os, socket as _sock, sys as _sys
    try:
        import resource as _r                       # Linux / macOS only
        for _lim, _v in ((_r.RLIMIT_CPU, %(cpu)d), (_r.RLIMIT_AS, 3 * 1024 ** 3), (_r.RLIMIT_FSIZE, 25 * 1024 ** 2)):
            try:
                _r.setrlimit(_lim, (_v, _v))
            except Exception:
                pass
    except Exception:
        pass

    def _no(*a, **k):
        raise OSError("network DreamOS analysis-e bondho")

    class _NoSock:
        def __init__(self, *a, **k):
            _no()
    for _n in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex", "create_server"):
        setattr(_sock, _n, _no)
    _sock.socket = _NoSock
    _cwd = _os.path.normcase(_os.path.realpath("."))
    _open = _b.open

    def _safe_open(f, mode="r", *a, **k):
        if isinstance(mode, str) and any(c in mode for c in "wax+"):
            try:
                p = _os.path.normcase(_os.path.realpath(_os.fsdecode(f)))
            except Exception:
                p = ""
            if p != _cwd and not p.startswith(_cwd + _os.sep):
                raise PermissionError("shudhu temp folder-e likha jay")
        return _open(f, mode, *a, **k)
    _b.open = _safe_open
    _io.open = _safe_open
    _imp = _b.__import__
    _OK = %(ok)r

    def _guard_import(name, globals=None, locals=None, fromlist=(), level=0):
        try:
            caller = _sys._getframe(1).f_globals.get("__name__")          # who is REALLY importing (C extensions report __main__ as globals)
        except Exception:
            caller = None
        if caller == "__main__":
            root = name.split(".")[0]
            if level or root not in _OK:
                raise ImportError("import '%%s' allowed na" %% name)
            if root == "matplotlib" and (name not in ("matplotlib", "matplotlib.pyplot") or any(x != "pyplot" for x in (fromlist or ()))):
                raise ImportError("import '%%s' allowed na" %% name)
        return _imp(name, globals, locals, fromlist, level)
    _b.__import__ = _guard_import


_install()
del _install
'''


def _unshare_ok():
    """Linux only: can we start the script in its own empty network namespace (no interfaces at all)?"""
    global _UNSHARE
    if _UNSHARE is None:
        _UNSHARE = False
        import shutil
        if sys.platform.startswith("linux") and shutil.which("unshare"):
            try:
                _UNSHARE = subprocess.run(["unshare", "-rn", "true"], capture_output=True, timeout=5).returncode == 0
            except Exception:
                _UNSHARE = False
    return _UNSHARE


_UNSHARE = None


_DOCKER = {}


def docker_ok():
    """Docker sandbox is used only when YOU turn it on (setting sandbox_docker=1) and the daemon answers."""
    from . import db
    if db.get_setting("sandbox_docker", "0") != "1":
        return False
    import shutil
    if not shutil.which("docker"):
        return False
    now = time.time()
    if now - _DOCKER.get("t", 0) > 120:
        try:
            _DOCKER["ok"] = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=8).returncode == 0
        except Exception:
            _DOCKER["ok"] = False
        _DOCKER["t"] = now
    return bool(_DOCKER.get("ok"))


def docker_image():
    from . import db
    img = db.get_setting("sandbox_image", "") or "dreamos-sandbox"
    return img if re.match(r"^[\w][\w./:-]{0,120}$", img) else "dreamos-sandbox"


def docker_cmd(td):
    """A real container: no network, read-only root, no capabilities, memory / CPU / process limits, only the temp folder mounted."""
    user = ["--user", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []
    return ["docker", "run", "--rm", *user, "--network", "none", "--read-only", "--tmpfs", "/tmp:size=64m", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", "768m", "--memory-swap", "768m", "--cpus", "1", "--pids-limit", "128", "-e", "MPLBACKEND=Agg", "-e", "MPLCONFIGDIR=/tmp", "-e", "PYTHONIOENCODING=utf-8",
            "-e", "PYTHONDONTWRITEBYTECODE=1", "-v", f"{td}:/work", "-w", "/work", docker_image(), "python", "-I", "_run.py"]


DOCKERFILE = "FROM python:3.12-slim\nRUN pip install --no-cache-dir pandas matplotlib\nWORKDIR /work\n"


def docker_build(ctx):
    """`analysis sandbox build` — builds the small image (python + pandas + matplotlib). Needs internet once."""
    import shutil
    if not shutil.which("docker"):
        return "Docker install kora nai. Docker Desktop install kore abar chalao."
    if not ctx.need("agent.shell", str(Path(tempfile.gettempdir())), "Sandbox image banabo: docker build -t dreamos-sandbox (python:3.12-slim + pandas + matplotlib; ekbar internet lagbe)"):
        return "⛔ Permission pai nai."
    with tempfile.TemporaryDirectory(prefix="dreamos_img_") as td:
        (Path(td) / "Dockerfile").write_text(DOCKERFILE)
        try:
            r = subprocess.run(["docker", "build", "-t", "dreamos-sandbox", td], capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired:
            return "docker build 15 minute-e shesh hoy ni."
    if r.returncode:
        return "❌ docker build fail: " + (r.stderr or r.stdout)[-300:]
    from . import db
    db.set_setting("sandbox_docker", "1")
    _DOCKER.clear()
    return "✅ `dreamos-sandbox` image ready, Docker sandbox ON (`sandbox_docker` = 1). `analysis sandbox` diye dekho."


def sandbox_status():
    """-> list of (layer, active) — what really protects a run on THIS machine."""
    posix = os.name == "posix"
    return [("AST allowlist (imports/names/attributes)", True), ("runtime import guard", True), ("python sockets disabled", True),
            ("Docker container (no network, read-only, memory/CPU/process limit)", docker_ok()),
            ("kernel network jail (unshare -rn)", _unshare_ok()), ("write only inside temp folder", True),
            ("CPU / memory / file-size limits", posix), ("whitelisted env + temp folder", True), (f"{TIMEOUT}s hard kill, output capped", True)]


def sandbox_text():
    L = sandbox_status()
    lines = ["🔒 Analysis sandbox (ei PC-te ja ja chalu):"] + [("• ✅ " if on else "• ➖ ") + n for n, on in L]
    miss = [n for n, on in L if not on]
    if miss:
        lines.append("\n➖ jeta nai: " + ", ".join(miss))
    if not docker_ok():
        lines.append("Docker sandbox chalu korte: Docker Desktop install → `analysis sandbox build` (image banay, tarpor nijei ON hoy).")
        lines.append("Honest kotha: Docker chhara eta container na. Code ta tumi permission prompt-e dekhe approve koro — oitai asol gate.")
    else:
        lines.append(f"Docker ON — code `{docker_image()}` container-e chole (network nai, shudhu temp folder).")
    return "\n".join(lines)


def _collect_charts(td):
    """PNGs the script wrote -> copied into data/images as chart_<hash>.png (only real, small PNGs). -> [name]"""
    import hashlib
    import shutil
    out = []
    for f in sorted(Path(td).glob("*.png"))[:MAX_CHARTS]:
        try:
            if f.stat().st_size > MAX_PNG or f.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
                continue
            h = hashlib.sha1(f.read_bytes()).hexdigest()[:10]
            dst = db.DATA / "images"
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dst / f"chart_{h}.png")
            out.append(f"chart_{h}.png")
        except Exception:
            continue
    return out


def execute_ex(code, rows):
    """Run the checked script in an isolated temp dir. -> (ok, output, [chart png names])"""
    err = check_code(code)
    if err:
        return False, "Code safety check fail: " + err, []
    with tempfile.TemporaryDirectory(prefix="dreamos_an_") as td:
        (Path(td) / "_data.json").write_text(json.dumps(rows, ensure_ascii=False, default=str), encoding="utf-8")
        (Path(td) / "_run.py").write_text((PRELUDE % {"cpu": TIMEOUT + 5, "ok": sorted(ALLOWED_IMPORTS)}) + "\n" + code + "\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP", "LANG", "PYTHONIOENCODING", "HOME")}
        env.update({"PYTHONIOENCODING": "utf-8", "MPLBACKEND": "Agg", "MPLCONFIGDIR": td, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"})
        cmd = [sys.executable, "-I", "_run.py"]
        if docker_ok():
            cmd = docker_cmd(td)
        elif _unshare_ok():
            cmd = ["unshare", "-rn"] + cmd
        try:
            r = subprocess.run(cmd, cwd=td, capture_output=True, text=True, timeout=TIMEOUT, env=env, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            return False, f"{TIMEOUT} second-e shesh hoy ni — code ta thamiye dilam.", []
        out = (r.stdout or "").strip()
        if r.returncode:
            tail = (r.stderr or "").strip().splitlines()[-4:]
            return False, "Code chalate error:\n" + "\n".join(tail)[:900], []
        return True, (out or "(kichu print hoy ni)")[:MAX_OUT], _collect_charts(td)


def execute(code, rows):
    ok, out, _ = execute_ex(code, rows)
    return ok, out


def _strip_fence(t):
    t = (t or "").strip()
    m = re.search(r"```(?:python)?\s*\n(.*?)```", t, re.S)
    return (m.group(1) if m else t).strip()


def analyze(ctx, path, question, llm):
    p = Path(path).expanduser()
    if not p.is_file():
        return f"File nai: {p}"
    if p.suffix.lower() not in EXT:
        return "Shudhu csv / xlsx / json file analyze korte pari."
    if not ctx.need("files.read", str(p.parent), f"Data analysis: {p.name} file poRte"):
        return "⛔ File poRar permission pai nai."
    try:
        rows, cols = load_rows(p)
    except Exception as e:
        return f"File poRte parlam na: {type(e).__name__}: {str(e)[:150]}"
    pandas = has_pandas()
    prof = profile_text(rows, cols)
    plot = has_matplotlib()
    sysmsg = SYS.replace("{pandas}", ", and `df` (a pandas DataFrame of the same data)" if pandas else " (pandas is NOT installed: use plain Python)")
    sysmsg = sysmsg.replace("{plot}", PLOT_ON if plot else PLOT_OFF)
    code = ""
    for attempt in range(2):
        raw = llm(sysmsg, f"Dataset profile:\n{prof}\n\nQuestion: {question}" + (f"\n\nYour previous script was rejected: {code_err}" if attempt else ""))
        code = _strip_fence(raw)
        code_err = check_code(code) if code else "empty"
        if not code_err:
            break
    if code_err:
        return f"AI safe code likhte parlo na ({code_err}). Proshno ta aro shohoj kore abar bolo."
    if not ctx.need("agent.code", str(p.parent), f"Data analysis code chalabo ({p.name}, {len(rows)} row). Code:\n{code[:900]}"):
        return "⛔ Code chalanor permission pai nai — kichu chalaini.\n\nCode ta dekhte chaile:\n```python\n" + code + "\n```"
    ok, out, charts = execute_ex(code, rows)
    summary = ""
    if ok:
        try:
            summary = llm("You explain a data-analysis result to Noman in short Banglish. Use ONLY the output given; do not add numbers. 2-4 lines.",
                          f"Question: {question}\nScript output:\n{out}")
        except Exception:
            summary = ""
    head = f"📊 {p.name} — {len(rows)} row, {len(cols)} column" + ("" if ok else " (error)")
    pics = "".join(f"\n\n[image:{c}]" for c in charts)
    note = ""
    if not plot and WANT_CHART.search(question or ""):
        note = "\n\n_Chart-er jonno matplotlib lagbe: `pip install matplotlib` (ar DreamOS restart)._"
    return (head + ("\n\n" + summary.strip() if summary and ok else "") + pics + note + f"\n\n**Output**\n```\n{out}\n```\n\n**Code (ja chalalam)**\n```python\n{code}\n```")


# ------------------------------------------------------------------ commands
RX = re.compile(r"^\s*(?:analy[sz]e|analysis|data|bishleshon|bisleshon)\s+(?:(?:file|data)\s+)?(\"[^\"]+\"|'[^']+'|[A-Za-z]:[\\/][^:]+?\.(?:csv|tsv|xlsx|xlsm|json)|[~/.][^\s:]*\.(?:csv|tsv|xlsx|xlsm|json)|\S+\.(?:csv|tsv|xlsx|xlsm|json))\s*[:\-—]?\s*(.*)$", re.I | re.S)
WANT_RX = re.compile(r"\b(analy[sz]e|analysis|bishleshon|total|sum|average|avg|mean|median|top\s*\d+|highest|lowest|sob\s+cheye|beshi|kom|koto|count|group|trend|compare|per\s+month|monthly|"
                     r"mash|growth|percent|percentage|ranking|rank|chart|graph|plot)\b", re.I)


WANT_CHART = re.compile(r"\b(chart|graph|plot|bar|pie|line\s*chart|histogram|visuali[sz]e)\b", re.I)
SANDBOX_RX = re.compile(r"^\s*(?:analy[sz](?:e|is)|data|bishleshon)\s+(?:sandbox|safety|nirapotta)\s*\??\s*$", re.I)


def detect(text):
    t = (text or "").strip()
    if re.match(r"^\s*(?:analy[sz](?:e|is)|data)\s+sandbox\s+build\s*$", t, re.I):
        return ("analyze_sandbox_build",)
    if SANDBOX_RX.match(t):
        return ("analyze_sandbox",)
    m = RX.match(t)
    if m and len(t) < 800:
        return ("analyze", m.group(1).strip("\"'"), (m.group(2) or "").strip() or "Ei data-r main insight ar total gulo bolo.")
    return None


EXPLICIT_RX = re.compile(r"\b(analy[sz]e|analysis|bishleshon|bisleshon)\b", re.I)
BIG = 40_000


def wants(text, fname, size=0):
    """An attached data file -> real analysis (code you approve) when you say analyze, or when the file is too big to just read in the chat.
    A small file with a plain question ("total koto?") is simply read into the chat as before."""
    if Path(fname).suffix.lower() not in EXT:
        return False
    return bool(EXPLICIT_RX.search(text or "")) or (size > BIG and bool(WANT_RX.search(text or "")))
