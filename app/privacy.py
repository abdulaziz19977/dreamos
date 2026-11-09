"""Mask customer details before text goes to any AI model (see the customer-data-privacy skill).
Phone numbers, emails, long digit strings (card / NID / account / transaction numbers), links with tokens and secret-looking keys
become short placeholders. Names are replaced by the caller (it knows which field is a name)."""
import re

PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")),
    ("KEY", re.compile(r"\b(?:sk|pk|rk|cal_live|cal_test|ghp|gho|xox[bap]|AIza|gsk)[-_A-Za-z0-9]{12,}\b")),
    ("URL", re.compile(r"https?://\S*(?:token|key|secret|password|sig)=\S+", re.I)),
    ("PHONE", re.compile(r"(?<![\w])(?:\+?88[\s\-]?)?0?1[3-9](?:[\s\-]?\d){8}(?!\d)|(?<![\w])\+\d(?:[\s\-]?\d){9,13}(?!\d)")),
    ("NUMBER", re.compile(r"\b\d{9,}\b")),
    ("ID", re.compile(r"\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{10,}\b")),      # bKash / Nagad transaction ids, order codes
]


def mask(text, names=()):
    """-> (masked_text, mapping placeholder->original). Same value always gets the same placeholder."""
    text = str(text or "")
    mapping, seen, counts = {}, {}, {}

    def put(kind, val):
        if val in seen:
            return seen[val]
        counts[kind] = counts.get(kind, 0) + 1
        ph = f"[{kind}-{counts[kind]}]"
        seen[val], mapping[ph] = ph, val
        return ph

    for kind, rx in PATTERNS:                      # emails / phones / keys first, so a name inside an email is masked as part of it
        text = rx.sub(lambda m, k=kind: put(k, m.group(0)), text)
    for n in sorted({x for x in names if x and len(x) > 1}, key=len, reverse=True):
        text = re.sub(re.escape(n), lambda m: put("CUSTOMER", n), text, flags=re.I)
    return text, mapping


def unmask(text, mapping):
    for ph, val in mapping.items():
        text = text.replace(ph, val)
    return text
