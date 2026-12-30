"""Compare an extracted contract graph with its ground truth.

What: turn each graph into a set of readable facts ("Party Excite, Inc.",
"BINDS Anti-Assignment -> Excite, Inc."), then report the facts the ground
truth has and the extraction lacks (missing) and the reverse (extra).

Why: the phase 2 "done when" is a comparison of 23 relationships and several
nodes; doing it by eye on every run is slow and error-prone. Only what the
ground truth can judge is compared: names, categories and who is linked to
whom. Ids, chunk ids, quote wording and role wording are left out (ids are
placeholders or depend on chunking; wording is checked by hand).
"""

import re
from dataclasses import dataclass

from contract_graphrag.graph_model.schema import ContractGraph


@dataclass
class CompareReport:
    missing: list[str]  # in the ground truth, not in the extraction
    extra: list[str]  # in the extraction, not in the ground truth
    counts_actual: dict[str, int]
    counts_expected: dict[str, int]


def _match_key(name: str) -> str:
    """Key used to decide that two names are the same: lower case, letters
    and digits only ("Excite, Inc." and "EXCITE INC" -> "excite inc")."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())


def _facts(graph: ContractGraph) -> dict[str, str]:
    """Map each fact's match key to its readable form, for one graph."""
    # How each node key is shown in a fact: the contract as "Contract" (one
    # contract per graph, its doc_id is not compared), a clause by its
    # category, parties and jurisdictions by name.
    label = {c.doc_id: "Contract" for c in graph.contracts}
    label |= {c.clause_id: c.category for c in graph.clauses}
    label |= {p.name: p.name for p in graph.parties}
    label |= {j.name: j.name for j in graph.jurisdictions}

    readable = (
        [f"Party {p.name}" for p in graph.parties]
        + [f"Jurisdiction {j.name}" for j in graph.jurisdictions]
        + [f"Clause {c.category}" for c in graph.clauses]
        + [f"{r.type} {label[r.source]} -> {label[r.target]}" for r in graph.relationships]
    )
    return {_match_key(fact): fact for fact in readable}


def compare_graphs(actual: ContractGraph, expected: ContractGraph) -> CompareReport:
    """Facts of `expected` missing from `actual`, and facts of `actual` not in
    `expected`, each list sorted and written as in its own graph."""
    got, want = _facts(actual), _facts(expected)
    return CompareReport(
        missing=sorted(want[k] for k in want.keys() - got.keys()),
        extra=sorted(got[k] for k in got.keys() - want.keys()),
        counts_actual=actual.counts(),
        counts_expected=expected.counts(),
    )
