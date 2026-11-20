"""Offline OCR — text out of a scan / photo / screenshot WITHOUT sending the image to any AI.

  ocr <image or pdf path>              text from the picture (Bangla + English when the language data is installed)
  ocr <path> lang ben+eng              choose languages (tesseract codes: eng, ben, ara, hin …)
  ocr status                           is the OCR engine installed here, and which languages

Uses the free Tesseract engine installed on THIS PC (nothing leaves the computer). Install once:
  Windows: `install tesseract` (or winget install UB-Mannheim.TesseractOCR) — tick "Bengali" in the installer's language list
  Linux: sudo apt install tesseract-ocr tesseract-ocr-ben
PDF: a scanned PDF's pages are turned into pictures first (needs `pdftoppm` from Poppler; max 10 pages). Asks `files.read` for the file's folder.
The text is saved next to DreamOS's data (data/ocr/…txt) and shown (first 3000 characters).
Honest limits: OCR quality depends on the photo — handwriting, low light, skewed pages and stylised Bangla fonts come out with mistakes; tables lose their layout.
For a hard image the AI vision (attach the image in chat) usually reads better — that one does send the image to your AI provider."""
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import db

IMG = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
MAX_PAGES, MAX_BYTES = 10, 40 * 1024 * 1024


def engine():
    return shutil.which("tesseract") or next((p for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe") if Path(p).is_file()), None)


def langs():
    e = engine()
    if not e:
        return []
    try:
        out = subprocess.run([e, "--list-langs"], capture_output=True, text=True, timeout=15)
        return sorted(x.strip() for x in (out.stdout + out.stderr).splitlines()[1:] if x.strip() and x.strip() != "osd")
    except Exception:
        return []


def pick_lang(want=""):
    have = langs()
    if want:
        ask = [x for x in re.split(r"[+,\s]+", want.lower()) if re.fullmatch(r"[a-z_]{3,12}", x)]
        miss = [x for x in ask if x not in have]
        return "+".join(x for x in ask if x in have), miss
    return "+".join(x for x in ("ben", "eng") if x in have) or (have[0] if have else ""), []


def _one(img, lang):
    r = subprocess.run([engine(), str(img), "stdout", "-l", lang, "--psm", "3"], capture_output=True, text=True, timeout=120, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError((r.stderr or "tesseract fail").strip().splitlines()[-1][:160])
    return r.stdout.strip()


def read(path, lang):
    p = Path(path)
    if p.suffix.lower() in IMG:
        return _one(p, lang), 1
    if p.suffix.lower() == ".pdf":
        pp = shutil.which("pdftoppm")
        if not pp:
            raise RuntimeError("PDF-er jonno `pdftoppm` (Poppler) lage — ba page-er screenshot/chobi dao.")
        with tempfile.TemporaryDirectory(prefix="dreamos_ocr_") as td:
            subprocess.run([pp, "-r", "200", "-png", "-l", str(MAX_PAGES), str(p), str(Path(td) / "pg")], capture_output=True, timeout=180)
            pages = sorted(Path(td).glob("pg*.png"))
            if not pages:
                raise RuntimeError("PDF theke page ber kora gelo na.")
            return "\n\n".join(f"--- page {i} ---\n{_one(pg, lang)}" for i, pg in enumerate(pages, 1)), len(pages)
    raise RuntimeError("Shudhu chobi (png/jpg/webp/tif…) ba PDF.")


RX = re.compile(r"^\s*ocr\s+(.+?)\s*$", re.I | re.S)


def detect(text):
    t = (text or "").strip()
    m = RX.match(t)
    if not m or len(t) > 500:
        return None
    rest = m.group(1)
    if rest.lower() == "status":
        return ("ocr", "status", "")
    lm = re.search(r"\s+lang\s+([a-z_+,]+)\s*$", rest, re.I)
    lang = lm.group(1) if lm else ""
    if lm:
        rest = rest[:lm.start()]
    return ("ocr", rest.strip().strip("\"'"), lang)


def run(ctx, path, lang=""):
    if path == "status":
        e = engine()
        return (f"🔤 OCR engine ache ({e}). Bhasha: {', '.join(langs()) or '?'}" + ("" if "ben" in langs() else "\n⚠ Bangla (ben) nai — Tesseract installer-e Bengali tik dao / `apt install tesseract-ocr-ben`.")) if e else \
            "OCR engine (Tesseract) install kora nai.\nWindows: `install tesseract` (ba winget install UB-Mannheim.TesseractOCR — Bengali tik dio)\nLinux: sudo apt install tesseract-ocr tesseract-ocr-ben"
    if not engine():
        return run(ctx, "status")
    p = Path(path).expanduser()
    if not p.is_file():
        return f"File nai: {p}"
    if p.stat().st_size > MAX_BYTES:
        return "File onek boRo (40 MB-r beshi)."
    if not ctx.need("files.read", str(p.parent), f"OCR: {p.name} theke lekha poRbo (ei PC-tei, AI-te pathabo na)"):
        return "⛔ Permission pai nai."
    use, miss = pick_lang(lang)
    if not use:
        return f"Oi bhasha install nai: {', '.join(miss) or lang}. `ocr status` dekho."
    try:
        text, pages = read(p, use)
    except subprocess.TimeoutExpired:
        return "OCR 2 minute-e shesh hoy ni (chobi ta chhoto koro)."
    except Exception as e:
        return f"OCR hoy ni: {str(e)[:200]}"
    if not text.strip():
        return "Chobi-te kono lekha dhorte pari ni (jhapsa / hate-lekha?). Chat-e chobi attach kore AI-ke jiggesh korte paro."
    d = db.DATA / "ocr"
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{re.sub(r'[^A-Za-z0-9_-]+', '-', p.stem)[:40]}-{time.strftime('%Y%m%d-%H%M%S')}.txt"
    out.write_text(text, encoding="utf-8")
    note = f" · ⚠ nai: {', '.join(miss)}" if miss else ""
    return f"🔤 **OCR — {p.name}** ({pages} page, bhasha {use}{note}, {len(text)} char) — ei PC-tei, AI-te jay ni:\n\n{text[:3000]}" + (f"\n\n(… baki ongsho file-e)" if len(text) > 3000 else "") + f"\n\n[[path:{out}]]"
