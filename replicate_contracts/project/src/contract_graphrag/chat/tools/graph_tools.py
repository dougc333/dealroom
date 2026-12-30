"""The graph tools of the agent (spec 5, tools 2-4): fixed Cypher on Neo4j.

Each tool checks its arguments first (inputs.py), then runs one fixed query
with the values as parameters; the LLM never writes Cypher. The answer is a
Pydantic model: model_dump(mode="json") is exactly what the LLM will read.
"""

from datetime import date
from operator import itemgetter

from neo4j import Driver
from pydantic import BaseModel

from contract_graphrag.chat.tools.inputs import (
    ToolInputError,
    check_chunk_ids,
    check_clause_category,
    check_date,
    check_doc_id,
    check_hops,
    check_limit,
    check_side,
    match_jurisdiction,
    match_party,
)
from contract_graphrag.neo4j_db.client import TimedDriver

# What the graph tools query: the Neo4j driver, or the API's wrapper that adds
# a time limit to each query (it has the same execute_query).
GraphDriver = Driver | TimedDriver

# --- get_contract_details ---------------------------------------------------


class PartyRole(BaseModel):
    name: str
    role: str | None  # how this contract calls the party ("Client", "Provider")


class ClauseFacts(BaseModel):
    category: str
    text: str  # the verbatim quote
    chunk_id: str  # where the quote is, for citing
    binds: list[str]  # parties the clause obliges
    benefits: list[str]  # parties the clause protects


class ContractRef(BaseModel):
    doc_id: str
    title: str


class ContractDetails(BaseModel):
    doc_id: str
    title: str
    # Neo4j keeps no null properties: a property set to null is simply not
    # there, so each optional field needs "= None" for when its key is missing.
    contract_type: str | None = None
    agreement_date: date | None = None
    effective_date: date | None = None
    expiration_date: date | None = None
    term_text: str | None = None
    auto_renew: bool | None = None
    notice_period_days: int | None = None
    jurisdiction: str | None
    parties: list[PartyRole]
    clauses: list[ClauseFacts]
    amends: list[ContractRef]  # older contracts this one changes
    amended_by: list[ContractRef]  # newer contracts that change this one
    hint: str | None = None  # the fields the graph lacks (missing_fields_hint)


# The fields a question most often asks for. One the extraction missed is
# empty here, though the contract text may well state it (phase 3: 25% recall
# on expiration dates).
_CHECKED_FIELDS = ("agreement_date", "effective_date", "expiration_date", "jurisdiction")


def missing_fields_hint(fields: dict) -> str | None:
    """Name the fields the graph lacks, and say that this is not an answer.

    Phase 6, run 1: given an empty date, the agent answered "not stated"
    three times; the contract text had each date. An empty field means the
    extraction did not find it, so the text is the place to look.
    """
    missing = [name for name in _CHECKED_FIELDS if fields.get(name) is None]
    if not missing:
        return None
    return (
        f"Not in the graph: {', '.join(missing)}. This means the extraction did not find them, "
        "not that the contract lacks them: to answer about one, search_chunks with this doc_id "
        "and read the text."
    )


# One query: the contract node, then each list from its own COLLECT { }
# subquery, which runs once per contract and returns a list (empty if none).
_DETAILS = """
MATCH (c:Contract {doc_id: $doc_id})
RETURN c {.*} AS contract,
  COLLECT { MATCH (p:Party)-[r:PARTY_TO]->(c) RETURN {name: p.name, role: r.role} } AS parties,
  COLLECT { MATCH (c)-[:HAS_CLAUSE]->(k:Clause)
            RETURN {category: k.category, text: k.text, chunk_id: k.chunk_id,
                    binds: COLLECT { MATCH (k)-[:BINDS]->(b:Party) RETURN b.name },
                    benefits: COLLECT { MATCH (k)-[:BENEFITS]->(b:Party) RETURN b.name }} } AS clauses,
  COLLECT { MATCH (c)-[:GOVERNED_BY]->(j:Jurisdiction) RETURN j.name } AS laws,
  COLLECT { MATCH (c)-[:AMENDS]->(o:Contract) RETURN {doc_id: o.doc_id, title: o.title} } AS amends,
  COLLECT { MATCH (o:Contract)-[:AMENDS]->(c) RETURN {doc_id: o.doc_id, title: o.title} } AS amended_by
"""


def get_contract_details(doc_id: str, *, driver: GraphDriver) -> ContractDetails:
    """Everything the graph holds about one contract: dates, term, parties and their
    roles, governing law, amendments, and every extracted clause with its quote,
    chunk_id and the parties it binds or benefits.

    Use when one contract is known and you need its full picture. Do not use to
    search for text or to compare many contracts (use filter_contracts first).
    A field the graph lacks is named in hint: read the text for it.

    Args:
        doc_id: The contract's doc_id, as returned by search_chunks or filter_contracts.
    """
    doc_id = check_doc_id(doc_id)  # a bad id stops here, before Neo4j
    records = driver.execute_query(_DETAILS, doc_id=doc_id).records
    if not records:
        raise ToolInputError(f"No contract with doc_id {doc_id}: use a doc_id returned by another tool.")
    row = records[0]
    jurisdiction = row["laws"][0] if row["laws"] else None
    return ContractDetails(
        **row["contract"],  # doc_id, title, dates... (extra properties are ignored)
        jurisdiction=jurisdiction,
        hint=missing_fields_hint({**row["contract"], "jurisdiction": jurisdiction}),
        parties=sorted(row["parties"], key=itemgetter("name")),
        clauses=sorted(row["clauses"], key=itemgetter("category")),  # same order on every call
        amends=row["amends"],
        amended_by=row["amended_by"],
    )


# --- filter_contracts -------------------------------------------------------


# A clause text sent with filter_contracts is cut to about this many
# characters (the average is 259, the longest 1,885).
QUOTE_CHARS = 300


def short_quote(text: str) -> str:
    """The text, or its first words up to QUOTE_CHARS. Cut between two words
    and with nothing added, so it is still a word-for-word copy of the passage
    (the answer's sources are checked that way)."""
    if len(text) <= QUOTE_CHARS:
        return text
    cut = text.rfind(" ", 0, QUOTE_CHARS + 1)
    return text[: cut if cut > 0 else QUOTE_CHARS]  # no space to cut at: cut mid-word


class Quote(BaseModel):
    chunk_id: str
    text: str  # word for word from that chunk (checked in phase 2)


class ContractMatch(BaseModel):
    doc_id: str
    title: str
    counterparties: list[str]  # the other parties (all of them if no party was given)
    jurisdiction: str | None = None
    # Where the match is proven, to cite: the matching clauses (or, with no
    # clause filter, the party's PARTY_TO fact), plus the GOVERNED_BY fact;
    # with only a date filter, the chunk that names the parties (the
    # contract's header). Never empty.
    chunk_ids: list[str]
    # Text to quote, each with its chunk_id: the matching clauses; with no
    # clause filter, the sentence naming the party; with a law filter, the
    # sentence naming the law (kept on those edges at load, graph.evidence).
    quotes: list[Quote] = []


class FilterResult(BaseModel):
    count: int  # every matching contract, also those beyond `limit`
    contracts: list[ContractMatch]  # the first `limit` ones, by title
    # Why nothing matched, when a known party was given: its contracts, so an
    # empty answer is not read as "this contract does not exist".
    hint: str | None = None


_PARTY_CONTRACTS = """
MATCH (:Party {name: $party})-[:PARTY_TO]->(c:Contract)
RETURN c.doc_id AS doc_id, c.title AS title ORDER BY c.title, c.doc_id
"""


def _empty_hint(driver: GraphDriver, party: str) -> str:
    """What to do when a filter on a known party matched nothing."""
    found = driver.execute_query(_PARTY_CONTRACTS, party=party).records
    listed = "; ".join(f"{r['title']} (doc_id {r['doc_id']})" for r in found[:10])
    return (
        f"{party} is a party to {len(found)} contract(s), but none matches the other filters: {listed}. "
        "To read what one says, use search_chunks with its doc_id, or get_contract_details."
    )


# A clause "matches" when it has the category (if given) and binds or
# benefits the party (if side is given). Used twice below: to choose the
# contracts and to list the chunks of their matching clauses.
_CLAUSE_MATCHES = """
  ($category IS NULL OR k.category = $category)
  AND ($side IS NULL
       OR ($side = 'BINDS' AND EXISTS { (k)-[:BINDS]->(:Party {name: $party}) })
       OR ($side = 'BENEFITS' AND EXISTS { (k)-[:BENEFITS]->(:Party {name: $party}) }))
"""

# One query: each filter set to null is switched off by "$x IS NULL OR ...".
# Dates are ISO text in the graph, so text comparison orders them; a contract
# with no expiration_date fails both date filters (null compares to nothing).
_FILTER = f"""
MATCH (c:Contract)
WHERE ($party IS NULL OR EXISTS {{ (:Party {{name: $party}})-[:PARTY_TO]->(c) }})
  AND ($jurisdiction IS NULL OR EXISTS {{ (c)-[:GOVERNED_BY]->(:Jurisdiction {{name: $jurisdiction}}) }})
  AND ($expires_before IS NULL OR c.expiration_date < $expires_before)
  AND ($expires_after IS NULL OR c.expiration_date > $expires_after)
  AND (($category IS NULL AND $side IS NULL)
       OR EXISTS {{ MATCH (c)-[:HAS_CLAUSE]->(k:Clause) WHERE {_CLAUSE_MATCHES} }})
WITH c ORDER BY c.title, c.doc_id
WITH collect(c) AS matched
RETURN size(matched) AS count,
  [c IN matched[0..$limit] | {{
     doc_id: c.doc_id,
     title: c.title,
     counterparties: [(p:Party)-[:PARTY_TO]->(c) WHERE p.name <> coalesce($party, '') | p.name],
     jurisdiction: head([(c)-[:GOVERNED_BY]->(j:Jurisdiction) | j.name]),
     evidence: CASE WHEN $category IS NULL AND $side IS NULL THEN []
               ELSE [(c)-[:HAS_CLAUSE]->(k:Clause) WHERE {_CLAUSE_MATCHES} | k.chunk_id] END
             + CASE WHEN $category IS NULL AND $side IS NULL
                    THEN [(:Party {{name: $party}})-[r:PARTY_TO]->(c) | r.chunk_id] ELSE [] END
             + [(c)-[r:GOVERNED_BY]->(:Jurisdiction {{name: $jurisdiction}}) | r.chunk_id],
     header: [(:Party)-[r:PARTY_TO]->(c) | r.chunk_id],
     quotes: CASE WHEN $category IS NULL AND $side IS NULL THEN []
             ELSE [(c)-[:HAS_CLAUSE]->(k:Clause) WHERE {_CLAUSE_MATCHES} | {{chunk_id: k.chunk_id, text: k.text}}] END
           + CASE WHEN $category IS NULL AND $side IS NULL
                  THEN [(:Party {{name: $party}})-[r:PARTY_TO]->(c) WHERE r.text IS NOT NULL
                        | {{chunk_id: r.chunk_id, text: r.text}}] ELSE [] END
           + [(c)-[r:GOVERNED_BY]->(:Jurisdiction {{name: $jurisdiction}}) WHERE r.text IS NOT NULL
              | {{chunk_id: r.chunk_id, text: r.text}}]
  }}] AS contracts
"""


def _known_parties(driver: GraphDriver) -> dict[str, list[str]]:
    """Every Party name with its aliases, for match_party."""
    records = driver.execute_query("MATCH (p:Party) RETURN p.name AS name, coalesce(p.aliases, []) AS aliases").records
    return {r["name"]: r["aliases"] for r in records}


def _known_jurisdictions(driver: GraphDriver) -> list[str]:
    return [r["name"] for r in driver.execute_query("MATCH (j:Jurisdiction) RETURN j.name AS name").records]


def filter_contracts(
    party: str | None = None,
    clause_category: str | None = None,
    side: str | None = None,
    jurisdiction: str | None = None,
    expires_before: str | None = None,
    expires_after: str | None = None,
    limit: int = 20,
    *,
    driver: GraphDriver,
) -> FilterResult:
    """Count and list contracts by party, clause type, governing law or expiration date.

    Use for "how many" and "which contracts" questions across contracts: the
    count is exact. Do not use to read a contract in full (use
    get_contract_details or search_chunks).

    Args:
        party: A company name as written in the question, e.g. "Excite".
        clause_category: A CUAD clause type, e.g. "Anti-Assignment", "Non-Compete".
        side: "BINDS" (the clause obliges the party) or "BENEFITS" (it protects
            the party); needs party.
        jurisdiction: Governing law, e.g. "California" or "NY".
        expires_before: Date as YYYY-MM-DD; contracts with an unknown
            expiration date are never returned.
        expires_after: Date as YYYY-MM-DD; same rule.
        limit: How many contracts to list, 1 to 50; count covers all of them.

    Returns count and, per contract, doc_id, title, the other parties, the law,
    the chunk_ids where the match is found and quotes to cite (the matching
    clauses, or the sentences naming the party or the law). If nothing
    matches a known party, hint lists its contracts.
    """
    # Check every value first; names become the exact spelling of the graph.
    if party is not None:
        party = match_party(party, _known_parties(driver))
    if jurisdiction is not None:
        jurisdiction = match_jurisdiction(jurisdiction, _known_jurisdictions(driver))
    category = check_clause_category(clause_category) if clause_category is not None else None
    side = check_side(side, party)
    before = check_date(expires_before, "expires_before")
    after = check_date(expires_after, "expires_after")
    limit = check_limit(limit)

    row = driver.execute_query(
        _FILTER,
        party=party,
        jurisdiction=jurisdiction,
        category=category,
        side=side,
        expires_before=before.isoformat() if before else None,  # same text form as the graph
        expires_after=after.isoformat() if after else None,
        limit=limit,
    ).records[0]
    contracts = []
    for item in row["contracts"]:
        # A null $party or $jurisdiction matches no node, so those lists are
        # empty when the filter is off. Repeats dropped, order kept.
        sources = item.pop("evidence") or item["header"]
        del item["header"]
        quotes = [{**q, "text": short_quote(q["text"])} for q in item.pop("quotes")]
        contracts.append({**item, "chunk_ids": list(dict.fromkeys(sources)), "quotes": quotes})
    hint = _empty_hint(driver, party) if row["count"] == 0 and party is not None else None
    return FilterResult(count=row["count"], contracts=contracts, hint=hint)


# --- get_graph_context ------------------------------------------------------

MAX_STATEMENTS = 40  # keeps the answer short; the cut is reported


class GraphContext(BaseModel):
    statements: list[str]  # "source -TYPE-> target [chunk_id]", one fact per line
    truncated: bool  # True when more than MAX_STATEMENTS facts were found
    chunks_without_facts: list[str]  # asked chunks no graph fact points to
    hint: str | None = None


# Hop 1: the facts extracted from the given chunks (every edge keeps the
# chunk_id it was read from).
_HOP_ONE = """
MATCH (a)-[r]->(b) WHERE r.chunk_id IN $chunk_ids
RETURN labels(a)[0] AS a_label, properties(a) AS a, type(r) AS type, properties(r) AS r,
       labels(b)[0] AS b_label, properties(b) AS b
"""

# Hop 2: one step further from every node of hop 1, through the edges that
# say where a fact sits (contract, parties, law, amendments, other clauses).
# BINDS/BENEFITS of other clauses are left out: through a party like Excite
# they would pull in every clause of every contract it signed. A law node is
# not stepped from either: it would pull in every contract under that law.
_HOP_TWO = """
MATCH (a)-[r]->(b) WHERE r.chunk_id IN $chunk_ids
WITH collect(DISTINCT a) + collect(DISTINCT b) AS nodes, collect(r) AS first
UNWIND nodes AS n
WITH n, first WHERE NOT n:Jurisdiction
MATCH (n)-[r2:PARTY_TO|GOVERNED_BY|AMENDS|HAS_CLAUSE]-()
WHERE NOT r2 IN first
WITH DISTINCT r2
RETURN labels(startNode(r2))[0] AS a_label, properties(startNode(r2)) AS a, type(r2) AS type,
       properties(r2) AS r, labels(endNode(r2))[0] AS b_label, properties(endNode(r2)) AS b
"""

# Hop 2 facts closest to "where is this" come first when the list is cut.
_TYPE_ORDER = ["GOVERNED_BY", "PARTY_TO", "AMENDS", "HAS_CLAUSE", "BINDS", "BENEFITS"]

_NO_FACTS_HINT = (
    "No graph facts for the chunks in chunks_without_facts. Use get_contract_details "
    "with the doc_id that search_chunks returned with them for the contract's parties and law."
)


def _node_text(label: str, props: dict) -> str:
    """How a node reads in a statement; a contract keeps its doc_id, because
    many contracts share a title and the agent needs the id for other tools."""
    if label == "Contract":
        return f"Contract '{props['title']}' (doc_id {props['doc_id']})"
    if label == "Clause":
        return f"{props['category']} clause"
    return props["name"]  # Party, Jurisdiction


def _statement(row) -> str:
    role = f" (as {row['r']['role']})" if row["r"].get("role") else ""
    return (
        f"{_node_text(row['a_label'], row['a'])} -{row['type']}{role}-> "
        f"{_node_text(row['b_label'], row['b'])} [{row['r']['chunk_id']}]"
    )


def _rank(row) -> tuple[int, str]:
    return _TYPE_ORDER.index(row["type"]), _statement(row)


def get_graph_context(chunk_ids: list[str], hops: int = 2, *, driver: GraphDriver) -> GraphContext:
    """Graph facts around passages found by search_chunks: their contract, who each
    clause binds or benefits, the governing law, other contracts of the same parties.

    Use right after search_chunks, with its chunk_ids, when the passage alone
    does not say who is bound or which law applies. Do not use without
    chunk_ids from search_chunks.

    Args:
        chunk_ids: 1 to 20 chunk_ids returned by search_chunks.
        hops: 1 for the facts read from these passages only; 2 to add their
            neighbours (contract, parties, law), read from other passages.

    Returns one fact per line as "source -RELATION-> target [chunk_id]".
    Passages with no fact are listed in chunks_without_facts.
    """
    chunk_ids = check_chunk_ids(chunk_ids)
    hops = check_hops(hops)

    first = driver.execute_query(_HOP_ONE, chunk_ids=chunk_ids).records
    rows = sorted(first, key=_rank)
    if hops == 2:
        rows += sorted(driver.execute_query(_HOP_TWO, chunk_ids=chunk_ids).records, key=_rank)

    found = {row["r"]["chunk_id"] for row in first}
    missing = [c for c in chunk_ids if c not in found]
    return GraphContext(
        statements=[_statement(row) for row in rows[:MAX_STATEMENTS]],
        truncated=len(rows) > MAX_STATEMENTS,
        chunks_without_facts=missing,
        hint=_NO_FACTS_HINT if missing else None,
    )
