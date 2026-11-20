"""Data analysis in chat — "analyze <file>: <question>" (CSV / Excel / JSON). The AI writes a short Python script, you SEE the code in the
permission prompt, and only after your OK it runs on your PC and the real output comes back (no guessing numbers from a big paste).

  analyze C:\\data\\sales.csv: kon mashe sob cheye beshi bikri?       (also: analyse / data: / bishleshon:)
  an attached .csv/.xlsx/.json + "analyze koro / total koto / average / top 5 / chart data" in chat does the same

How it runs:  your file is loaded for the script as `rows` (list of dicts) and `columns`, plus `df` (pandas) when pandas is installed.
The script may only use pandas / numpy / math / statistics / json / csv / datetime / collections / re / itertools; it is checked before it is shown
(no file access, no network, no os/sys/subprocess, no eval/exec); it runs in an isolated temp folder, 30-second limit, output capped.
Honest limit: this is a safety net, not a hard sandbox — the real gate is YOU reading the code in the permission prompt.
"""
import ast
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import db

ALLOWED_IMPORTS = {"pandas", "numpy", "math", "statistics", "json", "csv", "datetime", "collections", "re", "itertools", "decimal", "fractions", "calendar", "functools", "operator"}
BAD_NAMES = {"open", "exec", "eval", "compile", "__import__", "input", "breakpoint", "globals", "locals", "vars", "getattr", "setattr", "delattr", "exit", "quit", "memoryview"}
BAD_ATTRS = {"read_csv", "read_excel", "read_json", "read_html", "read_sql", "read_parquet", "read_pickle", "read_clipboard", "to_csv", "to_excel", "to_json", "to_pickle",
             "to_parquet", "to_sql", "to_clipboard", "load", "loads_file", "system", "popen", "remove", "unlink", "rmdir", "rmtree", "mkdir", "write_text", "write_bytes",
             "read_text", "read_bytes", "urlopen", "connect", "fromfile", "tofile", "savetxt", "loadtxt", "genfromtxt", "save", "savez", "eval", "query_file"}
EXT = {".csv", ".tsv", ".xlsx", ".xlsm", ".json"}
MAX_ROWS = 200_000
TIMEOUT = 30
MAX_OUT = 5000

SYS = ("You write ONE short Python script (max 40 lines) that answers a question about a dataset. The data is ALREADY loaded: `rows` = list of dicts "
       "(every value is a str/int/float/None), `columns` = list of column names" + "{pandas}" + ". Rules: print() the final numbers/tables you need — plain text, "
       "short. No file access, no network, no input(), no plotting. Allowed imports: pandas, numpy, math, statistics, json, csv, datetime, collections, re, "
       "itertools. Convert numeric text carefully (strip commas / currency, handle empty). If a column you need does not exist, print which columns exist. "
       "Output ONLY the code, no explanation, no markdown fence.")


def check_code(code):
    """-> error string or '' when the script is acceptable."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"syntax error line {e.lineno}"
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    return f"import '{a.name}' allowed na"
        elif isinstance(n, ast.ImportFrom):
            if (n.module or "").split(".")[0] not in ALLOWED_IMPORTS or n.level:
                return f"import '{n.module}' allowed na"
        elif isinstance(n, ast.Name) and n.id in BAD_NAMES:
            return f"'{n.id}' allowed na"
        elif isinstance(n, ast.Attribute):
            if n.attr.startswith("__") or n.attr in BAD_ATTRS:
                return f"'.{n.attr}' allowed na"
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and ("__" in n.value and "import" in n.value):
            return "suspicious string"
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


PRELUDE = '''import json as _j, sys as _s
rows = _j.load(open("_data.json", encoding="utf-8"))
columns = list(rows[0].keys()) if rows else []
try:
    import pandas as pd
    df = pd.DataFrame(rows)
except Exception:
    pd = None
'''


def execute(code, rows):
    """Run the checked script in an isolated temp dir. -> (ok, output)"""
    err = check_code(code)
    if err:
        return False, "Code safety check fail: " + err
    with tempfile.TemporaryDirectory(prefix="dreamos_an_") as td:
        (Path(td) / "_data.json").write_text(json.dumps(rows, ensure_ascii=False, default=str), encoding="utf-8")
        (Path(td) / "_run.py").write_text(PRELUDE + "\n" + code + "\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP", "LANG", "PYTHONIOENCODING", "HOME")}
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            r = subprocess.run([sys.executable, "-I", "_run.py"], cwd=td, capture_output=True, text=True, timeout=TIMEOUT, env=env, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            return False, f"{TIMEOUT} second-e shesh hoy ni — code ta thamiye dilam."
        out = (r.stdout or "").strip()
        if r.returncode:
            tail = (r.stderr or "").strip().splitlines()[-4:]
            return False, "Code chalate error:\n" + "\n".join(tail)[:900]
        return True, (out or "(kichu print hoy ni)")[:MAX_OUT]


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
    sysmsg = SYS.replace("{pandas}", ", and `df` (a pandas DataFrame of the same data)" if pandas else " (pandas is NOT installed: use plain Python)")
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
    ok, out = execute(code, rows)
    summary = ""
    if ok:
        try:
            summary = llm("You explain a data-analysis result to Noman in short Banglish. Use ONLY the output given; do not add numbers. 2-4 lines.",
                          f"Question: {question}\nScript output:\n{out}")
        except Exception:
            summary = ""
    head = f"📊 {p.name} — {len(rows)} row, {len(cols)} column" + ("" if ok else " (error)")
    return (head + ("\n\n" + summary.strip() if summary and ok else "") + f"\n\n**Output**\n```\n{out}\n```\n\n**Code (ja chalalam)**\n```python\n{code}\n```")


# ------------------------------------------------------------------ commands
RX = re.compile(r"^\s*(?:analy[sz]e|analysis|data|bishleshon|bisleshon)\s+(?:(?:file|data)\s+)?(\"[^\"]+\"|'[^']+'|[A-Za-z]:[\\/][^:]+?\.(?:csv|tsv|xlsx|xlsm|json)|[~/.][^\s:]*\.(?:csv|tsv|xlsx|xlsm|json)|\S+\.(?:csv|tsv|xlsx|xlsm|json))\s*[:\-—]?\s*(.*)$", re.I | re.S)
WANT_RX = re.compile(r"\b(analy[sz]e|analysis|bishleshon|total|sum|average|avg|mean|median|top\s*\d+|highest|lowest|sob\s+cheye|beshi|kom|koto|count|group|trend|compare|per\s+month|monthly|"
                     r"mash|growth|percent|percentage|ranking|rank)\b", re.I)


def detect(text):
    t = (text or "").strip()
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
