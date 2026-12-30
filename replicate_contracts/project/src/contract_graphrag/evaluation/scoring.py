"""Scoring the agents' answers against the golden set, in plain Python.

What: score_answer reads a free-text answer and compares it with the golden
answer of its kind: a law, a date, yes/no, a count, a list of companies.
It returns correct True or False with a reason, or None when Python cannot
tell (a list of contracts, a count among several numbers, a date that is
not written): those go to the Claude subagents (plan D4).

Why: most golden answers are a name, a date or a number. Reading them with
rules is free, exact and gives the same verdict every time; a judge is only
needed where the wording has to be understood.
"""

import re
from dataclasses import dataclass
from datetime import date

from contract_graphrag.evaluation.golden import PARTY_NAMES
from contract_graphrag.graph_model.normalize import LAW_ALIASES, US_STATES, party_key


@dataclass(frozen=True)
class Verdict:
    correct: bool | None  # None: Python cannot tell, the subagents decide
    reason: str


# The agent's ways of saying the contracts do not answer (the prompt asks
# for "not found in the contracts").
_NOT_FOUND = re.compile(
    r"not found|could not find|cannot find|can't find|no information|"
    r"do(?:es)? not (?:say|mention|contain|state)",
    re.I,
)


# --- Laws ---------------------------------------------------------------------


def _law_names(law: str) -> list[str]:
    """'People's Republic of China' and its short forms ('PRC', 'China')."""
    short = [alias for alias, full in LAW_ALIASES.items() if full == law and not alias.startswith("the ")]
    return [law, *short]


# Every law a golden answer can be: the US states and the laws with aliases.
_KNOWN_LAWS = set(US_STATES.values()) | set(LAW_ALIASES.values())


def _names_law(law: str, text: str) -> bool:
    return any(re.search(rf"\b{re.escape(name)}\b", text, re.I) for name in _law_names(law))


def _score_law(golden: str, text: str) -> Verdict:
    if not _names_law(golden, text):
        return Verdict(False, f"does not name {golden}")
    # The right law next to another law or a "not found" is for the judges:
    # the answer may say the other one governs (review finding 2).
    others = sorted(law for law in _KNOWN_LAWS - {golden} if _names_law(law, text))
    if others or _NOT_FOUND.search(text):
        return Verdict(None, f"names {golden} and also {', '.join(others) or 'not found'}")
    return Verdict(True, f"names {golden}")


# --- Dates --------------------------------------------------------------------

_MONTHS = {
    m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)
}
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"  # noqa: E501 (one regex reads better whole)
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_DATE_PATTERNS = [
    # 1998-03-31
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), lambda m: (m[1], m[2], m[3])),
    # March 31, 1998
    (re.compile(rf"\b{_MONTH}\s+{_DAY},?\s+(\d{{4}})\b", re.I), lambda m: (m[3], _MONTHS[m[1][:3].lower()], m[2])),
    # 31 March 1998, the 31st day of March, 1998
    (
        re.compile(rf"\b{_DAY}\s+(?:day\s+of\s+)?{_MONTH},?\s+(\d{{4}})\b", re.I),
        lambda m: (m[3], _MONTHS[m[2][:3].lower()], m[1]),
    ),
    # 3/31/98, 3/31/1998 (US order, as in CUAD)
    (
        re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})\b"),
        lambda m: (int(m[3]) + (0 if len(m[3]) == 4 else 2000 if int(m[3]) < 50 else 1900), m[1], m[2]),
    ),
]


def _dates(text: str) -> set[str]:
    """Every date written in the text, as ISO strings."""
    found = set()
    for pattern, parts in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            try:
                year, month, day = (int(p) for p in parts(match))
                found.add(date(year, month, day).isoformat())
            except ValueError:  # "February 30": not a date
                continue
    return found


def _without_dates(text: str) -> str:
    for pattern, _ in _DATE_PATTERNS:
        text = pattern.sub(" ", text)
    return text


def _score_date(golden: str, text: str) -> Verdict:
    found = _dates(text)
    if found == {golden}:
        return Verdict(True, f"gives {golden}")
    if golden in found:
        return Verdict(None, f"several dates: {', '.join(sorted(found))}")
    if found:
        return Verdict(False, f"gives {', '.join(sorted(found))}, not {golden}")
    if _NOT_FOUND.search(text):
        return Verdict(False, f"says not found; the answer is {golden}")
    return Verdict(None, "no date written")


# --- Yes / no -----------------------------------------------------------------


def _score_yes_no(golden: str, text: str) -> Verdict:
    match = re.match(r"\W*(yes|no)\b", text, re.I)
    if not match:
        return Verdict(None, "does not start with yes or no")
    said = match[1].lower()
    return Verdict(said == golden, f"says {said}, the answer is {golden}")


# --- Counts -------------------------------------------------------------------

_NUMBER_WORDS = {
    w: i
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
}
# A number word counts only before what it counts ("eight contracts", "two of
# them"), so the pronoun in "has one." is not read as 1.
_COUNTED = r"(?=\s+(?:\(\d+\)\s+)?(?:\w+\s+)?(?:contracts?|agreements?|documents?|parties|of\b))"
_NUMBER_WORD = re.compile(rf"\b({'|'.join(_NUMBER_WORDS)})\b{_COUNTED}", re.I)
_ZERO = re.compile(r"\b(?:none|zero|no\s+(?:\w+\s+)?(?:contracts?|agreements?))\b", re.I)


def _numbers(text: str) -> set[int]:
    """The counts in the text: digits and number words, not dates, years or
    section numbers ("12.4")."""
    text = _without_dates(text)
    text = re.sub(r"\b(?:19|20)\d{2}\b|\b\d+\.\d+\b", " ", text)
    found = {int(d) for d in re.findall(r"\b\d+\b", text)}
    found |= {_NUMBER_WORDS[w.lower()] for w in _NUMBER_WORD.findall(text)}
    return found


def _score_count(golden: int, text: str) -> Verdict:
    found = _numbers(text)
    if found == {golden}:
        return Verdict(True, f"counts {golden}")
    if golden in found:
        return Verdict(None, f"several numbers: {sorted(found)}")
    # "None of its 5 contracts": the number may be a total, not the count
    # (review finding 4).
    if found and _ZERO.search(text):
        return Verdict(None, f"says none and also {sorted(found)}")
    if found:
        return Verdict(False, f"counts {sorted(found)}, not {golden}")
    if _ZERO.search(text):
        return Verdict(golden == 0, f"says none, the answer is {golden}")
    if _NOT_FOUND.search(text):
        return Verdict(None if golden == 0 else False, f"says not found, the answer is {golden}")
    return Verdict(None, "no number written")


# --- Lists of companies -------------------------------------------------------


def _plain(text: str) -> str:
    """Lower case, no apostrophes, words separated by single spaces."""
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", re.sub(r"['’]", "", text.lower())).split()) + " "  # noqa: RUF001 (curly apostrophe)


# Each company by every form it may be written in: its CUAD key and its
# readable name ("bank of america n a", "bank of america").
# Short names CUAD's key does not hold (review finding 5): its key for this
# company is "vertical enterprises llc formerly known as tradeum inc which
# d b a verticalnet solutions", which no answer writes out.
_SHORT_FORMS = {
    "vertical enterprises": "Vertical Enterprises (VerticalNet Solutions)",
    "verticalnet solutions": "Vertical Enterprises (VerticalNet Solutions)",
}
_PARTY_FORMS = sorted(
    {(form, display) for key, display in PARTY_NAMES.items() for form in (key, party_key(display))}
    | set(_SHORT_FORMS.items()),
    key=lambda pair: len(pair[0]),
    reverse=True,
)


def _companies(text: str) -> set[str]:
    """The companies named in the text, by readable name. Longer names are
    matched first and blanked, so 'VerticalNet Solutions' is not also read
    as 'VerticalNet'."""
    plain = _plain(text)
    found = set()
    for form, display in _PARTY_FORMS:
        if f" {form} " in plain:
            found.add(display)
            plain = plain.replace(f" {form} ", " | ")
    return found


def _score_list(golden: list[str], text: str) -> Verdict:
    found = _companies(text)
    missing, extra = sorted(set(golden) - found), sorted(found - set(golden))
    if not missing and not extra:
        return Verdict(True, "every company, no other")
    parts = ([f"missing {', '.join(missing)}"] if missing else []) + ([f"extra {', '.join(extra)}"] if extra else [])
    return Verdict(False, "; ".join(parts))


# --- Entry points -------------------------------------------------------------


def score_answer(question: dict, answer: str | None) -> Verdict:
    """The verdict on one answer. `question` is a golden-set line (at least
    `answer` and `answer_kind`); `answer` is None when the run failed."""
    if answer is None:
        return Verdict(False, "no answer (error or timeout)")
    golden, kind = question["answer"], question["answer_kind"]
    if kind == "law":
        return _score_law(golden, answer)
    if kind == "date":
        return _score_date(golden, answer)
    if kind == "yes_no":
        return _score_yes_no(golden, answer)
    if kind == "count":
        return _score_count(golden, answer)
    if kind == "list":
        return _score_list(golden, answer)
    return Verdict(None, "a list of contracts: judged by the subagents")


def source_support(supported: list[bool]) -> float | None:
    """Share of an answer's sources that support their claim (measurement 3).
    No sources: no score, not 100%."""
    return sum(supported) / len(supported) if supported else None


def answer_evaluator(outputs: dict, reference_outputs: dict) -> dict:
    """score_answer in the shape langsmith.evaluate expects. A None score is
    filled later by the subagents' feedback."""
    verdict = score_answer(reference_outputs, outputs.get("answer"))
    score = None if verdict.correct is None else int(verdict.correct)
    return {"key": "correct", "score": score, "comment": verdict.reason}
