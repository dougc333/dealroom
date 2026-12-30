"""Tests for turning one contract's chunk facts into a graph (Task 5).

The facts are written by hand, shaped like what the LLM returns (Task 4),
so the tests need no API. Each test checks one rule of the merge: quotes
must be in their chunk, values must be in their quote, aliases resolve to
parties, one clause per category, and every edge keeps its source chunk.
"""

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from contract_graphrag.graph_model.quotes import quote_in_chunk
from contract_graphrag.graph_model.schema import ContractGraph, clause_id
from contract_graphrag.ingestion.extraction.build import build_contract_graph, preamble
from contract_graphrag.ingestion.extraction.compare import compare_graphs
from contract_graphrag.ingestion.extraction.facts import (
    ChunkFacts,
    ClauseFact,
    ContractHeader,
    JurisdictionFact,
    PartyFact,
    TermFact,
)

KEY = "vitaminshoppe-test"
EXCITE = "Excite, Inc."
VS = "Vitamin Shoppe Industries Inc."

CHUNKS = [
    {
        "id": "c0",
        "text": 'SPONSORSHIP AGREEMENT entered into by and between Excite, Inc. ("Excite"),\n'
        'and Vitamin Shoppe Industries Inc. ("Client").',
    },
    {
        "id": "c1",
        "text": "Neither party may assign this Agreement without consent.\n"
        "This Agreement will be governed by the laws of the State of California.\n"
        "Client shall keep insurance at its own cost.",
    },
    {"id": "c2", "text": "Client grants to Excite a non-exclusive license to use the User Data."},
    {"id": "c3", "text": "Each party hereby grants to the other a license to use its trademarks."},
    {"id": "c4", "text": "This Agreement is governed by the laws of the State of Texas."},
]

HEADER = ContractHeader(
    title="Sponsorship Agreement",
    contract_type="Sponsorship",
    agreement_date=None,
    effective_date=None,
    parties=[
        PartyFact(name=EXCITE, role="Excite", aliases=["Excite"], quote='Excite, Inc. ("Excite")'),
        PartyFact(name=VS, role="Client", aliases=["Client"], quote='Vitamin Shoppe Industries Inc. ("Client")'),
    ],
    quote="SPONSORSHIP AGREEMENT",
)


def facts(clauses=(), jurisdiction=None) -> ChunkFacts:
    return ChunkFacts(clauses=list(clauses), jurisdiction=jurisdiction, term=None)


def clause(category, quote, binds=(), benefits=()) -> ClauseFact:
    return ClauseFact(category=category, quote=quote, binds=list(binds), benefits=list(benefits))


def build(by_chunk: dict):
    """Build with empty facts for every chunk not given."""
    all_facts = {c["id"]: by_chunk.get(c["id"], facts()) for c in CHUNKS}
    return build_contract_graph(KEY, CHUNKS, HEADER, all_facts)


def edges(graph, rel_type: str) -> set[tuple[str, str]]:
    """(source, target) pairs of one relationship type."""
    return {(r.source, r.target) for r in graph.relationships if r.type == rel_type}


ANTI = clause("Anti-Assignment", "Neither party may assign this Agreement", ["Excite", "Client"], ["Excite", "Client"])


def test_header_gives_contract_parties_and_party_to():
    graph, _report = build({})
    assert graph.contracts[0].doc_id == KEY
    assert {p.name for p in graph.parties} == {EXCITE, VS}
    roles = {r.source: r.role for r in graph.relationships if r.type == "PARTY_TO"}
    assert roles == {EXCITE: "Excite", VS: "Client"}


def test_party_named_only_by_mutual_phrase_is_kept():
    graph, report = build({"c1": facts([ANTI])})
    anti = clause_id(KEY, "Anti-Assignment")
    assert edges(graph, "BINDS") == {(anti, EXCITE), (anti, VS)}
    assert edges(graph, "BENEFITS") == {(anti, EXCITE), (anti, VS)}
    assert report.value_mismatches == []


def test_alias_resolves_to_party():
    lic = clause("License Grant", "Client grants to Excite a non-exclusive license", ["Client"], ["Excite"])
    graph, _ = build({"c2": facts([lic])})
    cid = clause_id(KEY, "License Grant")
    assert edges(graph, "BINDS") == {(cid, VS)}
    assert edges(graph, "BENEFITS") == {(cid, EXCITE)}


def test_fact_with_unverified_quote_is_discarded():
    # "can" instead of "may": a paraphrase is not in the chunk.
    paraphrase = clause("Anti-Assignment", "Neither party can assign this Agreement", ["Excite"], [])
    graph, report = build({"c1": facts([paraphrase])})
    assert graph.clauses == []
    assert len(report.discarded_quotes) == 1


def test_jurisdiction_not_in_its_quote_is_discarded():
    # The quote is real (chunk c4) but names Texas, not California.
    wrong = JurisdictionFact(name="California", quote="governed by the laws of the State of Texas")
    graph, report = build({"c4": facts(jurisdiction=wrong)})
    assert graph.jurisdictions == []
    assert edges(graph, "GOVERNED_BY") == set()
    assert len(report.value_mismatches) == 1


def test_party_not_named_in_its_clause_quote_is_dropped():
    # The insurance sentence names only Client; an edge to Excite has no proof.
    ins = clause("Insurance", "Client shall keep insurance at its own cost.", ["Client", "Excite"], [])
    graph, report = build({"c1": facts([ins])})
    assert edges(graph, "BINDS") == {(clause_id(KEY, "Insurance"), VS)}
    assert len(report.value_mismatches) == 1


def test_unknown_party_drops_only_that_edge():
    lic = clause("License Grant", "Client grants to Excite a non-exclusive license", ["Client", "Acme"], [])
    graph, report = build({"c2": facts([lic])})
    assert edges(graph, "BINDS") == {(clause_id(KEY, "License Grant"), VS)}
    assert report.unknown_parties == ["Acme"]


def test_same_category_in_two_chunks_gives_one_clause_with_union_of_edges():
    # The Vitamin Shoppe License Grant case (decision D2): a one-way license
    # in one chunk and a mutual one in another become one clause whose edges
    # are the union of both.
    one_way = clause("License Grant", "Client grants to Excite a non-exclusive license", ["Client"], ["Excite"])
    mutual = clause(
        "License Grant", "Each party hereby grants to the other a license", ["Excite", "Client"], ["Excite", "Client"]
    )
    graph, _ = build({"c2": facts([one_way]), "c3": facts([mutual])})
    cid = clause_id(KEY, "License Grant")
    assert len(graph.clauses) == 1
    assert graph.clauses[0].chunk_id == "c2"  # the first verified quote is kept
    assert edges(graph, "BINDS") == {(cid, VS), (cid, EXCITE)}
    assert edges(graph, "BENEFITS") == {(cid, EXCITE), (cid, VS)}


def test_every_relationship_has_the_chunk_id_of_its_fact():
    law = JurisdictionFact(name="California", quote="governed by the laws of the State of California")
    graph, _ = build({"c1": facts([ANTI], jurisdiction=law)})
    by_type = {}
    for r in graph.relationships:
        by_type.setdefault(r.type, set()).add(r.chunk_id)
    assert by_type == {
        "PARTY_TO": {"c0"},
        "GOVERNED_BY": {"c1"},
        "HAS_CLAUSE": {"c1"},
        "BINDS": {"c1"},
        "BENEFITS": {"c1"},
    }


def test_first_verified_jurisdiction_wins():
    texas = JurisdictionFact(name="Texas", quote="governed by the laws of the State of Texas")
    california = JurisdictionFact(name="California", quote="governed by the laws of the State of California")
    graph, report = build({"c1": facts(jurisdiction=california), "c4": facts(jurisdiction=texas)})
    assert [j.name for j in graph.jurisdictions] == ["California"]
    # The ignored one is reported, not dropped in silence (review finding 5).
    assert any("Texas" in item and "California" in item for item in report.value_mismatches)


def test_clause_id_is_stable_across_runs():
    first, _ = build({"c1": facts([ANTI])})
    second, _ = build({"c1": facts([ANTI])})
    assert first.clauses[0].clause_id == second.clauses[0].clause_id == clause_id(KEY, "Anti-Assignment")


def header_with(parties) -> ContractHeader:
    return HEADER.model_copy(update={"parties": parties})


def test_party_listed_twice_is_kept_once():
    # The header naming one party twice crashed ContractGraph ("node key is
    # used twice") instead of being reported (review finding 6).
    twice = header_with([*HEADER.parties, HEADER.parties[0]])
    graph, report = build_contract_graph(KEY, CHUNKS, twice, {c["id"]: facts() for c in CHUNKS})
    assert sorted(p.name for p in graph.parties) == [EXCITE, VS]
    assert any("listed twice" in item for item in report.value_mismatches)


def test_party_without_role_is_dropped_and_reported():
    # PARTY_TO needs a role; an empty one crashed ContractGraph (finding 6).
    no_role = header_with([HEADER.parties[0].model_copy(update={"role": " "}), HEADER.parties[1]])
    graph, report = build_contract_graph(KEY, CHUNKS, no_role, {c["id"]: facts() for c in CHUNKS})
    assert [p.name for p in graph.parties] == [VS]
    assert any("no role" in item for item in report.value_mismatches)


def test_perfect_facts_rebuild_the_ground_truth():
    """Safety net for the check rules: the facts a perfect LLM would return
    for Vitamin Shoppe, on the real chunks, must rebuild the ground truth
    with nothing dropped. A rule that rejects a true fact breaks this test.
    Parties are mentioned by alias ("Client"), as the LLM does."""
    paths = sorted(Path("data/interim/chunks").glob("VITAMINSHOPPE*.json"))
    if not paths:
        pytest.skip("Vitamin Shoppe chunks not found in data/interim/chunks")
    chunks = sorted(json.loads(paths[0].read_text(encoding="utf-8")), key=lambda c: c["index"])
    expected = ContractGraph.model_validate_json(
        Path("tests/fixtures/vitamin_shoppe_expected.json").read_text(encoding="utf-8")
    )
    contract = expected.contracts[0]
    text = {c["id"]: c["text"] for c in chunks}
    first = chunks[0]["text"]
    roles = {r.source: r.role for r in expected.relationships if r.type == "PARTY_TO" and r.role is not None}
    alias = {p.name: p.aliases[0] for p in expected.parties}
    # The fixture has both; the checks narrow str | None to str.
    assert contract.title is not None and contract.term_text is not None
    title = re.search(re.escape(contract.title), first, re.IGNORECASE)
    assert title is not None

    header = ContractHeader(
        title=contract.title,
        contract_type=contract.contract_type,
        agreement_date=contract.agreement_date,
        effective_date=contract.effective_date,
        parties=[PartyFact(name=p.name, role=roles[p.name], aliases=p.aliases, quote=p.name) for p in expected.parties],
        quote=title.group(0),
    )
    by_chunk: dict[str, dict[str, Any]] = {c["id"]: {"clauses": [], "jurisdiction": None, "term": None} for c in chunks}
    for node in expected.clauses:
        mentions = {
            t: [alias[r.target] for r in expected.relationships if r.source == node.clause_id and r.type == t]
            for t in ("BINDS", "BENEFITS")
        }
        by_chunk[node.chunk_id]["clauses"].append(
            ClauseFact(category=node.category, quote=node.text, binds=mentions["BINDS"], benefits=mentions["BENEFITS"])
        )
    law = next(r for r in expected.relationships if r.type == "GOVERNED_BY")
    found = re.search(rf"[^.]*\b{law.target}\b[^.]*", text[law.chunk_id])
    assert found is not None
    sentence = found.group(0).strip()
    by_chunk[law.chunk_id]["jurisdiction"] = JurisdictionFact(name=law.target, quote=sentence)
    term_chunk = next(c["id"] for c in chunks if quote_in_chunk(contract.term_text, c["text"]))
    by_chunk[term_chunk]["term"] = TermFact(
        term_text=contract.term_text,
        expiration_date=contract.expiration_date,
        auto_renew=contract.auto_renew,
        notice_period_days=contract.notice_period_days,
        quote=contract.term_text,
    )
    facts_by_id = {cid: ChunkFacts(**parts) for cid, parts in by_chunk.items()}

    graph, report = build_contract_graph(paths[0].stem, chunks, header, facts_by_id)

    result = compare_graphs(graph, expected)
    assert (result.missing, result.extra) == ([], [])
    assert (report.discarded_quotes, report.unknown_parties, report.value_mismatches) == ([], [], [])


def build_one(chunk_text: str, chunk_facts: ChunkFacts, header: ContractHeader = HEADER):
    """Build with the preamble chunk plus one chunk holding the given text."""
    chunks = [CHUNKS[0], {"id": "x", "text": chunk_text}]
    return build_contract_graph(KEY, chunks, header, {"c0": facts(), "x": chunk_facts})


def test_value_is_matched_as_whole_words():
    # "Kansas" is inside "Arkansas" (review finding 4).
    law = JurisdictionFact(name="Kansas", quote="governed by the laws of the State of Arkansas")
    graph, report = build_one(
        "This Agreement is governed by the laws of the State of Arkansas.", facts(jurisdiction=law)
    )
    assert graph.jurisdictions == []
    assert any("Kansas" in item for item in report.value_mismatches)


def test_the_parties_is_not_a_mutual_phrase():
    # "the parties' customers" names no one; it let Excite be bound by a
    # clause that binds only Client (review finding 2).
    text = "Client shall not solicit any of the parties' customers during the term."
    no_solicit = clause("No-Solicit Of Customers", text, binds=["Excite", "Client"])
    graph, report = build_one(text, facts([no_solicit]))
    cid = clause_id(KEY, "No-Solicit Of Customers")
    assert edges(graph, "BINDS") == {(cid, VS)}
    assert any(EXCITE in item for item in report.value_mismatches)


def test_quote_too_short_to_prove_a_clause_is_discarded():
    # A one-word quote passed both checks (review finding 3).
    short = clause("Non-Compete", "Client", binds=["Client"])
    graph, report = build_one("Client shall not compete with Excite.", facts([short]))
    assert graph.clauses == []
    assert any("too short" in item for item in report.discarded_quotes)


def test_alias_shared_by_two_parties_is_not_guessed():
    # Both parties called "Party": the last one used to win (review finding 7).
    both = header_with([p.model_copy(update={"aliases": [*p.aliases, "Party"]}) for p in HEADER.parties])
    text = "Party shall keep insurance at its own cost."
    insurance = clause("Insurance", text, binds=["Party"])
    graph, report = build_one(text, facts([insurance]), header=both)
    assert edges(graph, "BINDS") == set()
    assert any("Party" in item for item in report.unknown_parties)


def test_header_quote_is_checked():
    # The header's quote was never checked (review finding 9). The title
    # stays (a contract needs one), but the failure is reported.
    _, missing = build_contract_graph(
        KEY, CHUNKS, HEADER.model_copy(update={"quote": "NOT IN CHUNK AT ALL"}), {c["id"]: facts() for c in CHUNKS}
    )
    assert any(item.startswith("header") for item in missing.discarded_quotes)
    _, unnamed = build_contract_graph(
        KEY,
        CHUNKS,
        HEADER.model_copy(update={"quote": "entered into by and between"}),
        {c["id"]: facts() for c in CHUNKS},
    )
    assert any(item.startswith("header") for item in unnamed.value_mismatches)


def test_jurisdiction_quote_must_be_about_the_law():
    # "a Delaware corporation" names a state but is not a governing-law
    # clause; it used to win as the first jurisdiction (review finding 5).
    text = "Excite, Inc., a Delaware corporation, located at 555 Broadway."
    delaware = JurisdictionFact(name="Delaware", quote="Excite, Inc., a Delaware corporation")
    graph, report = build_one(text, facts(jurisdiction=delaware))
    assert graph.jurisdictions == []
    assert any("Delaware" in item for item in report.value_mismatches)


def term(quote, **values) -> TermFact:
    fields = {"expiration_date": None, "auto_renew": None, "notice_period_days": None} | values
    return TermFact(term_text=quote, quote=quote, **fields)


def test_term_values_need_their_own_proof():
    # auto_renew, notice_period_days and expiration_date went in with no
    # proof (review finding 8): each one not shown by the quote is dropped.
    text = "The term of this Agreement is two years from the Launch Date."
    graph, report = build_one(
        text,
        ChunkFacts(
            clauses=[],
            jurisdiction=None,
            term=term(text, auto_renew=True, notice_period_days=90, expiration_date=date(2001, 1, 1)),
        ),
    )
    contract = graph.contracts[0]
    assert contract.term_text == text  # the term itself is proven
    assert (contract.auto_renew, contract.notice_period_days, contract.expiration_date) == (None, None, None)
    assert len([item for item in report.value_mismatches if item.startswith("term")]) == 3


def test_term_values_shown_by_the_quote_are_kept():
    text = "This Agreement renews automatically unless either party gives 30 days notice before 2001."
    graph, _ = build_one(
        text,
        ChunkFacts(
            clauses=[],
            jurisdiction=None,
            term=term(text, auto_renew=True, notice_period_days=30, expiration_date=date(2001, 6, 30)),
        ),
    )
    contract = graph.contracts[0]
    assert (contract.auto_renew, contract.notice_period_days, contract.expiration_date) == (True, 30, date(2001, 6, 30))


# --- Phase 3, Task 5b: the header comes from the preamble, not only chunk 0.
# Nine CUAD contracts start with a chunk that is only a heading ("# EXHIBIT B");
# their parties are in the next chunk.

HEADING = {"id": "h0", "text": "# EXHIBIT B"}
PREAMBLE_TEXT = (
    "# MUTUAL TERMINATION AGREEMENT\n\nTHIS MUTUAL TERMINATION AGREEMENT is made and entered into "
    'by and between Excite, Inc. ("Excite") and Vitamin Shoppe Industries Inc. ("Client"). '
    "Both parties wish to end the Original Agreement on the date of this agreement, as set out below."
)


def test_preamble_joins_heading_chunks():
    second = {"id": "p1", "text": PREAMBLE_TEXT}  # under 300 characters on its own with the heading
    third = {"id": "p2", "text": "x" * 1700}
    assert len(HEADING["text"]) + len(PREAMBLE_TEXT) < 300
    assert [c["id"] for c in preamble([HEADING, second, third])] == ["h0", "p1", "p2"]
    assert [c["id"] for c in preamble([HEADING, {"id": "p1", "text": "y" * 400}, third])] == ["h0", "p1"]


def test_preamble_is_chunk_0_when_long_enough():
    first = {"id": "c0", "text": "z" * 300}
    assert preamble([first, {"id": "c1", "text": "more"}]) == [first]


def test_party_in_second_preamble_chunk_is_kept():
    chunks = [HEADING, {"id": "p1", "text": PREAMBLE_TEXT}, {"id": "p2", "text": "x" * 1700}]
    header = HEADER.model_copy(
        update={"quote": "MUTUAL TERMINATION AGREEMENT", "title": "Mutual Termination Agreement"}
    )
    graph, report = build_contract_graph(KEY, chunks, header, {c["id"]: facts() for c in chunks})

    assert {p.name for p in graph.parties} == {EXCITE, VS}
    # Provenance: the chunk where each party's quote really is.
    assert {r.chunk_id for r in graph.relationships if r.type == "PARTY_TO"} == {"p1"}
    assert report.discarded_quotes == []


# --- Phase 6, fix B: parties named in the preamble, not in their quote -------

FEDERATED = "Federated Investment Management Company"


def _one_party_build(text: str, party: PartyFact):
    chunks = [{"id": "p0", "text": text}]
    header = HEADER.model_copy(update={"parties": [party], "quote": text.split("\n")[0][:20]})
    return build_contract_graph(KEY, chunks, header, {"p0": facts()})


def _party_problems(report):
    # The test header's title is not in its quote; only party messages matter here.
    return [m for m in report.value_mismatches if m.startswith("party")]


def test_party_name_split_by_markdown_bold_is_kept():
    # Phase 6 run 1: the power of attorney's text has "INVESTMENT **MANAGEMENT",
    # so the name was "not in its quote" and the party was dropped.
    text = (
        "LIMITED POWER OF ATTORNEY dated as of January 1, 2004, that FEDERATED INVESTMENT "
        '**MANAGEMENT COMPANY, a statutory trust (the "Adviser"), does** hereby appoint someone.'
    )
    party = PartyFact(
        name=FEDERATED,
        role="Adviser",
        aliases=["Adviser"],
        quote='FEDERATED INVESTMENT **MANAGEMENT COMPANY, a statutory trust (the "Adviser")',
    )
    graph, report = _one_party_build(text, party)
    assert [p.name for p in graph.parties] == [FEDERATED]
    assert _party_problems(report) == []
    assert report.weak_quotes == []  # the name is in its quote once the stars are gone


def test_party_defined_by_reference_and_named_in_a_table_is_kept():
    # Phase 6 run 1: "the company set forth below ("Company")", with the name
    # only in the table after it (Bravatek, Cardlytics).
    text = (
        'This Reseller Agreement is made by i3 ICS ("Reseller") and the company set forth below '
        '("Company"):\n| Company: Bravatek Solutions, Inc. (BVTK) | Telephone: 1-866 |'
    )
    party = PartyFact(
        name="Bravatek Solutions, Inc.",
        role="Company",
        aliases=["Company"],
        quote='the company set forth below ("Company")',
    )
    graph, report = _one_party_build(text, party)
    assert [p.name for p in graph.parties] == ["Bravatek Solutions, Inc."]
    # Review finding 7: kept, but its PARTY_TO quote does not name it, and
    # the report says so (not counted as dropped).
    assert report.weak_quotes == ["party Bravatek Solutions, Inc.: name not in its quote, only in the preamble"]


def test_party_named_nowhere_in_the_preamble_is_still_dropped():
    # The guard against an invented party stays: no name in the text, no party.
    text = 'This Agreement is made by the company set forth below ("Company").'
    party = PartyFact(
        name="Invented Corp.", role="Company", aliases=["Company"], quote='the company set forth below ("Company")'
    )
    graph, report = _one_party_build(text, party)
    assert graph.parties == []
    assert _party_problems(report) == ["party Invented Corp.: name not in its quote or the preamble"]
