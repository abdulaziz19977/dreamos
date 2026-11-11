"""Code map: a short outline of a project (files + their classes/functions/routes) so the dev agent opens the RIGHT files
in big projects (EcomSuite, DreamSchool ...) instead of guessing. Cheap: plain regex, no AI, capped size."""
import re
from pathlib import Path

SKIP = {"node_modules", "vendor", ".git", "dist", "build", "storage", "__pycache__", ".venv", "venv", "bootstrap", "public/build", ".next", "coverage"}
EXT = {".php", ".py", ".js", ".ts", ".tsx", ".jsx", ".vue", ".go", ".rb", ".java", ".kt", ".dart", ".blade.php", ".html", ".css", ".scss", ".sql"}
SYM = {
    ".php": r"^\s*(?:abstract\s+|final\s+)?(?:class|interface|trait|enum)\s+(\w+)|^\s*(?:public|protected|private)?\s*(?:static\s+)?function\s+(\w+)|Route::(?:get|post|put|patch|delete|resource)\(\s*['\"]([^'\"]+)",
    ".py": r"^\s*class\s+(\w+)|^\s*(?:async\s+)?def\s+(\w+)|@app\.(?:get|post|put|delete)\(\s*['\"]([^'\"]+)",
    ".js": r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+(\w+)|^\s*(?:export\s+)?class\s+(\w+)|^\s*(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?\(",
    ".dart": r"^\s*class\s+(\w+)|^\s*(?:Future<[^>]*>|void|Widget|[A-Z]\w*)\s+(\w+)\s*\(",
}
SYM[".ts"] = SYM[".tsx"] = SYM[".jsx"] = SYM[".vue"] = SYM[".js"]


def build(folder, budget=6000):
    root = Path(folder).expanduser()
    files = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        rs = str(rel).replace("\\", "/")
        if any(part in SKIP or part.startswith(".") for part in rel.parts) or any(rs.startswith(s + "/") for s in SKIP):
            continue
        if p.suffix not in EXT or p.stat().st_size > 400_000:
            continue
        files.append((rs, p))
        if len(files) >= 1500:
            break
    lines, used = [f"PROJECT MAP ({len(files)} code files; open the files you need with read):"], 0
    for rs, p in files:
        rx = SYM.get(p.suffix)
        syms = []
        if rx:
            try:
                for m in re.finditer(rx, p.read_text(encoding="utf-8", errors="ignore"), re.M):
                    s = next((g for g in m.groups() if g), None)
                    if s and s not in syms:
                        syms.append(s)
            except Exception:
                pass
        line = rs + (": " + ", ".join(syms[:12]) + (" …" if len(syms) > 12 else "") if syms else "")
        if used + len(line) > budget:
            lines.append(f"… aro {len(files) - len(lines) + 1} file (folder dekhte: list)")
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)
