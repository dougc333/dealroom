"""Tests for the load command's preparation steps (phase 3, Task 4).

Before anything is written to Neo4j: every contract must exist in OpenArch
(its id replaces the placeholder doc_id), names are normalized, and AMENDS
edges are built with OpenArch ids on both ends. A fake OpenArch client stands
in for the real one, so these tests need no server.
"""

import pytest
from paths import VITAMIN_FIXTURE as FIXTURE

from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.graph.load import LoadError, amends_relationships, load_plan, prepare, resolve_doc_ids
from contract_graphrag.openarch.constants import ROOT_ID

VITAMIN = "VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT"
BASE = "FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT"
FIRST = BASE + "_AMENDMENT"


class FakeOpenArch:
    """find_child over a fixed tree: root -> "contracts" -> documents by name."""

    def __init__(self, documents: dict[str, str]):
        self.documents = documents  # document name -> id
        self.calls = []

    def find_child(self, parent_id: str, name: str) -> str | None:
        self.calls.append(name)
        if parent_id == ROOT_ID:
            return "folder-1" if name == "contracts" else None
        return self.documents.get(name)


def test_missing_document_is_named_before_any_write():
    oa = FakeOpenArch({f"{VITAMIN}.pdf": "oa-vitamin"})
    pdf_names = {VITAMIN: f"{VITAMIN}.pdf", BASE: f"{BASE}.PDF", FIRST: f"{FIRST}.PDF"}
    with pytest.raises(LoadError) as error:
        resolve_doc_ids(oa, pdf_names)
    # Every missing contract is named at once, not only the first one.
    assert BASE in str(error.value) and FIRST in str(error.value)


def test_upper_case_pdf_extension_is_found():
    # CUAD mixes ".pdf" and ".PDF": the real file name is what OpenArch knows.
    oa = FakeOpenArch({f"{BASE}.PDF": "oa-base"})
    assert resolve_doc_ids(oa, {BASE: f"{BASE}.PDF"}) == {BASE: "oa-base"}


def test_doc_id_is_swapped_in_nodes_and_edges():
    graph = ContractGraph.model_validate_json(FIXTURE.read_text())
    (out,) = prepare({VITAMIN: graph}, {VITAMIN: "oa-vitamin"})

    assert [c.doc_id for c in out.contracts] == ["oa-vitamin"]
    ends = {r.source for r in out.relationships} | {r.target for r in out.relationships}
    assert VITAMIN not in ends and "oa-vitamin" in ends
    assert out.counts() == graph.counts()


def test_amends_relationships_use_openarch_ids():
    rels = amends_relationships(
        [VITAMIN, BASE, FIRST],
        {VITAMIN: "oa-v", BASE: "oa-base", FIRST: "oa-first"},
        {FIRST: "chunk-0-of-first"},
    )
    assert [(r.type, r.source, r.target, r.chunk_id) for r in rels] == [
        ("AMENDS", "oa-first", "oa-base", "chunk-0-of-first")
    ]


def _small(key: str, party: str) -> ContractGraph:
    """One contract signed by one party."""
    return ContractGraph.model_validate(
        {
            "contracts": [{"doc_id": key, "title": key}],
            "parties": [{"name": party}],
            "relationships": [{"type": "PARTY_TO", "source": party, "target": key, "chunk_id": "c0", "role": "Party"}],
        }
    )


ALL = {
    VITAMIN: _small(VITAMIN, "Excite, Inc."),
    BASE: _small(BASE, "Excite, Inc."),
    FIRST: _small(FIRST, "EXCITE INC"),
}
IDS = {VITAMIN: "oa-v", BASE: "oa-base", FIRST: "oa-first"}
FIRST_CHUNKS = {key: f"{key}-c0" for key in ALL}


def test_full_load_writes_every_contract_and_amends():
    graphs, amends = load_plan(ALL, IDS, FIRST_CHUNKS)
    assert list(graphs) == [VITAMIN, BASE, FIRST]
    assert [(r.source, r.target) for r in amends] == [("oa-first", "oa-base")]


def test_only_keeps_the_names_of_the_full_load():
    # Review finding 1: normalizing only the chosen contracts picked another
    # spelling ("EXCITE INC"), and Neo4j got a second Excite node.
    graphs, _ = load_plan(ALL, IDS, FIRST_CHUNKS, only="_AMENDMENT")
    assert list(graphs) == [FIRST]
    assert [p.name for p in graphs[FIRST].parties] == ["Excite, Inc."]
    assert graphs[FIRST].contracts[0].doc_id == "oa-first"


def test_only_the_amendment_keeps_its_amends_edge():
    # Review finding 2: reloading the amendment clears its outgoing edges, so
    # its AMENDS edge must be written again even if the base is not reloaded.
    _, amends = load_plan(ALL, IDS, FIRST_CHUNKS, only="_AMENDMENT")
    assert [(r.source, r.target) for r in amends] == [("oa-first", "oa-base")]


def test_only_a_contract_without_amendments_writes_no_amends():
    _, amends = load_plan(ALL, IDS, FIRST_CHUNKS, only="VITAMIN")
    assert amends == []


def test_only_that_matches_nothing_is_an_error():
    with pytest.raises(LoadError, match="NOTHING"):
        load_plan(ALL, IDS, FIRST_CHUNKS, only="NOTHING")
