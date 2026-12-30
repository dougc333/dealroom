"""Tests for the Vitamin Shoppe ground truth (spec 4.6).

The fixture is the graph the extraction must reproduce in phase 2, written by
hand from the CUAD annotations. These tests check that it is a valid graph
and that its counts are exactly the ones spec 4.6 states.
"""

from paths import VITAMIN_FIXTURE as FIXTURE

from contract_graphrag.graph_model.schema import ContractGraph, clause_id


def load_fixture() -> ContractGraph:
    # model_validate_json runs every schema check again while reading.
    return ContractGraph.model_validate_json(FIXTURE.read_text())


def test_fixture_is_a_valid_graph_with_the_counts_of_spec_4_6():
    counts = load_fixture().counts()
    assert counts == {
        "Contract": 1,
        "Party": 2,
        "Clause": 4,
        "Jurisdiction": 1,
        "PARTY_TO": 2,
        "HAS_CLAUSE": 4,
        "BINDS": 8,
        "BENEFITS": 8,
        "GOVERNED_BY": 1,
        "AMENDS": 0,
    }
    relationships = sum(v for k, v in counts.items() if k.isupper())
    assert relationships == 23


def test_fixture_clause_ids_follow_clause_id():
    graph = load_fixture()
    key = graph.contracts[0].doc_id
    for clause in graph.clauses:
        assert clause.clause_id == clause_id(key, clause.category)


def test_clause_id_is_stable_and_distinct():
    a = clause_id("contract-a", "Anti-Assignment")
    assert a == clause_id("contract-a", "Anti-Assignment")  # same input, same id
    assert a != clause_id("contract-b", "Anti-Assignment")  # other contract
    assert a != clause_id("contract-a", "License Grant")  # other category
