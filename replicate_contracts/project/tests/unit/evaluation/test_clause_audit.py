"""Tests for the blind audit of extracted clauses (phase 3, Task 6b).

The audit asks independent judges whether clauses fit their category. They
see a mix of "extra" clauses (extracted, not in CUAD) and "control" clauses
(extracted and in CUAD), shuffled and without labels; the labels are kept
apart and crossed with the verdicts afterwards.
"""

from contract_graphrag.evaluation.clause_audit import audit_items, blind, tally
from contract_graphrag.graph_model.schema import ContractGraph, clause_id
from contract_graphrag.ingestion.extraction.prompt import CATEGORY_DEFINITIONS


def _graph(key: str, categories: list[str]) -> ContractGraph:
    clauses = [
        {"clause_id": clause_id(key, c), "category": c, "text": f"{c} quote", "chunk_id": f"{key}-c1"}
        for c in categories
    ]
    rels = [{"type": "HAS_CLAUSE", "source": key, "target": c["clause_id"], "chunk_id": c["chunk_id"]} for c in clauses]
    return ContractGraph.model_validate(
        {"contracts": [{"doc_id": key, "title": key}], "clauses": clauses, "relationships": rels}
    )


GRAPHS = {
    "K1": _graph("K1", ["Exclusivity", "Non-Compete", "Audit Rights"]),
    "K2": _graph("K2", ["Exclusivity"]),
    "K3": _graph("K3", ["Exclusivity"]),
}
TRUTHS = {"K1": {"Non-Compete"}, "K2": set(), "K3": {"Exclusivity"}}
PASSAGES = {f"{k}-c1": f"passage of {k}" for k in GRAPHS}


def test_items_are_extras_and_controls_of_the_chosen_categories():
    items = audit_items(GRAPHS, TRUTHS, PASSAGES, ["Exclusivity", "Non-Compete"], max_extras=5, max_controls=2)
    found = sorted((i["contract"], i["category"], i["label"]) for i in items)
    assert found == [
        ("K1", "Exclusivity", "extra"),
        ("K1", "Non-Compete", "control"),
        ("K2", "Exclusivity", "extra"),
        ("K3", "Exclusivity", "control"),
    ]  # Audit Rights is not a chosen category
    item = next(i for i in items if i["contract"] == "K2")
    assert item["quote"] == "Exclusivity quote" and item["passage"] == "passage of K2"
    assert item["cuad_question"] == CATEGORY_DEFINITIONS["Exclusivity"]  # the official CUAD question


def test_limits_per_category_and_same_sample_for_same_seed():
    items = audit_items(GRAPHS, TRUTHS, PASSAGES, ["Exclusivity"], max_extras=1, max_controls=0, seed=3)
    assert [i["label"] for i in items] == ["extra"]
    again = audit_items(GRAPHS, TRUTHS, PASSAGES, ["Exclusivity"], max_extras=1, max_controls=0, seed=3)
    assert items == again
    assert [i["id"] for i in items] == ["A00"]


def test_blind_hides_label_and_contract():
    items = audit_items(GRAPHS, TRUTHS, PASSAGES, ["Exclusivity"], max_extras=5, max_controls=5)
    for item in blind(items):
        assert set(item) == {"id", "category", "cuad_question", "quote", "passage"}


def test_tally_counts_verdicts_by_category_and_label():
    items = [
        {"id": "A00", "category": "Exclusivity", "label": "extra"},
        {"id": "A01", "category": "Exclusivity", "label": "extra"},
        {"id": "A02", "category": "Exclusivity", "label": "control"},
    ]
    verdicts = {"A00": "no", "A01": "yes", "A02": "yes"}
    assert tally(items, verdicts) == {"Exclusivity": {"extra": {"no": 1, "yes": 1}, "control": {"yes": 1}}}
