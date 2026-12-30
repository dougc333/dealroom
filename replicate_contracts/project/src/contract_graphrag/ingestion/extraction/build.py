"""Merge one contract's chunk facts into a checked graph.

What: take the header (pass 1) and the facts of every chunk (pass 2), keep
only the facts that pass three checks, translate party mentions into the
parties of the header, and build the nodes and relationships of a
ContractGraph (schema.py), which validates the result.

The three checks, in order:
1. Format: the LLM's answer already fits facts.py (structured output).
2. Quote: the fact's quote is written in its own chunk (verify.py).
3. Value: the extracted value is named inside its own quote, so a real
   sentence cannot prove a different fact ("governed by ... the State of
   Texas" as proof of California). Party mentions count by name, alias or a
   mutual phrase ("either party"); this check ignores case, because many
   clauses are written in capitals ("EITHER PARTY", "CLIENT"), and matches
   whole words only ("Kansas" is not in "Arkansas").
A clause, jurisdiction or term quote also needs a few words: a one-word
quote ("Client") is in the chunk and names its value, yet proves nothing.
The same idea for the other facts: the header's quote must name the title;
a jurisdiction quote must speak of law ("a Delaware corporation" names a
state, not the governing law); a term value (renewal, notice days, year of
expiration) not shown by the term's quote is dropped, the term itself kept.

Why one Clause per category: spec 4.6 counts clauses by category; when a
category appears in several chunks, the first verified quote is kept as the
clause text and the BINDS/BENEFITS edges are the union of all of them.
"""

import re
from dataclasses import dataclass, field

from contract_graphrag.graph_model.quotes import quote_in_chunk
from contract_graphrag.graph_model.schema import (
    ClauseNode,
    ContractGraph,
    ContractNode,
    JurisdictionNode,
    PartyNode,
    Relationship,
    RelationshipType,
    clause_id,
)
from contract_graphrag.ingestion.extraction.facts import ChunkFacts, ClauseFact, ContractHeader, PartyFact, TermFact

# Phrases that name both parties of a mutual clause. "the parties" is left
# out: in "the parties' customers" it names no one (review finding 2).
MUTUAL_PHRASES = ("each party", "either party", "neither party", "both parties")

# The fewest words a clause, jurisdiction or term quote may have.
MIN_QUOTE_WORDS = 4

# A governing-law quote speaks of law: "laws of", "governed by".
_LAW_WORDS = re.compile(r"\b(laws?|govern\w*)\b")


@dataclass
class BuildReport:
    kept: int = 0  # facts that passed every check
    discarded_quotes: list[str] = field(default_factory=list)  # quote not in its chunk
    unknown_parties: list[str] = field(default_factory=list)  # mention not in the header
    value_mismatches: list[str] = field(default_factory=list)  # value not in its quote
    weak_quotes: list[str] = field(default_factory=list)  # kept, but its quote does not name it


def _plain(text: str) -> str:
    """Lower case, markdown bold/italic stars removed, whitespace collapsed:
    the form used by the value check. The stars come from the PDF-to-markdown
    step and can fall inside a name ("INVESTMENT **MANAGEMENT", phase 6)."""
    return re.sub(r"\s+", " ", text.replace("*", "")).strip().lower()


def _names_in_quote(quote: str, names: list[str] | tuple[str, ...]) -> bool:
    """True if any of the names is written inside the quote as whole words
    (case ignored): no letter or digit may touch it on either side."""
    plain = _plain(quote)
    return any(re.search(rf"(?<!\w){re.escape(_plain(name))}(?!\w)", plain) for name in names if name.strip())


# The preamble (title, date, parties) is read from the first chunks joined
# until they hold this many characters. Usually chunk 0 alone; some CUAD
# contracts start with a heading-only chunk ("# EXHIBIT 10.1") and their
# parties are in the next one (phase 3, Task 5b).
PREAMBLE_MIN_CHARS = 300


def preamble(chunks: list[dict], min_chars: int = PREAMBLE_MIN_CHARS) -> list[dict]:
    """The first chunks, in order, until their texts add up to min_chars."""
    taken, size = [], 0
    for chunk in chunks:
        taken.append(chunk)
        size += len(chunk["text"])
        if size >= min_chars:
            break
    return taken


def _chunk_with(quote: str, chunks: list[dict]) -> dict | None:
    """The first of the chunks whose text holds the quote, or None."""
    return next((c for c in chunks if quote_in_chunk(quote, c["text"])), None)


def _too_short(quote: str) -> bool:
    return len(quote.split()) < MIN_QUOTE_WORDS


class _Merger:
    """Holds the state of one contract while its facts are merged."""

    def __init__(self, contract_key: str, header: ContractHeader):
        self.key = contract_key
        self.header = header
        self.report = BuildReport()
        self.parties: list[PartyFact] = []
        self.party_chunk: dict[str, str] = {}  # party name -> chunk id of its quote
        self.lookup: dict[str, PartyFact] = {}  # plain name or alias -> party
        self.ambiguous: set[str] = set()  # plain names that two parties share
        self.jurisdiction: tuple[str, str] | None = None  # (name, chunk id)
        self.term = None  # (TermFact, chunk id)
        self.clauses: dict[str, ClauseNode] = {}  # category -> node
        self.clause_edges: dict[tuple[RelationshipType, str, str], str] = {}  # (type, category, party) -> chunk id

    def check_header(self, pre: list[dict]) -> None:
        """The title has no other proof than the header's quote. A failure is
        reported only: the contract keeps its title, since it needs one."""
        quote = self.header.quote
        if _chunk_with(quote, pre) is None:
            self.report.discarded_quotes.append(f"header: quote not in the preamble ({pre[0]['id']}...)")
        elif not _names_in_quote(quote, [self.header.title]):
            self.report.value_mismatches.append(f"header: title {self.header.title!r} not in its quote")
        else:
            self.report.kept += 1

    def add_parties(self, pre: list[dict]) -> None:
        for party in self.header.parties:
            # Two header problems that would make ContractGraph reject the
            # whole contract: a party listed twice, a party with no role.
            if any(kept.name == party.name for kept in self.parties):
                self.report.value_mismatches.append(f"party {party.name}: listed twice in the header, first kept")
                continue
            if not party.role.strip():
                self.report.value_mismatches.append(f"party {party.name}: no role")
                continue
            found = _chunk_with(party.quote, pre)
            if found is None:
                self.report.discarded_quotes.append(
                    f"party {party.name}: quote not in the preamble ({pre[0]['id']}...)"
                )
                continue
            # The name is usually in the party's own quote. Some contracts define
            # the party by reference ("the company set forth below") and write
            # the name in a table after it: the whole preamble is accepted then.
            # A name written nowhere in the preamble is still an invention.
            preamble_text = " ".join(chunk["text"] for chunk in pre)
            if not _names_in_quote(party.quote, [party.name]):
                if not _names_in_quote(preamble_text, [party.name]):
                    self.report.value_mismatches.append(f"party {party.name}: name not in its quote or the preamble")
                    continue
                # Kept, but its PARTY_TO evidence does not name it: said in
                # the report, not counted as dropped (review finding 7).
                self.report.weak_quotes.append(f"party {party.name}: name not in its quote, only in the preamble")
            self.parties.append(party)
            self.party_chunk[party.name] = found["id"]
            for name in [party.name, party.role, *party.aliases]:
                key = _plain(name)
                if key in self.lookup and self.lookup[key].name != party.name:
                    self.ambiguous.add(key)  # neither party may claim it
                self.lookup[key] = party
            self.report.kept += 1
        for key in self.ambiguous:
            self.lookup.pop(key, None)

    def add_chunk(self, chunk: dict, facts: ChunkFacts) -> None:
        text, cid = chunk["text"], chunk["id"]

        law = facts.jurisdiction
        if law is not None and self.jurisdiction is not None:
            if law.name != self.jurisdiction[0]:
                self.report.value_mismatches.append(
                    f"jurisdiction {law.name} ({cid}) ignored: {self.jurisdiction[0]} came first"
                )
        elif law is not None:
            if not quote_in_chunk(law.quote, text):
                self.report.discarded_quotes.append(f"jurisdiction {law.name}: quote not in chunk {cid}")
            elif _too_short(law.quote):
                self.report.discarded_quotes.append(f"jurisdiction {law.name}: quote too short ({cid})")
            elif not _names_in_quote(law.quote, [law.name]):
                self.report.value_mismatches.append(f"jurisdiction {law.name}: not named in its quote ({cid})")
            elif not _LAW_WORDS.search(_plain(law.quote)):
                self.report.value_mismatches.append(f"jurisdiction {law.name}: its quote is not about law ({cid})")
            else:
                self.jurisdiction = (law.name, cid)
                self.report.kept += 1

        term = facts.term
        if term is not None and self.term is None:
            if _too_short(term.quote):
                self.report.discarded_quotes.append(f"term: quote too short ({cid})")
            elif not quote_in_chunk(term.quote, text):
                self.report.discarded_quotes.append(f"term: quote not in chunk {cid}")
            elif not quote_in_chunk(term.term_text, text):
                self.report.discarded_quotes.append(f"term: term_text not in chunk {cid}")
            else:
                self.term = (self._proven_term(term, cid), cid)
                self.report.kept += 1

        for clause in facts.clauses:
            self._add_clause(clause, text, cid)

    def _proven_term(self, term: TermFact, cid: str) -> TermFact:
        """The term with every value its quotes do not show set to None."""
        proof = f"{term.quote} {term.term_text}"
        unproven = {}
        if term.auto_renew is not None and "renew" not in _plain(proof):
            unproven["auto_renew"] = "no word about renewal"
        if term.notice_period_days is not None and not _names_in_quote(proof, [str(term.notice_period_days)]):
            unproven["notice_period_days"] = f"{term.notice_period_days} not in the quote"
        if term.expiration_date is not None and not _names_in_quote(proof, [str(term.expiration_date.year)]):
            unproven["expiration_date"] = f"year {term.expiration_date.year} not in the quote"
        for name, why in unproven.items():
            self.report.value_mismatches.append(f"term {name} dropped: {why} ({cid})")
        return term.model_copy(update=dict.fromkeys(unproven))

    def _add_clause(self, clause: ClauseFact, text: str, cid: str) -> None:
        if not quote_in_chunk(clause.quote, text):
            self.report.discarded_quotes.append(f"clause {clause.category}: quote not in chunk {cid}")
            return
        if _too_short(clause.quote):
            self.report.discarded_quotes.append(f"clause {clause.category}: quote too short ({cid})")
            return
        self.report.kept += 1
        if clause.category not in self.clauses:
            self.clauses[clause.category] = ClauseNode(
                clause_id=clause_id(self.key, clause.category),
                category=clause.category,
                text=clause.quote,
                chunk_id=cid,
            )
        mutual = _names_in_quote(clause.quote, MUTUAL_PHRASES)
        edge_types: tuple[tuple[RelationshipType, list[str]], ...] = (
            ("BINDS", clause.binds),
            ("BENEFITS", clause.benefits),
        )
        for rel_type, mentions in edge_types:
            for mention in mentions:
                if _plain(mention) in self.ambiguous:
                    self.report.unknown_parties.append(f"{mention} (names more than one party)")
                    continue
                party = self.lookup.get(_plain(mention))
                if party is None:
                    self.report.unknown_parties.append(mention)
                    continue
                if not mutual and not _names_in_quote(clause.quote, [party.name, party.role, *party.aliases]):
                    self.report.value_mismatches.append(
                        f"{rel_type} {clause.category} -> {party.name}: party not named in the quote ({cid})"
                    )
                    continue
                # setdefault: the first chunk that proves an edge is its source.
                self.clause_edges.setdefault((rel_type, clause.category, party.name), cid)

    def graph(self) -> ContractGraph:
        term, _ = self.term if self.term else (None, None)
        contract = ContractNode(
            doc_id=self.key,
            title=self.header.title,
            contract_type=self.header.contract_type,
            agreement_date=self.header.agreement_date,
            effective_date=self.header.effective_date,
            expiration_date=term.expiration_date if term else None,
            term_text=term.term_text if term else None,
            auto_renew=term.auto_renew if term else None,
            notice_period_days=term.notice_period_days if term else None,
        )
        rels = [
            Relationship(
                type="PARTY_TO", source=p.name, target=self.key, chunk_id=self.party_chunk[p.name], role=p.role
            )
            for p in self.parties
        ]
        jurisdictions = []
        if self.jurisdiction:
            name, cid = self.jurisdiction
            jurisdictions.append(JurisdictionNode(name=name))
            rels.append(Relationship(type="GOVERNED_BY", source=self.key, target=name, chunk_id=cid))
        for node in self.clauses.values():
            rels.append(Relationship(type="HAS_CLAUSE", source=self.key, target=node.clause_id, chunk_id=node.chunk_id))
        for (rel_type, category, party), cid in self.clause_edges.items():
            rels.append(
                Relationship(type=rel_type, source=self.clauses[category].clause_id, target=party, chunk_id=cid)
            )
        return ContractGraph(  # schema.py checks every node, edge and triple here
            contracts=[contract],
            parties=[PartyNode(name=p.name, aliases=p.aliases) for p in self.parties],
            clauses=list(self.clauses.values()),
            jurisdictions=jurisdictions,
            relationships=rels,
        )


def build_contract_graph(
    contract_key: str,
    chunks: list[dict],
    header: ContractHeader,
    facts: dict[str, ChunkFacts],
) -> tuple[ContractGraph, BuildReport]:
    """The checked graph of one contract and a report of what was dropped.

    `chunks` in contract order (the header was read from preamble(chunks));
    `facts` maps each chunk id to what pass 2 returned for it.
    """
    merger = _Merger(contract_key, header)
    pre = preamble(chunks)
    merger.check_header(pre)
    merger.add_parties(pre)
    for chunk in chunks:
        if chunk["id"] in facts:
            merger.add_chunk(chunk, facts[chunk["id"]])
    return merger.graph(), merger.report
