"""Tests for the extraction scores (phase 3, Task 6, spec 8.3 measurement 1).

Precision: of the facts extracted, the share CUAD also has.
Recall: of the facts CUAD has, the share extracted.
Both are summed over all contracts first (micro-average), then divided.
"""

from contract_graphrag.evaluation.extraction_eval import duplicate_candidates, score


def test_score_counts():
    pairs = [
        # (extracted, truth) for two contracts, one field
        ({"clauses": {"A", "B", "C"}}, {"clauses": {"A", "B"}}),  # tp 2, fp 1
        ({"clauses": {"D"}}, {"clauses": {"D", "E"}}),  # tp 1, fn 1
    ]
    s = score(pairs)["clauses"]
    assert (s["tp"], s["fp"], s["fn"]) == (3, 1, 1)
    assert s["precision"] == 0.75 and s["recall"] == 0.75


def test_score_with_nothing_to_find_is_none_not_a_crash():
    s = score([({"governing_law": set()}, {"governing_law": set()})])["governing_law"]
    assert s["precision"] is None and s["recall"] is None


def test_extracted_value_where_cuad_has_none_counts_against_precision():
    s = score([({"expiration_date": {"2001-11-19"}}, {"expiration_date": set()})])["expiration_date"]
    assert (s["tp"], s["fp"], s["fn"]) == (0, 1, 0)


def test_duplicate_candidates():
    names = ["Excite, Inc.", "Excite Holdings, Inc.", "NetGrocer, Inc.", "VerticalNet, Inc.", "Verticalnet Inc"]
    pairs = duplicate_candidates(names)
    assert ("Excite Holdings, Inc.", "Excite, Inc.") in pairs  # one name contains the other
    assert all("NetGrocer, Inc." not in pair for pair in pairs)
    # Same key ("verticalnet") is already one node after normalization: not a candidate.
    assert all(set(pair) != {"VerticalNet, Inc.", "Verticalnet Inc"} for pair in pairs)
