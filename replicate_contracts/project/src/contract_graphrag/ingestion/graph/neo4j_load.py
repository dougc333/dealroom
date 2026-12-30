"""Load contract graphs into Neo4j.

What: uniqueness constraints on the four node keys (spec 4.2), then each
contract graph written with MERGE: a node or edge is created only if it is
not there yet, so loading the same contract twice changes nothing.

Why: phase 2 keeps one graph per contract in JSON files; the agent needs them
in one database it can traverse. Before writing a contract, its old clauses
and edges are deleted, so a new extraction with fewer clauses does not leave
stale ones behind. Parties and jurisdictions are shared by many contracts and
are never deleted here.

All Cypher text below is fixed, built once from the schema constants. Data
only travels as the $rows parameter; a relationship type cannot be a Cypher
parameter, so there is one query per type instead of pasting data in.
"""

from collections import defaultdict
from typing import LiteralString, cast, get_args

from neo4j import Driver, ManagedTransaction

from contract_graphrag.graph_model.schema import ALLOWED_TRIPLES, ContractGraph, Relationship, RelationshipType

# The unique key of each node label (spec 4.2).
NODE_KEYS = {"Contract": "doc_id", "Party": "name", "Clause": "clause_id", "Jurisdiction": "name"}

# The queries below are built only from the constants in this file (never
# from data); the data goes in as $parameters. cast tells the Neo4j driver so.
CONSTRAINTS: list[LiteralString] = [
    cast(
        LiteralString, f"CREATE CONSTRAINT {label.lower()}_key IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE"
    )
    for label, key in NODE_KEYS.items()
]

# One MERGE per label: find or create the node by its key, then copy every
# property from the row (SET += overwrites old values with the new ones).
NODE_QUERIES: dict[str, LiteralString] = {
    label: cast(LiteralString, f"UNWIND $rows AS row MERGE (n:{label} {{{key}: row.{key}}}) SET n += row")
    for label, key in NODE_KEYS.items()
}

# Each relationship type has exactly one allowed (source, target) pair of
# labels (spec 4.4), so its query knows which labels to MATCH.
_ENDPOINTS = {rel: (src, dst) for src, rel, dst in ALLOWED_TRIPLES}
REL_QUERIES: dict[str, LiteralString] = {
    rel: cast(
        LiteralString,
        f"UNWIND $rows AS row "
        f"MATCH (a:{src} {{{NODE_KEYS[src]}: row.source}}) "
        f"MATCH (b:{dst} {{{NODE_KEYS[dst]}: row.target}}) "
        f"MERGE (a)-[r:{rel}]->(b) SET r.chunk_id = row.chunk_id, r.role = row.role, r.text = row.text",
    )
    for rel, (src, dst) in _ENDPOINTS.items()
}

# Before a contract is written again: drop its clauses (and their edges), the
# edges leaving it, and the PARTY_TO edges arriving at it. AMENDS edges that
# arrive from other contracts belong to those contracts and stay.
_CLEAR_CONTRACT = """
UNWIND $doc_ids AS doc_id
MATCH (c:Contract {doc_id: doc_id})
OPTIONAL MATCH (c)-[:HAS_CLAUSE]->(k:Clause)
DETACH DELETE k
WITH DISTINCT c
OPTIONAL MATCH (c)-[out]->()
DELETE out
WITH DISTINCT c
OPTIONAL MATCH (:Party)-[p:PARTY_TO]->(c)
DELETE p
"""


def graph_to_rows(graph: ContractGraph, texts: dict[tuple[str, str, str], str] | None = None) -> dict[str, list[dict]]:
    """Plain rows per node label and per relationship type, for UNWIND $rows.

    texts gives some edges the sentence that proves them, by (type, source,
    target) (graph.evidence); every other edge gets text None.

    mode="json" turns dates into ISO text ("1998-09-23"), a type the driver
    can send; every key of counts() is present, empty lists included.
    """
    rows: dict[str, list[dict]] = {key: [] for key in graph.counts()}
    nodes = {
        "Contract": graph.contracts,
        "Party": graph.parties,
        "Clause": graph.clauses,
        "Jurisdiction": graph.jurisdictions,
    }
    for label, items in nodes.items():
        rows[label] = [item.model_dump(mode="json") for item in items]
    for rel in graph.relationships:
        rows[rel.type].append(
            {
                "source": rel.source,
                "target": rel.target,
                "chunk_id": rel.chunk_id,
                "role": rel.role,
                "text": (texts or {}).get((rel.type, rel.source, rel.target)),
            }
        )
    return rows


def create_constraints(driver: Driver) -> None:
    """Create the four uniqueness constraints; IF NOT EXISTS makes it safe to repeat."""
    for query in CONSTRAINTS:
        driver.execute_query(query)


def _write(tx: ManagedTransaction, graph: ContractGraph, texts: dict | None = None) -> None:
    """Clear the contract's old facts, then MERGE nodes before the edges that need them."""
    tx.run(_CLEAR_CONTRACT, doc_ids=[c.doc_id for c in graph.contracts])
    rows = graph_to_rows(graph, texts)
    for label, query in NODE_QUERIES.items():
        if rows[label]:
            tx.run(query, rows=rows[label])
    for rel, query in REL_QUERIES.items():
        if rows[rel]:
            tx.run(query, rows=rows[rel])


def load_contract(driver: Driver, graph: ContractGraph, texts: dict | None = None) -> None:
    """Write one contract graph in a single transaction: all of it or nothing."""
    with driver.session() as session:
        session.execute_write(_write, graph, texts)


def load_amends(driver: Driver, rels: list[Relationship]) -> None:
    """MERGE AMENDS edges between contracts that are already loaded.

    Kept apart from load_contract: putting the base contract inside the
    amendment's graph would make load_contract clear the base's clauses.
    """
    rows = [
        {"source": r.source, "target": r.target, "chunk_id": r.chunk_id, "role": None, "text": None}
        for r in rels
        if r.type == "AMENDS"
    ]
    if rows:
        driver.execute_query(REL_QUERIES["AMENDS"], rows=rows)


def reset_graph(driver: Driver) -> None:
    """Delete every node and edge, for a clean full reload (load --reset)."""
    driver.execute_query("MATCH (n) DETACH DELETE n")


def graph_counts(driver: Driver) -> dict[str, int]:
    """Nodes per label and relationships per type in Neo4j, with the same keys
    as ContractGraph.counts() (zeros included)."""
    counts: dict[str, int] = defaultdict(int)
    for record in driver.execute_query("MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) AS n").records:
        counts[record["l"]] = record["n"]
    for record in driver.execute_query("MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS n").records:
        counts[record["t"]] = record["n"]
    return {key: counts[key] for key in [*NODE_KEYS, *get_args(RelationshipType)]}
