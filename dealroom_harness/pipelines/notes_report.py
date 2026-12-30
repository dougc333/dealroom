"""From thousands of short notes to one report, without a model.

The step that read the whole room wrote about 20,000 notes, and the report then used 21 of them. Here notes about the same
matter are put together (same rare words, names and figures), the groups are ranked, and as many as fit go into the report
with their exact quotes. It costs nothing. It does not judge: a group says what the files say, not what it means."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import math
import re
from typing import Dict, List, Sequence, Set, Tuple

from dealroom_harness.types import TriageCard

WEIGHT = {"candidate_red_flag": 4.0, "cross_check_needed": 1.0, "cleared_non_issue": 0.25}
_WORD = re.compile(r"[a-z][a-z'-]{2,}|\d[\d,.]*\d|\d")
_MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*(billion|million|bn|mm|m|b|k|thousand)?\b", re.I)
_UNIT = {"b": 1e9, "bn": 1e9, "billion": 1e9, "m": 1e6, "mm": 1e6, "million": 1e6, "k": 1e3, "thousand": 1e3}


@dataclass
class Group:
    notes: List[TriageCard]  # the first one is the center
    score: float = 0.0

    @property
    def files(self) -> List[str]:
        return list(dict.fromkeys(n.doc_id for n in self.notes))


def _text(n: TriageCard) -> str:
    return " ".join([n.title, *n.entities, *n.numbers, n.verbatim_quote, n.reason])


def _words(n: TriageCard) -> Counter:
    return Counter(w.strip(".,'-") for w in _WORD.findall(_text(n).lower()))


def largest_amount(text: str) -> float:
    out = 0.0
    for number, unit in _MONEY.findall(text):
        try:
            out = max(out, float(number.replace(",", "")) * _UNIT.get(unit.lower(), 1.0))
        except ValueError:
            continue
    return out


def usable(notes: Sequence[TriageCard]) -> List[TriageCard]:
    """Notes with a proven quote that are more than routine, each fact once per file."""
    seen: Set[Tuple[str, str]] = set()
    out = []
    for n in notes:
        key = (n.doc_id, " ".join(n.verbatim_quote.lower().split())[:160])
        if n.quote_verified and n.classification in WEIGHT and key not in seen:
            seen.add(key)
            out.append(n)
    return out


def group_notes(notes: Sequence[TriageCard], alike: float = 0.3, most: int = 16) -> List[Group]:
    """Each note joins the group whose center it is most alike. Red flags become centers first."""
    counts = [_words(n) for n in notes]
    df = Counter(w for c in counts for w in c)
    size = len(notes)
    vectors: List[Dict[str, float]] = []
    for c in counts:
        v = {w: (1 + math.log(k)) * math.log(size / df[w]) for w, k in c.items() if 1 < df[w] <= max(2, size * 0.05)}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vectors.append({w: x / norm for w, x in sorted(v.items(), key=lambda kv: -kv[1])[:25]})
    order = sorted(range(size), key=lambda i: (-WEIGHT[notes[i].classification], -min(len(notes[i].numbers), 5), i))
    groups: List[Group] = []
    centers: Dict[str, List[Tuple[int, float]]] = defaultdict(list)
    for i in order:
        near: Dict[int, float] = defaultdict(float)
        for w, x in vectors[i].items():
            for g, y in centers[w]:
                near[g] += x * y
        best = next((g for g, s in sorted(near.items(), key=lambda kv: -kv[1])[:5] if s >= alike and len(groups[g].notes) < most), None)
        if best is not None:
            groups[best].notes.append(notes[i])
            continue
        for w, x in vectors[i].items():
            centers[w].append((len(groups), x))
        groups.append(Group([notes[i]]))
    return groups


def _figures(n: TriageCard) -> Set[str]:
    return {x.strip(".,") for x in re.findall(r"\d[\d,.]*", " ".join([*n.numbers, n.verbatim_quote]))}


def _clip(quote: str, limit: int) -> str:
    quote = " ".join(quote.split())
    return quote if len(quote) <= limit else quote[:limit].rsplit(" ", 1)[0] + " ..."


def shown(g: Group) -> List[TriageCard]:
    """The center, and the notes that add a figure not shown yet."""
    out, have = [g.notes[0]], _figures(g.notes[0])
    for n in g.notes[1:]:
        new = _figures(n) - have
        if new:
            out.append(n)
            have |= new
    return out


def block(number: int, g: Group, quote: int = 220) -> str:
    head = g.notes[0]
    lines = [f"### {number}. {head.title} ({head.risk_category})", head.reason]
    lines += [f'- "{_clip(n.verbatim_quote, quote)}" ({n.doc_id.rsplit("/", 1)[-1]}{", " + n.location if n.location else ""})' for n in shown(g)]
    return "\n".join(x for x in lines if x)


def rank(groups: List[Group]) -> List[Group]:
    """First: red flags, seen in several files, about a lot of money, told in few words."""
    for g in groups:
        kinds = sum(WEIGHT[n.classification] for n in g.notes)
        money = max(largest_amount(_text(n)) for n in g.notes)
        g.score = math.sqrt(kinds) * (1 + 0.5 * math.log(len(g.files))) * (1 + 0.3 * math.log10(1 + money / 1e5)) / math.sqrt(len(block(1, g)))
    return spread(sorted(groups, key=lambda g: -g.score))


def spread(groups: List[Group], penalty: float = 1.0, first: int = 400) -> List[Group]:
    """The same order, but a subject that is already in the list moves down: one lawsuit had 5 of the first 10 places.

    Only the first places are chosen this way; the rest keep their order."""
    counts = []
    for g in groups:
        c: Counter = Counter()
        for n in g.notes:
            c.update({w for w in (x.strip(".,'-") for x in _WORD.findall(" ".join([n.title, *n.entities, *n.numbers]).lower())) if w})
        counts.append(c)
    df = Counter(w for c in counts for w in c)
    holds: Dict[str, List[Tuple[int, float]]] = defaultdict(list)
    vectors = []
    for i, c in enumerate(counts):
        v = {w: math.sqrt(k) * math.log(len(groups) / df[w]) for w, k in c.items() if df[w] > 1}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        v = {w: x / norm for w, x in sorted(v.items(), key=lambda kv: (-kv[1], kv[0]))[:20]}
        vectors.append(v)
        for w, x in v.items():
            holds[w].append((i, x))
    like, left, out = [0.0] * len(groups), dict.fromkeys(range(len(groups))), []
    while left and len(out) < first:
        i = max(left, key=lambda j: (groups[j].score / (1 + penalty * like[j]), -j))
        del left[i]
        out.append(groups[i])
        for w, x in vectors[i].items():
            for j, y in holds[w]:
                like[j] += x * y
    return out + [groups[j] for j in left]


def fit(groups: Sequence[Group], max_chars: int = 140_000) -> List[Group]:
    """The best groups that fit in a report of this length."""
    out, used = [], 0
    for g in groups:
        size = len(block(len(out) + 1, g)) + 2
        if used + size > max_chars:
            break
        out.append(g)
        used += size
    return out


def write_report(notes: Sequence[TriageCard], title: str, max_chars: int = 140_000) -> Tuple[str, List[Group]]:
    chosen = fit(rank(group_notes(usable(notes))), max_chars)
    head = f"# M&A Due Diligence Red Flags Report: {title}\n\n{len(chosen)} matters, most important first. Every quote was found word for word in the file named after it.\n"
    return head + "\n" + "\n\n".join(block(i, g) for i, g in enumerate(chosen, 1)) + "\n", chosen
