#!/usr/bin/env python3
"""DreamOS Site Guard file fingerprinter — standard library only, so the SAME file runs on this PC or on a cPanel / VPS server over SSH
(`ssh host python3 - ROOT... < siteguard_hash.py`). It only READS files. Prints one JSON object {"files": {path: [sha256, size]}, "n": N}.
Only code-like files are fingerprinted (php / js / html / css-less / .htaccess / ini / so …) — media, caches and logs are ignored — so the
baseline stays small and a change in it is meaningful."""
import hashlib
import json
import os
import sys

SKIP_DIRS = {".git", "node_modules", ".trash", "dreamos-quarantine", ".cagefs", ".npm", ".composer", ".wp-cli", "logs", "access-logs",
             "cache", "lscache", "wp-rocket", "upgrade", "backups", "backup", "backwpup", "ai1wm-backups", "updraft", "tmp", "__pycache__"}
CODE_EXT = (".php", ".phtml", ".php5", ".php7", ".phar", ".inc", ".pht", ".js", ".html", ".htm", ".ini", ".so", ".sh", ".py", ".pl", ".cgi", ".json")
CODE_NAMES = {".htaccess", ".user.ini", "php.ini", "wp-config.php"}
MAX_SIZE = 5_000_000


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_tree(roots, max_files=200000):
    files = {}
    for root in roots:
        root = os.path.abspath(os.path.expanduser(root))
        for dp, dns, fns in os.walk(root, followlinks=False):
            dns[:] = [d for d in dns if d not in SKIP_DIRS]
            for fn in fns:
                low = fn.lower()
                if not (low in CODE_NAMES or low.endswith(CODE_EXT)):
                    continue
                full = os.path.join(dp, fn)
                try:
                    st = os.lstat(full)
                    if not os.path.isfile(full) or os.path.islink(full) or st.st_size > MAX_SIZE:
                        continue
                    files[full] = [_sha(full), st.st_size]
                except OSError:
                    continue
                if len(files) >= max_files:
                    return {"files": files, "n": len(files), "truncated": True}
    return {"files": files, "n": len(files), "truncated": False}


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "-"]
    print(json.dumps(hash_tree(args or ["."])))
