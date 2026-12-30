"""The shape check of the full-graph run (tools/check.py): it decides whether
phase 4 is done, so it must catch an answer that breaks spec 5."""

from contract_graphrag.chat.tools.check import shape_problems

GOOD_SEARCH = {"chunks": [{"text": "t", "chunk_id": "c1", "doc_id": "d1", "score": 0.03}]}


def test_good_answer_has_no_problem():
    assert shape_problems("search_chunks", GOOD_SEARCH) == []


def test_missing_field_is_a_problem():
    bad = {"chunks": [{"text": "t", "doc_id": "d1", "score": 0.03}]}
    assert "chunks[0] lacks chunk_id" in shape_problems("search_chunks", bad)


def test_answer_without_any_chunk_id_is_a_problem():
    # Spec 5.3: every answer carries chunk_ids, so the agent can cite.
    assert "no chunk_id to cite" in shape_problems("filter_contracts", {"count": 0, "contracts": []})


def test_contract_listed_without_a_source_is_a_problem():
    # The field name holds "chunk_id"; an empty list must still be caught.
    answer = {
        "count": 1,
        "contracts": [{"doc_id": "d1", "title": "t", "counterparties": [], "jurisdiction": None, "chunk_ids": []}],
    }
    assert "contracts[0] has no chunk_id to cite" in shape_problems("filter_contracts", answer)
