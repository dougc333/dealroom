"""Shared fixtures for the integration tests that use Neo4j.

The real graph (30 contracts) lives in the same Neo4j, so every key a test
writes gets the prefix "test-<random id>": node keys, and also the chunk ids
on nodes and edges, so a test that looks chunks up never meets real ones.
Everything with the prefix is deleted when the test ends.
"""

import json
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest
from neo4j import GraphDatabase

from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.graph.neo4j_load import create_constraints, load_contract
from contract_graphrag.neo4j_db.config import get_neo4j_settings

FIXTURES = Path(__file__).parents[1] / "fixtures"
VITAMIN = FIXTURES / "vitamin_shoppe_expected.json"
SECOND = FIXTURES / "second_contract.json"


@pytest.fixture
def driver():
    neo4j = get_neo4j_settings()
    with GraphDatabase.driver(neo4j.neo4j_uri, auth=(neo4j.neo4j_user, neo4j.neo4j_password.get_secret_value())) as drv:
        create_constraints(drv)
        yield drv


@pytest.fixture
def prefix(driver):
    """A unique prefix for this test's keys; its nodes are deleted after."""
    value = f"test-{uuid.uuid4().hex[:8]}"
    yield value
    driver.execute_query(
        "MATCH (n) WHERE any(k IN [n.doc_id, n.name, n.clause_id, n.test_prefix] WHERE k STARTS WITH $p) "
        "DETACH DELETE n",
        p=value,
    )


def prefixed(graph: ContractGraph, prefix: str, doc_id: str | None = None) -> ContractGraph:
    """The graph with every key and chunk id prefixed; edges follow their nodes.

    With doc_id, the contract gets that id instead (the tools accept only
    UUIDs, like the real OpenArch ids) and a test_prefix property, so the
    cleanup above still finds it.
    """
    data = graph.model_dump(mode="json")

    def p(value: str) -> str:
        return f"{prefix}-{value}"

    new = {c["doc_id"]: doc_id or p(c["doc_id"]) for c in data["contracts"]}
    new |= {x["name"]: p(x["name"]) for x in data["parties"] + data["jurisdictions"]}
    new |= {c["clause_id"]: p(c["clause_id"]) for c in data["clauses"]}
    for c in data["contracts"]:
        c["doc_id"] = new[c["doc_id"]]
    for x in data["parties"] + data["jurisdictions"]:
        x["name"] = new[x["name"]]
    for c in data["clauses"]:
        c["clause_id"], c["chunk_id"] = new[c["clause_id"]], p(c["chunk_id"])
    for r in data["relationships"]:
        r["source"], r["target"], r["chunk_id"] = new[r["source"]], new[r["target"]], p(r["chunk_id"])
    return ContractGraph.model_validate(data)


def read_graph(path: Path) -> ContractGraph:
    return ContractGraph.model_validate(json.loads(path.read_text()))


@dataclass
class ToolGraph:
    """What a tool test needs to know about the loaded test graph."""

    prefix: str
    vitamin_id: str  # doc_id (a UUID) of the Vitamin Shoppe contract
    second_id: str  # doc_id of the synthetic second contract

    def name(self, value: str) -> str:
        """The prefixed form of a party, jurisdiction, clause or chunk id."""
        return f"{self.prefix}-{value}"


EDGE_TEXT = {
    "GOVERNED_BY": "This Agreement shall be governed by the laws of {}.",
    "PARTY_TO": "This Agreement is made by {}.",
}


@pytest.fixture
def tool_graph(driver, prefix) -> ToolGraph:
    """Vitamin Shoppe and the second contract loaded together: Excite is one
    node shared by both, California and New York one contract each."""
    ids = ToolGraph(prefix, vitamin_id=str(uuid.uuid4()), second_id=str(uuid.uuid4()))
    for path, doc_id in ((VITAMIN, ids.vitamin_id), (SECOND, ids.second_id)):
        graph = prefixed(read_graph(path), prefix, doc_id)
        # Law and party edges hold the sentence naming them (graph.evidence).
        texts = {
            (r.type, r.source, r.target): EDGE_TEXT[r.type].format(r.target if r.type == "GOVERNED_BY" else r.source)
            for r in graph.relationships
            if r.type in EDGE_TEXT
        }
        load_contract(driver, graph, texts)
        driver.execute_query("MATCH (c:Contract {doc_id: $d}) SET c.test_prefix = $p", d=doc_id, p=prefix)
    return ids
