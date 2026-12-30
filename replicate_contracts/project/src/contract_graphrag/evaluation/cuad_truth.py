"""CUAD answers and extracted graphs as comparable sets of facts.

What: truth_for reads one row of master_clauses.csv, facts_for reads one
contract graph, and both return the same shape: per field, a set of
normalized values ("parties" -> {"excite", "vitamin shoppe industries"},
"agreement_date" -> {"1998-09-23"}, "clauses" -> {"Anti-Assignment", ...}).

Why: CUAD is a table, our extraction is a graph; comparing sets of facts
field by field is what spec 8.3 asks for (precision and recall per field).
CUAD does not say whom a clause binds or benefits, so BINDS/BENEFITS cannot
be scored here; only the hand-written Vitamin Shoppe graph checks those.
"""

import re
from datetime import date

from contract_graphrag.graph_model.normalize import jurisdiction_name, party_key
from contract_graphrag.graph_model.schema import CLAUSE_CATEGORIES, ContractGraph

FIELDS = ("parties", "agreement_date", "effective_date", "expiration_date", "governing_law", "clauses")

# CUAD column for each single-value field.
_DATE_COLUMNS = {
    "agreement_date": "Agreement Date-Answer",
    "effective_date": "Effective Date-Answer",
    "expiration_date": "Expiration Date-Answer",
}


def _cuad_date(text: str) -> set[str]:
    """{"1998-09-23"} from "9/23/98"; an empty answer is no fact (empty set).

    Two-digit years below 50 are 20xx: CUAD contracts run from 1997 to 2020.
    """
    match = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})\s*", text)
    if not match:
        return set()
    month, day, year = (int(g) for g in match.groups())
    if year < 100:
        year += 2000 if year < 50 else 1900
    return {date(year, month, day).isoformat()}


# A parenthesis holding a defined term ("Client", "Party A"): CUAD's alias.
# One without quotes, as in "Fonterra (USA) Inc.", is part of the name.
_DEFINED_TERM = re.compile(r'\([^()]*["“”][^()]*(?:\)|$)')  # straight or curly quotes
# A defined term with no parenthesis around it: 'Excite, Inc."Excite"'.
_BARE_TERM = re.compile(r'["“][^"“”]*["”]')
# A segment that only lists defined terms ("Party A, Party B, Party C").
_TERM_LIST = re.compile(r"^(?:party\s+\w+[\s,]*(?:and\s+)?)+$", re.I)


def _cuad_parties(text: str) -> set[str]:
    """Party keys from 'Excite, Inc. ("Excite"); Vitamin ... ("Client")'.

    Defined terms are removed before splitting on ";", because CUAD sometimes
    writes a ";" inside one ('("VNE"; collectively with VNI, "VERT")').
    """
    while (stripped := _DEFINED_TERM.sub("", text)) != text:
        text = stripped
    text = _BARE_TERM.sub("", text)
    names = (part.strip(" ,") for part in text.split(";"))
    return {party_key(name) for name in names if name and not _TERM_LIST.match(name)}


def truth_for(row: dict[str, str]) -> dict[str, set[str]]:
    """The facts CUAD annotates for one contract, per field."""
    law = row.get("Governing Law-Answer", "").strip()
    return {
        "parties": _cuad_parties(row.get("Parties-Answer", "")),
        **{field: _cuad_date(row.get(column, "")) for field, column in _DATE_COLUMNS.items()},
        "governing_law": {jurisdiction_name(law)} if law else set(),
        "clauses": {c for c in CLAUSE_CATEGORIES if row.get(f"{c}-Answer", "").strip() == "Yes"},
    }


def facts_for(graph: ContractGraph) -> dict[str, set[str]]:
    """The same fields, read from one contract's graph."""
    (contract,) = graph.contracts  # one contract per graph (AMENDS stubs are not added here)

    def day(value: date | None) -> set[str]:
        return {value.isoformat()} if value else set()

    return {
        "parties": {party_key(p.name) for p in graph.parties},
        "agreement_date": day(contract.agreement_date),
        "effective_date": day(contract.effective_date),
        "expiration_date": day(contract.expiration_date),
        "governing_law": {jurisdiction_name(j.name) for j in graph.jurisdictions},
        "clauses": {c.category for c in graph.clauses},
    }
