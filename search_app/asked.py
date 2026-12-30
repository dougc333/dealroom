"""Full questions and the strict minimum a right answer must state.  asked.txt is read here, nowhere else.
Searches keep using the short titles, so no search has to be run again. Only the answering model gets the full question."""
import re
from pathlib import Path
import evidence

FILE = Path(__file__).resolve().parent / "asked.txt"


def spellings(x):
    """All ways a figure or date may be written. A word stays as it is."""
    x = x.strip(); out = {x.replace("$", "").replace("£", "").replace("MXN ", "")}; bare = re.sub(r"[£]|MXN ", "$", x)
    for k in evidence.keys(bare): out |= k
    if m := re.fullmatch(r"[$£]?([\d.,]+) (million|billion)", bare):  # an answer may round or drop the zero: $128.0 million
        v = float(m[1].replace(",", "")) * (1e9 if m[2] == "billion" else 1e6); out |= evidence.money(v)
        if v >= 1e9: out |= {f"{v / 1e6:,.0f} million", f"{v / 1e6:,.1f} million"}
        out |= {f"{v / 1e6:.2f} million"} if v >= 1e6 and abs(v / 1e4 - round(v / 1e4)) < 1e-6 else set()
    if m := re.fullmatch(rf"({'|'.join(evidence.MONTHS)}) (\d{{1,2}}), (\d{{4}})", x):
        mo = evidence.MONTHS.index(m[1]) + 1; out |= {f"{m[2]} {m[1]} {m[3]}", f"{m[1][:3]} {m[2]}, {m[3]}", f"{mo}/{m[2]}/{m[3]}", f"{mo:02d}/{int(m[2]):02d}/{m[3]}", f"{m[1]} {m[2]}"}
    return sorted(s for s in out if s and float(s.replace(",", "") if re.fullmatch(r"[\d.,]+", s) and s.count(".") < 2 else 1) != 0 or s in ("0", "0.0", "zero"))


def load():
    out = {}
    for line in FILE.read_text().splitlines():
        if line and line[0] != "#":
            i, q, must = line.split("|"); out["C-" + i] = {"full": q, "must": [] if must == "-" else [sorted({s for alt in group(g) for s in spellings(alt)}) for g in must.split(";")]}
    return out


def group(g):
    """Alternatives are split at / unless the slash is part of a name or fraction."""
    for keep in ("2/3", "2004/915", "50/50"): g = g.replace(keep, keep.replace("/", "\0"))
    return [x.replace("\0", "/") for x in g.split("/")]


PATTERNS = {}


def pattern(words):
    """One search for all spellings of a figure or name."""
    k = tuple(words)
    if k not in PATTERNS:
        whole = [re.escape(x) for x in k if x[0].isalnum() and x[-1].isalnum()]; loose = [re.escape(x) for x in k if not (x[0].isalnum() and x[-1].isalnum())]
        PATTERNS[k] = re.compile("|".join(([rf"(?<![\w.,])(?:{'|'.join(whole)})(?:\.00?(?!\d))?(?!\w|[.,]\d)"] if whole else []) + loose), re.I)
    return PATTERNS[k]


def right(must, text):
    """True or False, or None when there is nothing to check for."""
    if not must: return None
    text = re.sub(r"\[\d+\](?:, ?\[\d+\])*", " ", text).replace("$", "").replace("£", "").replace("\u2019", "'")
    return all(pattern(m).search(text) for m in must)
