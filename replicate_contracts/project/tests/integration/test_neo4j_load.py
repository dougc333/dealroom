"""Integration test for the Neo4j load: MERGE makes a reload safe.

Needs the Docker Compose services running:
    docker compose -f infra/docker-compose.yml --env-file .env up -d
Run with:
    uv run pytest -m integration -v

It loads the Vitamin Shoppe ground truth (spec 4.6) into the real Neo4j.
Every node key gets the prefix "test-<random id>", so the run never touches
real contracts, and everything with that prefix is deleted at the end.
Counts are compared as "after minus before" for the same reason.
"""

import pytest
from conftest import VITAMIN, prefixed, read_graph  # shared with the tool tests

from contract_graphrag.graph_model.schema import ContractGraph, Relationship
from contract_graphrag.ingestion.graph.neo4j_load import graph_counts, load_amends, load_contract

pytestmark = pytest.mark.integration  # every test in this file is "integration"


def _prefixed(prefix: str) -> ContractGraph:
    """The Vitamin Shoppe fixture with every key prefixed (see conftest.py)."""
    return prefixed(read_graph(VITAMIN), prefix)


def _delta(after: dict[str, int], before: dict[str, int]) -> dict[str, int]:
    return {key: after[key] - before[key] for key in after}


def test_load_twice_gives_same_counts(driver, prefix):
    graph = _prefixed(prefix)
    before = graph_counts(driver)

    load_contract(driver, graph)
    load_contract(driver, graph)  # MERGE: the second load adds nothing

    # Spec 4.6: 1 contract, 2 parties, 4 clauses, 1 jurisdiction, 23 relationships.
    assert _delta(graph_counts(driver), before) == graph.counts()


def test_reload_with_fewer_clauses_removes_the_old_ones(driver, prefix):
    graph = _prefixed(prefix)
    before = graph_counts(driver)
    load_contract(driver, graph)

    # A new extraction of the same contract without one clause category.
    dropped = graph.clauses[0].clause_id
    smaller = graph.model_copy(
        update={
            "clauses": graph.clauses[1:],
            "relationships": [r for r in graph.relationships if dropped not in (r.source, r.target)],
        }
    )
    load_contract(driver, smaller)

    # The dropped clause and its edges are gone; nothing else changed.
    assert _delta(graph_counts(driver), before) == ContractGraph.model_validate(smaller.model_dump()).counts()


def test_amends_edge_is_loaded(driver, prefix):
    # Two contracts already in Neo4j; the AMENDS edge goes between them after.
    for key in ("base", "amendment"):
        load_contract(driver, ContractGraph(contracts=[{"doc_id": f"{prefix}-{key}", "title": key}]))
    before = graph_counts(driver)["AMENDS"]

    rel = Relationship(type="AMENDS", source=f"{prefix}-amendment", target=f"{prefix}-base", chunk_id="c0")
    load_amends(driver, [rel])
    load_amends(driver, [rel])  # MERGE again: still one edge

    assert graph_counts(driver)["AMENDS"] - before == 1
