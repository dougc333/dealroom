"""Tests for the graph schema models (spec section 4).

The schema is the gate between the LLM and the graph: anything outside the
node labels, relationship types and allowed triples of spec 4.4 must be
rejected with a ValidationError before it can reach Neo4j.
"""

import pytest
from pydantic import ValidationError

from contract_graphrag.graph_model.schema import (
    CLAUSE_CATEGORIES,
    ClauseNode,
    ContractGraph,
    ContractNode,
    JurisdictionNode,
    PartyNode,
    Relationship,
)

# Keys used by the small graph below. A relationship points to nodes by key:
# Contract.doc_id, Party.name, Clause.clause_id, Jurisdiction.name.
DOC = "vitaminshoppe"
EXCITE = "Excite, Inc."
VS = "Vitamin Shoppe Industries Inc."
CLAUSE = "clause-anti-assignment"
LAW = "California"


def small_graph_parts() -> dict:
    """A Vitamin-Shoppe-shaped graph: 1 contract, 2 parties, 1 clause,
    1 jurisdiction, and one relationship of each kind the contract uses."""
    return {
        "contracts": [ContractNode(doc_id=DOC, title="Sponsorship Agreement")],
        "parties": [
            PartyNode(name=EXCITE, aliases=["Excite"]),
            PartyNode(name=VS, aliases=["Client"]),
        ],
        "clauses": [
            ClauseNode(
                clause_id=CLAUSE,
                category="Anti-Assignment",
                text="Neither party may assign this Agreement",
                chunk_id="c15",
            )
        ],
        "jurisdictions": [JurisdictionNode(name=LAW)],
        "relationships": [
            Relationship(type="PARTY_TO", source=EXCITE, target=DOC, chunk_id="c0", role="Excite"),
            Relationship(type="PARTY_TO", source=VS, target=DOC, chunk_id="c0", role="Client"),
            Relationship(type="HAS_CLAUSE", source=DOC, target=CLAUSE, chunk_id="c15"),
            Relationship(type="BINDS", source=CLAUSE, target=EXCITE, chunk_id="c15"),
            Relationship(type="BENEFITS", source=CLAUSE, target=VS, chunk_id="c15"),
            Relationship(type="GOVERNED_BY", source=DOC, target=LAW, chunk_id="c16"),
        ],
    }


def test_valid_graph_is_accepted():
    graph = ContractGraph(**small_graph_parts())
    assert graph.counts() == {
        "Contract": 1,
        "Party": 2,
        "Clause": 1,
        "Jurisdiction": 1,
        "PARTY_TO": 2,
        "HAS_CLAUSE": 1,
        "BINDS": 1,
        "BENEFITS": 1,
        "GOVERNED_BY": 1,
        "AMENDS": 0,
    }


def test_unknown_relationship_type_is_rejected():
    with pytest.raises(ValidationError):
        # A wrong value on purpose: the type checker objects, pydantic must too.
        Relationship(type="SIGNED", source=EXCITE, target=DOC, chunk_id="c0")  # ty: ignore[invalid-argument-type]


def test_triple_outside_schema_is_rejected():
    # "Excite is governed by the contract": GOVERNED_BY only goes Contract -> Jurisdiction.
    parts = small_graph_parts()
    parts["relationships"].append(Relationship(type="GOVERNED_BY", source=EXCITE, target=DOC, chunk_id="c16"))
    with pytest.raises(ValidationError, match="Party -GOVERNED_BY-> Contract"):
        ContractGraph(**parts)


def test_unknown_clause_category_is_rejected():
    with pytest.raises(ValidationError):
        ClauseNode(clause_id="x", category="Free Pizza", text="...", chunk_id="c1")  # ty: ignore[invalid-argument-type]


def test_relationship_to_missing_node_is_rejected():
    parts = small_graph_parts()
    parts["relationships"].append(Relationship(type="BINDS", source=CLAUSE, target="Nobody Corp.", chunk_id="c15"))
    with pytest.raises(ValidationError, match=r"Nobody Corp\."):
        ContractGraph(**parts)


def test_extra_property_is_rejected():
    with pytest.raises(ValidationError):
        PartyNode(name=EXCITE, aliases=[], ceo="George Bell")  # ty: ignore[unknown-argument]


def test_party_to_requires_role():
    with pytest.raises(ValidationError, match="role"):
        Relationship(type="PARTY_TO", source=EXCITE, target=DOC, chunk_id="c0")


def test_role_only_on_party_to():
    with pytest.raises(ValidationError, match="role"):
        Relationship(type="BINDS", source=CLAUSE, target=EXCITE, chunk_id="c15", role="Client")


def test_repeated_relationship_is_rejected():
    parts = small_graph_parts()
    parts["relationships"].append(parts["relationships"][3])  # the BINDS edge again
    with pytest.raises(ValidationError, match="repeated"):
        ContractGraph(**parts)


def test_there_are_33_categories():
    assert len(CLAUSE_CATEGORIES) == 33
    assert len(set(CLAUSE_CATEGORIES)) == 33
    assert CLAUSE_CATEGORIES[0] == "Most Favored Nation"
    assert CLAUSE_CATEGORIES[-1] == "Third Party Beneficiary"
