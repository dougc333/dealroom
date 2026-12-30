"""Load the saved contract graphs into Neo4j (phase 3).

Run: uv run python -m contract_graphrag.ingestion.graph.load [--only TEXT] [--reset]

What: read every contract graph (data/interim/facts_checked: extracted in
phase 2, clauses checked in Task 6b), give party and jurisdiction names one
spelling across contracts, replace each contract's
placeholder doc_id (its file name) with its OpenArch document id, write the
contracts to Neo4j (each law and party edge with the sentence that names it),
then the AMENDS edges between them, and print the counts.

Why: the agent filters chunk searches by the OpenArch id (spec 4.2), so the
graph must use the same id. All ids are looked up first: if one contract is
missing in OpenArch, nothing is written, rather than a half-loaded graph.
"""

import argparse
import sys

from neo4j import GraphDatabase

from contract_graphrag.graph_model.normalize import normalize_graphs
from contract_graphrag.graph_model.schema import ContractGraph, Relationship
from contract_graphrag.http_client import open_http_client
from contract_graphrag.ingestion.extraction.clause_check import CHECKED_DIR, stale_checks
from contract_graphrag.ingestion.extraction.extract import CHUNKS_DIR, load_chunks
from contract_graphrag.ingestion.graph.amends import amendment_links
from contract_graphrag.ingestion.graph.evidence import edge_texts
from contract_graphrag.ingestion.graph.neo4j_load import (
    create_constraints,
    graph_counts,
    load_amends,
    load_contract,
    reset_graph,
)
from contract_graphrag.ingestion.ingest import CONTRACTS_FOLDER, CUAD_DIR
from contract_graphrag.ingestion.subset import select_subset
from contract_graphrag.neo4j_db.config import get_neo4j_settings
from contract_graphrag.openarch.client import OpenArchClient, document_name
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.constants import ROOT_ID


class LoadError(RuntimeError):
    """The load cannot start: something it needs is missing."""


def resolve_doc_ids(oa, pdf_names: dict[str, str]) -> dict[str, str]:
    """contract_key -> OpenArch document id, for every contract given.

    pdf_names maps contract_key to the real PDF file name: phase 1 named each
    document after it (shortened by document_name), and CUAD mixes ".pdf" and
    ".PDF", so the name cannot be rebuilt from the key.
    """
    folder_id = oa.find_child(ROOT_ID, CONTRACTS_FOLDER)
    if folder_id is None:
        raise LoadError(f"OpenArch has no {CONTRACTS_FOLDER!r} folder: run the phase 1 ingestion first")
    found = {key: oa.find_child(folder_id, document_name(name)) for key, name in pdf_names.items()}
    # Report every missing contract at once, not only the first one.
    missing = sorted(key for key, doc_id in found.items() if doc_id is None)
    if missing:
        raise LoadError("not in OpenArch (run the phase 1 ingestion for them): " + "; ".join(missing))
    return found


def _with_doc_id(graph: ContractGraph, old: str, new: str) -> ContractGraph:
    """The same graph with one contract's doc_id replaced, in nodes and edges."""
    data = graph.model_dump()
    for contract in data["contracts"]:
        if contract["doc_id"] == old:
            contract["doc_id"] = new
    for rel in data["relationships"]:
        rel["source"] = new if rel["source"] == old else rel["source"]
        rel["target"] = new if rel["target"] == old else rel["target"]
    return ContractGraph.model_validate(data)  # checked again against the schema


def prepare(graphs: dict[str, ContractGraph], doc_ids: dict[str, str]) -> list[ContractGraph]:
    """Normalized graphs, each with its OpenArch doc_id, ready for load_contract."""
    normalized = normalize_graphs(graphs)
    return [_with_doc_id(graph, key, doc_ids[key]) for key, graph in normalized.items()]


def amends_relationships(
    contract_keys: list[str], doc_ids: dict[str, str], first_chunk_ids: dict[str, str]
) -> list[Relationship]:
    """One AMENDS edge per amendment found by file name, with OpenArch ids.

    Its provenance (chunk_id) is the amendment's first chunk, where an
    amendment names the agreement it changes.
    """
    return [
        Relationship(type="AMENDS", source=doc_ids[newer], target=doc_ids[base], chunk_id=first_chunk_ids[newer])
        for newer, base in amendment_links(contract_keys)
    ]


def load_plan(
    graphs: dict[str, ContractGraph],
    doc_ids: dict[str, str],
    first_chunk_ids: dict[str, str],
    only: str | None = None,
) -> tuple[dict[str, ContractGraph], list[Relationship]]:
    """(the prepared graphs to write, by contract key; the AMENDS edges to write).

    Names are always normalized over every contract, so loading a few with
    --only gives them the same spellings as a full load: otherwise one
    company could become a second node. AMENDS edges are found among every
    contract too, and written when their amendment is written: loading a
    contract clears the edges leaving it, AMENDS included.
    """
    keys = list(graphs)
    chosen = [key for key in keys if only is None or only.upper() in key.upper()]
    if not chosen:
        raise LoadError(f"no contract graph matches {only!r}")
    prepared = dict(zip(keys, prepare(graphs, doc_ids), strict=True))
    written = {doc_ids[key] for key in chosen}
    amends = [r for r in amends_relationships(keys, doc_ids, first_chunk_ids) if r.source in written]
    return {key: prepared[key] for key in chosen}, amends


def main() -> None:
    args = argparse.ArgumentParser(description="Load the saved contract graphs into Neo4j.")
    args.add_argument("--only", help="load only contracts whose file name contains this text")
    args.add_argument("--reset", action="store_true", help="delete everything in Neo4j first")
    opts = args.parse_args()

    # 1. Every checked graph (one JSON per contract), even with --only: names
    #    are made to match across all of them (see load_plan).
    stale = stale_checks()
    if stale:
        raise SystemExit(
            "Nothing loaded: these checked graphs do not match the extraction, "
            "run clause_check again: " + "; ".join(stale)
        )
    paths = sorted(CHECKED_DIR.glob("*.json"))
    if not paths:
        raise SystemExit(f"No checked contract graphs in {CHECKED_DIR}")
    graphs = {p.stem: ContractGraph.model_validate_json(p.read_text(encoding="utf-8")) for p in paths}

    # 2. OpenArch ids for all of them before writing anything.
    pdf_names = {p.stem: p.name for p in select_subset(CUAD_DIR) if p.stem in graphs}
    first_chunks = {key: load_chunks(CHUNKS_DIR / f"{key}.json")[0]["id"] for key in graphs}
    try:
        with open_http_client() as http:
            doc_ids = resolve_doc_ids(OpenArchClient.from_settings(get_openarch_settings(), http), pdf_names)
        # 3. Names normalized and ids swapped; the contracts and AMENDS edges to write.
        prepared, amends = load_plan(graphs, doc_ids, first_chunks, only=opts.only)
    except LoadError as error:
        raise SystemExit(f"Nothing loaded: {error}") from error

    # 4. Neo4j: constraints, every contract, then the edges between them.
    neo4j = get_neo4j_settings()
    auth = (neo4j.neo4j_user, neo4j.neo4j_password.get_secret_value())
    with GraphDatabase.driver(neo4j.neo4j_uri, auth=auth) as driver:
        if opts.reset:
            reset_graph(driver)
        create_constraints(driver)
        with_text = edges = 0
        for key, graph in prepared.items():
            # Each law and party edge keeps the sentence of its chunk that names it.
            chunks = {c["id"]: c["text"] for c in load_chunks(CHUNKS_DIR / f"{key}.json")}
            texts = edge_texts(graph, chunks)
            with_text += len(texts)
            edges += sum(r.type in ("PARTY_TO", "GOVERNED_BY") for r in graph.relationships)
            load_contract(driver, graph, texts)
            print(f"loaded {key}")
        load_amends(driver, amends)
        counts = graph_counts(driver)

    print(f"\n{len(prepared)} contracts, {len(amends)} AMENDS edges. Neo4j now holds:")
    print("  " + ", ".join(f"{name} {n}" for name, n in counts.items()))
    print(f"  {with_text} of {edges} law and party edges hold the sentence that names them")
    sys.exit(0)


if __name__ == "__main__":
    main()
