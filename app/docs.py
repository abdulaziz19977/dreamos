"""Ask-my-documents — feed DreamOS your PDFs, docx, ebooks and notes; it chunks + indexes them and answers questions from them with
the source named. Keyword retrieval by default (reliable, offline); uses local/cloud embeddings when available. Read-only Q&A."""
import re
import time

import json

from . import db, retrieval


def ensure():
    db.x("CREATE TABLE IF NOT EXISTS doc_chunks(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, source TEXT, chunk TEXT, ts REAL)")
    try:
        db.x("ALTER TABLE doc_chunks ADD COLUMN emb TEXT")      # lazily-filled embedding cache
    except Exception:
        pass


def _chunks(text, size=900):
    text = re.sub(r"\n{3,}", "\n\n", text or "")
    parts, buf = [], ""
    for para in text.split("\n\n"):
        if len(buf) + len(para) > size and buf:
            parts.append(buf.strip())
            buf = ""
        buf += para + "\n\n"
    if buf.strip():
        parts.append(buf.strip())
    return [p for p in parts if len(p) > 40][:400]


def add(ws_id, path):
    from pathlib import Path
    from . import comprehend
    p = Path(path).expanduser()
    if not p.is_file():
        return f"'{path}' file pelam na."
    kind, content = comprehend.file_content(p)
    if not content or len(content) < 40:
        return f"'{p.name}' theke text pelam na ({kind})."
    ensure()
    db.x("DELETE FROM doc_chunks WHERE ws_id=? AND source=?", (ws_id, p.name))
    chunks = _chunks(content)
    for c in chunks:
        db.x("INSERT INTO doc_chunks(ws_id, source, chunk, ts) VALUES(?,?,?,?)", (ws_id, p.name, c, time.time()))
    return f"✅ '{p.name}' index korlam ({len(chunks)} chunk). Ekhon `ask docs: <proshno>` diye jiggesh koro."


def sources(ws_id):
    ensure()
    rows = db.q("SELECT source, COUNT(*) n FROM doc_chunks WHERE ws_id=? GROUP BY source", (ws_id,))
    if not rows:
        return "Kono document index kora nei. `docs add <file-path>` (PDF / Word / txt / md)."
    return "📚 Indexed documents:\n" + "\n".join(f"• {r['source']} ({r['n']} chunk)" for r in rows) + "\n\n`ask docs: <proshno>` · `docs clear`"


def clear(ws_id, source=None):
    ensure()
    if source:
        db.x("DELETE FROM doc_chunks WHERE ws_id=? AND source=?", (ws_id, source))
        return f"'{source}' index theke muchechi."
    db.x("DELETE FROM doc_chunks WHERE ws_id=?", (ws_id,))
    return "Shob document index muchechi."


def _emb_of(row):
    """Cached embedding for a chunk; computed on first use when an embedding model is reachable."""
    if row.get("emb"):
        try:
            return json.loads(row["emb"])
        except Exception:
            pass
    from . import learn
    v = learn.embed(row["chunk"])
    if v:
        db.x("UPDATE doc_chunks SET emb=? WHERE id=?", (json.dumps(v), row["id"]))
    return v


def retrieve(ws_id, question, k=6):
    """Hybrid search: BM25 + embeddings (if available) fused with RRF, then a proximity rerank."""
    ensure()
    rows = db.q("SELECT id, source, chunk, emb FROM doc_chunks WHERE ws_id=?", (ws_id,))
    if not rows:
        return []
    from . import learn
    return retrieval.rank(question, rows, lambda r: r["chunk"], emb_of=_emb_of, embed_fn=learn.embed, k=k)


def ask(ctx, question, llm=None):
    ws_id = getattr(ctx, "ws_id", 0)
    hits = retrieve(ws_id, question)
    if not hits:
        ensure()
        any_doc = db.q("SELECT 1 FROM doc_chunks WHERE ws_id=? LIMIT 1", (ws_id,), one=True)
        return ("Tomar document-e ei proshno-r kichu pelam na." if any_doc else "Age ekta document index koro: `docs add <file>`.")
    if llm is None:
        from . import agent
        llm = agent.llm
    ctxtxt = "\n\n".join(f"[{h['source']}]\n{h['chunk']}" for h in hits)
    sys_ = ("Answer the question ONLY from the document excerpts given. Cite the source filename in (brackets). If the excerpts don't "
            "answer it, say so — don't make it up. Banglish ok, match the question's language.")
    try:
        ans = llm(ws_id, sys_, f"QUESTION: {question}\n\nDOCUMENT EXCERPTS:\n{ctxtxt[:9000]}", "research") or ""
    except Exception as ex:
        return f"Uttor banate parlam na ({str(ex)[:80]}). Je jaygay pawa gelo: " + ", ".join(sorted({h['source'] for h in hits}))
    srcs = ", ".join(sorted({h["source"] for h in hits}))
    return (ans.strip() or "Uttor pelam na.") + f"\n\n[[details]]\n📚 Source: {srcs}"


def detect(text):
    m = re.match(r"^\s*docs?\s+add\s+(.+)$", text, re.I)
    if m:
        return ("docs_add", m.group(1).strip())
    m = re.match(r"^\s*(?:ask docs?|amar doc|document theke|doc theke)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("docs_ask", m.group(1).strip())
    if re.match(r"^\s*docs?\s*(list)?\s*$", text, re.I):
        return ("docs_list",)
    if re.match(r"^\s*docs?\s+clear\s*$", text, re.I):
        return ("docs_clear",)
    return None
