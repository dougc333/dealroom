"""Tests for comparing an extracted graph with the ground truth.

Each test starts from the Vitamin Shoppe fixture, changes one thing, and
checks what compare_graphs reports. "missing" is what the ground truth has
and the extraction lacks (fails phase 2); "extra" is what the extraction
added (judged by hand, decision D3).
"""

import json

from paths import VITAMIN_FIXTURE as FIXTURE

from contract_graphrag.graph_model.schema import ContractGraph, clause_id
from contract_graphrag.ingestion.extraction.compare import compare_graphs


def fixture_dict() -> dict:
    """The ground truth as a plain dict, so a test can change it."""
    return json.loads(FIXTURE.read_text())


def as_graph(data: dict) -> ContractGraph:
    return ContractGraph.model_validate(data)


def anti_assignment_id(data: dict) -> str:
    return clause_id(data["contracts"][0]["doc_id"], "Anti-Assignment")


def test_identical_graphs_have_no_differences():
    report = compare_graphs(as_graph(fixture_dict()), as_graph(fixture_dict()))
    assert report.missing == []
    assert report.extra == []
    assert report.counts_actual == report.counts_expected


def test_missing_edge_is_reported():
    data = fixture_dict()
    clause = anti_assignment_id(data)
    data["relationships"] = [
        r
        for r in data["relationships"]
        if not (r["type"] == "BINDS" and r["source"] == clause and r["target"] == "Excite, Inc.")
    ]
    report = compare_graphs(as_graph(data), as_graph(fixture_dict()))
    assert report.missing == ["BINDS Anti-Assignment -> Excite, Inc."]
    assert report.extra == []


def test_extra_clause_is_reported():
    # The LLM finds an Exclusivity clause that CUAD did not annotate.
    data = fixture_dict()
    doc_id = data["contracts"][0]["doc_id"]
    new_id = clause_id(doc_id, "Exclusivity")
    chunk = data["clauses"][0]["chunk_id"]
    data["clauses"].append({"clause_id": new_id, "category": "Exclusivity", "text": "...", "chunk_id": chunk})
    data["relationships"].append({"type": "HAS_CLAUSE", "source": doc_id, "target": new_id, "chunk_id": chunk})
    report = compare_graphs(as_graph(data), as_graph(fixture_dict()))
    assert report.missing == []
    assert report.extra == ["Clause Exclusivity", "HAS_CLAUSE Contract -> Exclusivity"]


def test_case_and_punctuation_in_names_do_not_count():
    # "EXCITE INC" and "Excite, Inc." are the same party for this comparison.
    data = fixture_dict()
    text = json.dumps(data).replace('"Excite, Inc."', '"EXCITE INC"')
    report = compare_graphs(as_graph(json.loads(text)), as_graph(fixture_dict()))
    assert report.missing == []
    assert report.extra == []


def test_ids_quotes_and_roles_do_not_count():
    # doc_id is a placeholder in phase 2, chunk ids depend on chunking, and
    # quote and role wording are judged by hand, not by this comparison.
    data = fixture_dict()
    old_doc = data["contracts"][0]["doc_id"]
    text = json.dumps(data).replace(old_doc, "another-doc-id")
    data = json.loads(text)
    for clause in data["clauses"]:
        clause["text"] = "a different quote"
        clause["chunk_id"] = "chunk-x"
    for rel in data["relationships"]:
        rel["chunk_id"] = "chunk-x"
        if rel["type"] == "PARTY_TO":
            rel["role"] = "Some Role"
    report = compare_graphs(as_graph(data), as_graph(fixture_dict()))
    assert report.missing == []
    assert report.extra == []
