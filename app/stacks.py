"""Stack packs: how to build well in each language/framework/database (app/data/stacks/*.md).
React, Next.js, Angular, Vue, TypeScript, React Native, Node.js, .NET, Go, Java, Kotlin, Swift, Python, PostgreSQL, MSSQL,
InfluxDB, TimescaleDB, Supabase (+ Laravel/WordPress/Flutter in the blueprints).
  - detect(text, folder)  which stacks a brief or an existing project uses
  - render(names)         prompt block (structure, conventions, testing, gotchas) for the AI
  - verify_cmd(folder)    one command that checks the project (lint/typecheck/test/build) with tools that exist on this PC
  - toolchains()          what is installed (node, dotnet, go, java, swift, python, docker …) — `stack check`
"""
import fnmatch
import json
import re
import shutil
from pathlib import Path

DIR = Path(__file__).resolve().parent / "data" / "stacks"
_cache = {"mtime": 0, "items": []}
TOOLS = {"node": "node", "npm": "npm", "dotnet": "dotnet", "go": "go", "java": "java", "swift": "swift", "python3": "python3",
         "psql": "psql", "sqlcmd": "sqlcmd", "influx": "influx", "supabase": "supabase", "docker": "docker", "git": "git",
         "flutter": "flutter", "php": "php", "composer": "composer", "mvn": "mvn", "gradle": "gradle", "xcodebuild": "xcodebuild"}


def load():
    files = sorted(DIR.glob("*.md")) if DIR.is_dir() else []
    mt = max([f.stat().st_mtime for f in files] or [0])
    if mt == _cache["mtime"] and _cache["items"]:
        return _cache["items"]
    items = []
    for f in files:
        txt = f.read_text(encoding="utf-8", errors="replace")
        head = lambda k: ((re.search(rf"^{k}:\s*(.*)$", txt, re.M | re.I) or [None, ""])[1] or "").strip()
        secs, cur = {}, "intro"
        for line in txt.splitlines():
            m = re.match(r"^##\s+(.+)$", line)
            if m:
                cur = m.group(1).strip()
                secs[cur] = []
            elif not re.match(r"^(tags|detect|tools|scaffold|verify):", line, re.I):
                secs.setdefault(cur, []).append(line)
        items.append({"name": f.stem, "title": (re.search(r"^#\s+(.+)$", txt, re.M) or [None, f.stem])[1],
                      "tags": [t.strip().lower() for t in head("tags").split(",") if t.strip()], "detect": head("detect"),
                      "tools": [t.strip() for t in head("tools").split(",") if t.strip()], "scaffold": head("scaffold"),
                      "verify": head("verify"), "sections": {k: "\n".join(v).strip() for k, v in secs.items() if "\n".join(v).strip()}})
    _cache.update(mtime=mt, items=items)
    return items


def get(name):
    return next((i for i in load() if i["name"] == name), None)


def _pkg_deps(folder):
    try:
        d = json.loads((Path(folder) / "package.json").read_text(encoding="utf-8"))
        return set((d.get("dependencies") or {}).keys()) | set((d.get("devDependencies") or {}).keys())
    except Exception:
        return set()


def _file_hit(folder, spec):
    """'package.json:react,vue' / '*.csproj' / 'supabase/config.toml' / 'docker-compose.yml:postgres'."""
    f = Path(folder)
    for part in [p.strip() for p in spec.split(",") if p.strip()] if ":" not in spec else [spec]:
        if ":" in part:
            fname, words = part.split(":", 1)
            path = f / fname
            if not path.is_file():
                continue
            if fname == "package.json":
                deps = _pkg_deps(f)
                if any(w.strip() in deps for w in words.split(",")):
                    return True
            else:
                txt = path.read_text(encoding="utf-8", errors="ignore").lower()
                if any(w.strip().lower() in txt for w in words.split(",")):
                    return True
        elif any(ch in part for ch in "*?"):
            if any(fnmatch.fnmatch(x.name, part) for x in f.iterdir()):
                return True
        elif (f / part).exists():
            return True
    return False


def detect(text="", folder=None):
    """-> stack names, most specific first (react-native before react, nextjs before react)."""
    found = []
    t = " " + (text or "").lower() + " "
    for it in load():
        if any(re.search(r"(?<![\w.])" + re.escape(tag) + r"(?![\w])", t) for tag in it["tags"]):
            found.append(it["name"])
    if folder and Path(folder).is_dir():
        for it in load():
            if it["detect"] and it["name"] not in found and _file_hit(folder, it["detect"]):
                found.append(it["name"])
    if "react-native" in found and "react" in found:
        found.remove("react")
    if "nextjs" in found and "react" in found:
        found.remove("react")
    if "timescaledb" in found and "postgresql" not in found:
        found.append("postgresql")
    order = {n: i for i, n in enumerate(["nextjs", "react-native", "react", "angular", "vue", "swift", "kotlin", "node", "dotnet", "go", "java",
                                          "python", "typescript", "supabase", "postgresql", "timescaledb", "mssql", "influxdb"])}
    return sorted(dict.fromkeys(found), key=lambda n: order.get(n, 99))


def render(names, budget=6000):
    out, used = [], 0
    for n in names:
        it = get(n)
        if not it:
            continue
        block = [f"### Stack pack: {it['title']}"]
        if it["scaffold"]:
            block.append(f"Scaffold (official CLI, if the tool exists): `{it['scaffold']}`")
        if it["verify"]:
            block.append(f"Verify: `{it['verify']}`")
        for k, v in it["sections"].items():
            block.append(f"## {k}\n{v}")
        txt = "\n".join(block)
        if used + len(txt) > budget:
            txt = txt[:max(0, budget - used)]
        if txt:
            out.append(txt)
            used += len(txt)
        if used >= budget:
            break
    if not out:
        return ""
    return "Stack packs (how this team builds in these technologies — follow them):\n" + "\n\n".join(out) + "\n"


def toolchains():
    return {k: bool(shutil.which(v)) for k, v in TOOLS.items()}


def missing_tools(names):
    have = toolchains()
    miss = []
    for n in names:
        it = get(n)
        for t in (it or {}).get("tools", []):
            if t in have and not have[t] and t not in miss:
                miss.append(t)
    return miss


def verify_cmd(folder):
    """One shell command that checks the project with the tools available here ('' if nothing fits)."""
    f = Path(folder)
    names = detect("", f)
    have = toolchains()
    cmds = []
    for n in names:
        it = get(n)
        if not it or not it["verify"] or not all(have.get(t, True) for t in it["tools"]):
            continue
        c = it["verify"]
        if "npm" in it["tools"] and (f / "package.json").is_file() and not (f / "node_modules").is_dir():
            c = "npm install --no-audit --no-fund && " + c
        if c not in cmds:
            cmds.append(c)
    return " && ".join(f"({c})" for c in cmds)


def report():
    have = toolchains()
    lines = ["🧰 Stack packs (build-er shomoy nijei kaje lagay):"]
    for it in load():
        need = it["tools"]
        ok = all(have.get(t, False) for t in need) if need else True
        lines.append(f"{'✅' if ok else '⚪'} {it['name']}: {it['title']}" + ("" if ok else f"  (PC-te nai: {', '.join(t for t in need if not have.get(t))})"))
    lines.append("\nPC-te ache: " + ", ".join(k for k, v in have.items() if v))
    lines.append("Nai: " + ", ".join(k for k, v in have.items() if not v))
    lines.append("iPhone (Swift) app shudhu Mac + Xcode-e build hoy; MSSQL/InfluxDB/TimescaleDB/Supabase local-e chalate Docker lage.")
    return "\n".join(lines)


def detect_cmd(text):
    if re.match(r"^\s*(stacks?|stack check|stack list|languages?|tech stack)\s*$", text, re.I):
        return ("stacks",)
    return None
