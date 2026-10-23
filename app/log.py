"""Rotating log file in data/dreamos.log (shown in Control > Logs)."""
import logging
from logging.handlers import RotatingFileHandler
from . import db

log = logging.getLogger("dreamos")
if not log.handlers:
    log.setLevel(logging.INFO)
    h = RotatingFileHandler(db.DATA / "dreamos.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)


def tail(n=200):
    f = db.DATA / "dreamos.log"
    return "\n".join(f.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]) if f.exists() else ""
