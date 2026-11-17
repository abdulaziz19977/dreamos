"""Stuck / loop detection for the agent loop. The agent can burn steps (and money) repeating the same failing tool call, or ping-ponging
between two. LoopGuard watches (tool, args, result) and returns a nudge when it sees:
  • the same call with the same args 3+ times in a row (or 4+ in the last 8),
  • the same tool failing with an ERROR 3 times,
  • A-B-A-B alternation.
First time it nudges the agent to change approach; after `HARD` nudges it asks the loop to stop and report honestly instead of looping on."""
import hashlib
import json

HARD = 3


def _sig(name, args):
    try:
        a = json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:
        a = str(args)
    return name + ":" + hashlib.md5(a.encode("utf-8", "replace")).hexdigest()[:10]


class LoopGuard:
    def __init__(self):
        self.hist = []          # (sig, name, failed)
        self.nudges = 0

    def record(self, name, args, result):
        """-> (message|None, stop: bool)"""
        failed = str(result).startswith(("ERROR", "unknown tool"))
        self.hist.append((_sig(name, args), name, failed))
        self.hist = self.hist[-12:]
        why = self._detect()
        if not why:
            return None, False
        self.nudges += 1
        if self.nudges >= HARD:
            return (f"DreamOS: tumi {why}. Ar chesta na — ja pele ar ja pele na ta shotti kore bolo, ba tomake (Noman-ke) ki lagbe ta jiggesh koro.", True)
        return (f"DreamOS LOOP WARNING: tumi {why}. Eta kaj korche na. Onno approach nao (onno tool, onno argument, ba age ekta chhoto check "
                "kore dekho keno fail hochhe), noile user-ke bolo ki atke ache.", False)

    def _detect(self):
        h = self.hist
        if len(h) >= 3 and h[-1][0] == h[-2][0] == h[-3][0]:
            return f"ekই {h[-1][1]} call ta ekই argument diye 3 bar korcho"
        last8 = [x[0] for x in h[-8:]]
        if len(last8) >= 6 and last8.count(h[-1][0]) >= 4:
            return f"ekই {h[-1][1]} call ta 8 ta-r moddhe 4 bar korcho"
        if len(h) >= 3 and all(x[2] and x[1] == h[-1][1] for x in h[-3:]):
            return f"{h[-1][1]} tool ta porpor 3 bar ERROR dilo"
        if len(h) >= 4 and h[-1][0] == h[-3][0] and h[-2][0] == h[-4][0] and h[-1][0] != h[-2][0]:
            return "duita call baar baar ulte-palte korcho (A-B-A-B)"
        return None
