"""Pydantic models for the knowledge graph schema (spec section 4).

What: one model per node label (Contract, Party, Clause, Jurisdiction), one
model for a relationship, and ContractGraph, which holds the facts of one
contract and checks them as a whole.

Why: the extraction LLM may only create what spec section 4 allows. These
models are the gate: a relationship type, triple, clause category or property
outside the schema raises a ValidationError here, before anything reaches
Neo4j. Neo4j itself does not enforce triples (spec 4.4).
"""

from collections import Counter
from datetime import date
from typing import Literal, get_args
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, model_validator

# The 33 CUAD clause categories, spelled as in master_clauses.csv (the columns
# from "Most Favored Nation" to "Third Party Beneficiary"). The other CUAD
# columns (names, dates, governing law) feed Contract, Party and Jurisdiction.
ClauseCategory = Literal[
    "Most Favored Nation",
    "Competitive Restriction Exception",
    "Non-Compete",
    "Exclusivity",
    "No-Solicit Of Customers",
    "No-Solicit Of Employees",
    "Non-Disparagement",
    "Termination For Convenience",
    "Rofr/Rofo/Rofn",
    "Change Of Control",
    "Anti-Assignment",
    "Revenue/Profit Sharing",
    "Price Restrictions",
    "Minimum Commitment",
    "Volume Restriction",
    "Ip Ownership Assignment",
    "Joint Ip Ownership",
    "License Grant",
    "Non-Transferable License",
    "Affiliate License-Licensor",
    "Affiliate License-Licensee",
    "Unlimited/All-You-Can-Eat-License",
    "Irrevocable Or Perpetual License",
    "Source Code Escrow",
    "Post-Termination Services",
    "Audit Rights",
    "Uncapped Liability",
    "Cap On Liability",
    "Liquidated Damages",
    "Warranty Duration",
    "Insurance",
    "Covenant Not To Sue",
    "Third Party Beneficiary",
]
CLAUSE_CATEGORIES: tuple[str, ...] = get_args(ClauseCategory)

RelationshipType = Literal["PARTY_TO", "HAS_CLAUSE", "BINDS", "BENEFITS", "GOVERNED_BY", "AMENDS"]

# Spec 4.4: the only (source label, relationship type, target label) triples.
ALLOWED_TRIPLES: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("Party", "PARTY_TO", "Contract"),
        ("Contract", "HAS_CLAUSE", "Clause"),
        ("Clause", "BINDS", "Party"),
        ("Clause", "BENEFITS", "Party"),
        ("Contract", "GOVERNED_BY", "Jurisdiction"),
        ("Contract", "AMENDS", "Contract"),
    }
)


CLAUSE_NAMESPACE = uuid5(NAMESPACE_URL, "contract-graphrag/clauses")


def clause_id(contract_key: str, category: str) -> str:
    """Stable id of the one Clause node per (contract, category).

    Same idea as the chunk ids of phase 1: a uuid5 of a readable key, so
    re-running the extraction gives the same id and the graph load can MERGE
    on it instead of creating a duplicate clause.
    """
    return str(uuid5(CLAUSE_NAMESPACE, f"{contract_key}:{category}"))


class _Strict(BaseModel):
    """Base for every model here: an unknown property is an error, not
    silently dropped (extra="forbid")."""

    model_config = ConfigDict(extra="forbid")


class ContractNode(_Strict):
    """One contract document. expiration_date stays None unless the text
    gives a calendar date; term_text then holds the term clause (spec 4.5 #11)."""

    doc_id: str
    title: str
    contract_type: str | None = None
    agreement_date: date | None = None
    effective_date: date | None = None
    expiration_date: date | None = None
    term_text: str | None = None
    auto_renew: bool | None = None
    notice_period_days: int | None = None


class PartyNode(_Strict):
    """A company or person that signs. aliases are the names the contract
    defines for it ("Client", "Excite"), valid only inside that contract."""

    name: str
    aliases: list[str] = []


class ClauseNode(_Strict):
    """One clause category found in one contract, with its verbatim quote and
    the chunk the quote comes from."""

    clause_id: str
    category: ClauseCategory
    text: str
    chunk_id: str


class JurisdictionNode(_Strict):
    """The law that governs a contract, e.g. "California"."""

    name: str


class Relationship(_Strict):
    """An edge between two nodes, given by their keys: Contract.doc_id,
    Party.name, Clause.clause_id or Jurisdiction.name. chunk_id is the chunk
    the fact was extracted from (provenance, spec 4.5 #9)."""

    type: RelationshipType
    source: str
    target: str
    chunk_id: str
    role: str | None = None

    @model_validator(mode="after")
    def _role_only_on_party_to(self) -> "Relationship":
        # The party's role belongs to the PARTY_TO edge (spec 4.5 #7): it is
        # required there and meaningless on any other edge.
        if self.type == "PARTY_TO" and not self.role:
            raise ValueError("a PARTY_TO relationship needs a role")
        if self.type != "PARTY_TO" and self.role is not None:
            raise ValueError(f"role is only allowed on PARTY_TO, not on {self.type}")
        return self


class ContractGraph(_Strict):
    """All nodes and relationships extracted from one contract.

    The check that a single relationship cannot do on its own runs here:
    whether its endpoints exist and whether their labels form an allowed
    triple.
    """

    contracts: list[ContractNode] = []
    parties: list[PartyNode] = []
    clauses: list[ClauseNode] = []
    jurisdictions: list[JurisdictionNode] = []
    relationships: list[Relationship] = []

    def _labels_by_key(self) -> dict[str, str]:
        """Map each node key to its label, e.g. "California" -> "Jurisdiction"."""
        labels: dict[str, str] = {}
        keyed = (
            [(n.doc_id, "Contract") for n in self.contracts]
            + [(n.name, "Party") for n in self.parties]
            + [(n.clause_id, "Clause") for n in self.clauses]
            + [(n.name, "Jurisdiction") for n in self.jurisdictions]
        )
        for key, label in keyed:
            # A key shared by two nodes would make an edge ambiguous.
            if key in labels:
                raise ValueError(f"node key {key!r} is used twice")
            labels[key] = label
        return labels

    @model_validator(mode="after")
    def _check_relationships(self) -> "ContractGraph":
        labels = self._labels_by_key()
        seen: set[tuple[str, str, str]] = set()
        for rel in self.relationships:
            for key in (rel.source, rel.target):
                if key not in labels:
                    raise ValueError(f"{rel.type} points to unknown node {key!r}")
            triple = (labels[rel.source], rel.type, labels[rel.target])
            if triple not in ALLOWED_TRIPLES:
                raise ValueError(f"triple not allowed by the schema: {triple[0]} -{triple[1]}-> {triple[2]}")
            edge = (rel.source, rel.type, rel.target)
            if edge in seen:
                raise ValueError(f"repeated relationship: {rel.source} -{rel.type}-> {rel.target}")
            seen.add(edge)
        return self

    def counts(self) -> dict[str, int]:
        """Number of nodes per label and relationships per type (zeros included),
        the shape used to check a contract against spec 4.6."""
        by_type = Counter(rel.type for rel in self.relationships)
        return {
            "Contract": len(self.contracts),
            "Party": len(self.parties),
            "Clause": len(self.clauses),
            "Jurisdiction": len(self.jurisdictions),
            **{t: by_type[t] for t in get_args(RelationshipType)},
        }
