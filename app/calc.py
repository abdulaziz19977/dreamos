"""Exact maths for the chat — AI models are good with words and unreliable with numbers, so DreamOS does the arithmetic itself.

  calc: 1250 * 1.15            hishab: 3 lakh er 12%            calc: (4500 - 800) / 12
Automatic, in every normal chat:
 1. Before the AI answers: sums it finds in YOUR message ("1250 er 15%", "45000/12", "3 lakh + 50 hajar") are computed exactly and given to the AI as fixed facts.
 2. After the AI answers: every "a × b = c" style line in the ANSWER is re-computed; when the AI's number is wrong a ⚠ correction line is added under the answer.
Understands: + - × ÷ * / % ^, brackets, "x% of y" / "y er x%", Bangla digits (১২৩), commas (1,25,000), k / hajar / lakh / crore / million, taka / ৳ / tk signs.
Safe: a tiny parser — no code is ever executed, only numbers and operators (no names, no function calls beyond sqrt / round / min / max / abs).
Honest limits: it checks arithmetic that is WRITTEN OUT. A wrong number with no visible sum ("profit hobe 40,000") cannot be caught, and it does not understand
word problems by itself — the AI still decides WHAT to calculate. Setting calc_check = 0 turns the after-answer check off."""
import ast
import math
import operator
import re

from . import db

BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
UNITS = {"k": 1e3, "hajar": 1e3, "hazar": 1e3, "thousand": 1e3, "হাজার": 1e3, "lakh": 1e5, "lac": 1e5, "lakhs": 1e5, "লাখ": 1e5, "লক্ষ": 1e5,
         "crore": 1e7, "koti": 1e7, "কোটি": 1e7, "million": 1e6, "m": 1e6, "billion": 1e9}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
FUNCS = {"sqrt": math.sqrt, "round": round, "min": min, "max": max, "abs": abs}
NUM = r"\d[\d,]*(?:\.\d+)?"
UNIT = r"(?:\s?(?:k|hajar|hazar|thousand|lakhs?|lac|crore|koti|million|billion|হাজার|লাখ|লক্ষ|কোটি)\b)?"


def _ev(n, depth=0):
    if depth > 40:
        raise ValueError("too deep")
    if isinstance(n, ast.Expression):
        return _ev(n.body, depth + 1)
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
        return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in OPS:
        a, b = _ev(n.left, depth + 1), _ev(n.right, depth + 1)
        if isinstance(n.op, ast.Pow) and (abs(b) > 200 or abs(a) > 1e9):
            raise ValueError("too big")
        return OPS[type(n.op)](a, b)
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
        v = _ev(n.operand, depth + 1)
        return -v if isinstance(n.op, ast.USub) else v
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and not n.keywords and len(n.args) <= 6:
        return FUNCS[n.func.id](*[_ev(a, depth + 1) for a in n.args])
    raise ValueError("allowed na")


def normalize(expr):
    """Human sum -> a plain arithmetic string (or '' when it is not one)."""
    s = (expr or "").translate(BN).lower()
    s = re.sub(r"৳|\btk\.?|\btaka\b|\bbdt\b|\busd\b|\$|টাকা", " ", s)
    s = re.sub(rf"({NUM})\s?(k|hajar|hazar|thousand|lakhs?|lac|crore|koti|million|billion|হাজার|লাখ|লক্ষ|কোটি)\b", lambda m: f"({m.group(1).replace(',', '')}*{UNITS[m.group(2).rstrip('s') if m.group(2).rstrip('s') in UNITS else m.group(2)]:.0f})", s)
    s = re.sub(r"(?<=\d),(?=\d)", "", s)
    s = re.sub(rf"(\([^()]+\)|{NUM})\s*(?:er|এর|-er)\s*({NUM})\s*%", r"(\1*\2/100)", s)             # 1250 er 15%
    s = re.sub(rf"({NUM})\s*%\s*(?:of|er|এর)\s*(\([^()]+\)|{NUM})", r"(\2*\1/100)", s)                # 15% of 1250
    s = re.sub(rf"({NUM})\s*%", r"(\1/100)", s)
    s = re.sub(r"(?<=[\d)])\s*[x×]\s*(?=[\d(])", "*", s).replace("×", "*")
    s = s.replace("÷", "/").replace("^", "**").replace("−", "-").replace("–", "-")
    s = re.sub(r"\b(plus|jog)\b", "+", s)
    s = re.sub(r"\b(minus|biyog|bad)\b", "-", s)
    s = re.sub(r"\b(times|gun|guun|into)\b", "*", s)
    s = re.sub(r"\b(divided by|vag|bhag)\b", "/", s)
    s = re.sub(r"[=?]+\s*$", "", s).strip()
    return s if re.fullmatch(r"[\d\s+\-*/().%,a-z]*", s) and re.search(r"\d", s) and len(s) <= 300 else ""


def evaluate(expr):
    """-> float/int. Raises ValueError when it is not safe plain arithmetic."""
    s = normalize(expr)
    if not s:
        raise ValueError("hishab bujhte pari ni")
    try:
        v = _ev(ast.parse(s, mode="eval"))
    except ZeroDivisionError:
        raise ValueError("0 diye bhag hoy na")
    except (SyntaxError, TypeError, OverflowError, RecursionError, MemoryError):
        raise ValueError("hishab bujhte pari ni")
    if isinstance(v, complex) or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        raise ValueError("uttor shongkhya na")
    return v


def fmt(v):
    if isinstance(v, float) and abs(v - round(v)) < 1e-9:
        v = int(round(v))
    return f"{v:,}" if isinstance(v, int) else f"{v:,.4f}".rstrip("0").rstrip(".")


EXPR = re.compile(rf"(?<![\w.])\(?\s*{NUM}{UNIT}(?:\s*%)?(?:\s*(?:[-+*/×÷^]|\bx\b|er|এর|of)\s*\(?\s*{NUM}{UNIT}(?:\s*%)?\s*\)?)+", re.I)


def find(text, limit=5):
    """Sums written in a message -> [(as written, value)]. Skips dates, phone numbers, versions, ranges."""
    out, seen = [], set()
    t = (text or "").translate(BN)
    for m in EXPR.finditer(t):
        raw = m.group(0).strip()
        if re.fullmatch(r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}", raw.replace(" ", "")) or re.fullmatch(r"[\d\s-]{9,}", raw) or re.search(r"\d\.\d+\.\d", t[max(0, m.start() - 2):m.end() + 3]):
            continue
        if not re.search(r"[+*/×÷^%]|\bx\b|\ber\b|এর|\bof\b|\d\s+-\s+\d", raw, re.I):
            continue                                                  # "10-12 din" style ranges
        try:
            v = evaluate(raw)
        except ValueError:
            continue
        if raw not in seen:
            seen.add(raw)
            out.append((raw, v))
        if len(out) >= limit:
            break
    return out


def prompt_block(text):
    f = find(text)
    if not f:
        return ""
    return ("\nExact arithmetic already computed by DreamOS for the sums in the user's message — use these numbers as given, do not recompute them differently:\n"
            + "\n".join(f"- {raw} = {fmt(v)}" for raw, v in f) + "\n")


CLAIM = re.compile(rf"((?:\(?\s*{NUM}{UNIT}(?:\s*%)?\s*\)?\s*(?:[-+*/×÷]|\bx\b)\s*)+\(?\s*{NUM}{UNIT}(?:\s*%)?\s*\)?)\s*=\s*(?:৳|tk\.?|taka|bdt|\$)?\s*({NUM}{UNIT})", re.I)


def check_answer(reply, limit=4):
    """Re-compute 'a op b = c' lines of an answer. -> [(as written, claimed, correct)] for the wrong ones."""
    bad = []
    t = (reply or "").translate(BN)
    for m in CLAIM.finditer(t):
        left, right = m.group(1).strip(), m.group(2)
        if re.search(r"\d\.\d+\.\d", t[max(0, m.start() - 2):m.end() + 2]):
            continue
        try:
            want, got = evaluate(left), evaluate(right)
        except ValueError:
            continue
        tol = max(0.006 * abs(want), 0.51 if abs(want) >= 100 else 0.006)       # rounding to whole taka / 2 decimals is fine
        if abs(want - got) > tol:
            bad.append((left, fmt(got), fmt(want)))
        if len(bad) >= limit:
            break
    return bad


def correction_note(reply):
    try:
        if db.get_setting("calc_check", "1") == "0":
            return ""
        bad = check_answer(reply)
    except Exception:
        return ""
    if not bad:
        return ""
    return "\n\n⚠ **Hishab check (DreamOS nije gune dekheche):**\n" + "\n".join(f"• {left} = **{want}** (uttore lekha {got})" for left, got, want in bad) + "\nEi shongkhya-r upor ja ja nirbhor kore sheta abar dekhe nao."


RX = re.compile(r"^\s*(?:calc|calculate|hishab|hisab|math)\s*[:\-]\s*(.+?)\s*$", re.I | re.S)


def detect(text):
    m = RX.match((text or "").strip())
    return ("calc", m.group(1)[:300]) if m else None


def run(expr):
    try:
        return f"🧮 {expr.strip()} = **{fmt(evaluate(expr))}**"
    except ValueError as e:
        return f"🧮 {e}. Example: `calc: 1250 * 1.15` · `calc: 3 lakh er 12%` · `calc: (4500 - 800) / 12`"
