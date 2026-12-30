"""Tests for the Neo4j load that need no database (phase 3, Task 3).

graph_to_rows turns a ContractGraph into plain rows, one list per node label
and per relationship type, ready for `UNWIND $rows`. The Cypher queries are
fixed text, one per label and per relationship type: data only ever travels
as parameters, never inside the query text.
"""

from typing import get_args

from paths import VITAMIN_FIXTURE as FIXTURE

from contract_graphrag.graph_model.schema import ContractGraph, RelationshipType
from contract_graphrag.ingestion.graph.neo4j_load import CONSTRAINTS, NODE_QUERIES, REL_QUERIES, graph_to_rows


def _fixture() -> ContractGraph:
    return ContractGraph.model_validate_json(FIXTURE.read_text())


def test_rows_for_vitamin_fixture():
    graph = _fixture()
    rows = graph_to_rows(graph)

    # One row per node and per relationship: the same numbers as counts().
    assert {key: len(value) for key, value in rows.items()} == graph.counts()
    # The role travels with PARTY_TO, as spec 4.5 #7 asks.
    assert {row["role"] for row in rows["PARTY_TO"]} == {"Excite", "Client"}
    # Dates become ISO text, which Cypher's date() reads.
    assert graph.contracts[0].agreement_date is not None
    assert rows["Contract"][0]["agreement_date"] == graph.contracts[0].agreement_date.isoformat()
    # Every relationship row keeps its provenance.
    assert all(row["chunk_id"] for rel_type in get_args(RelationshipType) for row in rows[rel_type])


def test_one_query_per_label_and_relationship_type():
    assert set(NODE_QUERIES) == {"Contract", "Party", "Clause", "Jurisdiction"}
    assert set(REL_QUERIES) == set(get_args(RelationshipType))
    for rel_type, query in REL_QUERIES.items():
        assert f"[r:{rel_type}]" in query
        # Endpoints come from the row parameters, never pasted into the text.
        assert "row.source" in query and "row.target" in query


def test_one_uniqueness_constraint_per_node_key():
    # Spec 4.2: the four unique keys, the only thing Neo4j enforces (spec 4.4).
    keys = [
        "Contract) REQUIRE n.doc_id",
        "Party) REQUIRE n.name",
        "Clause) REQUIRE n.clause_id",
        "Jurisdiction) REQUIRE n.name",
    ]
    assert len(CONSTRAINTS) == 4
    for key, query in zip(keys, CONSTRAINTS, strict=True):
        assert key in query and "IS UNIQUE" in query
