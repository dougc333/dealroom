"""Normalize party and jurisdiction names across contracts.

What: before the load, every party and jurisdiction name gets one canonical
spelling, shared by all contracts, and the relationships are rewritten to use
it. "Excite, Inc." in one contract and "EXCITE INC" in another become one
Party; "State of New York" and "NY" become the Jurisdiction "New York".

Why: Neo4j merges nodes on their key (spec 4.2: Party.name, Jurisdiction.name).
Two spellings would be two nodes, and cross-contract questions ("in which
contracts is Excite a party?") would miss half the answers. build.py already
resolved names inside each contract ("Client" -> the party); this module does
the same between contracts (decisions D1 and D2 of the phase 3 plan).
"""

import re
from collections import Counter

from contract_graphrag.graph_model.schema import ContractGraph

# Trailing legal suffixes ignored when matching party names (D1). Only at the
# end, and only these words: "Federated Securities Corp." and "Federated
# Investors, Inc." must stay two parties.
LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "co",
    "company",
    "llc",
    "ltd",
    "limited",
    "lp",
    "plc",
}

# US state abbreviations, so "NY" and "New York" are the same jurisdiction (D2).
US_STATES = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
}

# Other names of the same law, by lower-case spelling (Task 5c: China came out
# as "PRC Laws", "Prc" and "People's Republic of China" in the first full load).
LAW_ALIASES = {
    "prc": "People's Republic of China",
    "the prc": "People's Republic of China",
    "china": "People's Republic of China",
    "people's republic of china": "People's Republic of China",
    "the people's republic of china": "People's Republic of China",
}

# "Delaware law", "PRC Laws": the trailing word says "law", not which one.
_LAW_SUFFIX = re.compile(r"\s+laws?$", re.I)

# Words in front of a law's name that do not change which law it is (D2).
_LAW_PREFIX = re.compile(
    r"^(?:the\s+)?(?:laws?\s+of\s+)?(?:the\s+)?(?:state|commonwealth)\s+of\s+|^(?:the\s+)?laws?\s+of\s+", re.I
)


def party_key(name: str) -> str:
    """Matching key of a party name: lower case, letters and digits only, and a
    trailing legal suffix dropped ("Excite, Inc." -> "excite")."""
    # Apostrophes are deleted, not turned into a space: "Stremick's" and
    # "Stremicks" are the same company (found in the full load).
    plain = re.sub(r"['’]", "", name.lower())  # noqa: RUF001 (the curly apostrophe, on purpose)
    words = re.sub(r"[^a-z0-9]+", " ", plain).split()
    if not words:
        # No Latin letter or digit (e.g. a name only in Chinese): the name
        # itself is the key, or every such company would share the key "".
        return " ".join(plain.split())
    while len(words) > 1 and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def jurisdiction_name(text: str) -> str:
    """Canonical name of a governing law ("the laws of the State of New York",
    "NY" -> "New York"); an unknown law keeps its own spelling."""
    name = " ".join(text.split()).strip(" .,;")
    # Strip "the laws of", "State of"... until nothing more comes off.
    while (stripped := _LAW_PREFIX.sub("", name)) != name:
        name = stripped
    name = _LAW_SUFFIX.sub("", name)
    name = re.sub(r"^the\s+", "", name, flags=re.I)  # "the laws of the UK" -> "UK"
    if name.lower() in LAW_ALIASES:
        return LAW_ALIASES[name.lower()]
    if name.upper() in US_STATES:
        return US_STATES[name.upper()]
    # A short word in capitals is an acronym ("UK", "USA"): kept as written.
    if name.isupper() and len(name) <= 5 and " " not in name:
        return name
    # Otherwise all capitals or all lower case is shouting or a typo, not a spelling choice.
    if name.isupper() or name.islower():
        return name.title()
    return name


def _canonical_parties(graphs: dict[str, ContractGraph]) -> dict[str, tuple[str, list[str]]]:
    """For each party key: the spelling seen most often (ties: the first seen,
    in contract order) and the other spellings, in order of first sight."""
    spellings: dict[str, Counter] = {}
    for graph in graphs.values():
        for party in graph.parties:
            # Counter keeps insertion order, so most_common breaks ties by first sight.
            spellings.setdefault(party_key(party.name), Counter())[party.name] += 1
    result = {}
    for key, seen in spellings.items():
        name = seen.most_common(1)[0][0]
        result[key] = (name, [s for s in seen if s != name])
    return result


def _normalize_one(graph: ContractGraph, parties: dict[str, tuple[str, list[str]]]) -> ContractGraph:
    """Rewrite one contract's parties, jurisdictions and edges with the shared names."""
    # Old name -> new name, for the two node labels whose keys change.
    rename = {p.name: parties[party_key(p.name)][0] for p in graph.parties}
    rename |= {j.name: jurisdiction_name(j.name) for j in graph.jurisdictions}

    # Nodes: one per new name (two spellings in the same contract merge too).
    # In-contract aliases ("Client") are dropped: they mean another party in
    # every contract (spec 4.5 #8); the role on PARTY_TO still keeps them.
    new_parties = {
        rename[p.name]: {"name": rename[p.name], "aliases": parties[party_key(p.name)][1]} for p in graph.parties
    }
    new_laws = {rename[j.name]: {"name": rename[j.name]} for j in graph.jurisdictions}

    # Edges: same edge, renamed endpoints; an edge that became a repeat is dropped.
    edges, seen = [], set()
    for rel in graph.relationships:
        data = rel.model_dump()
        data["source"] = rename.get(rel.source, rel.source)
        data["target"] = rename.get(rel.target, rel.target)
        if (data["type"], data["source"], data["target"]) not in seen:
            seen.add((data["type"], data["source"], data["target"]))
            edges.append(data)

    # Validate again: the renamed graph must still follow the schema (spec 4.4).
    return ContractGraph.model_validate(
        {
            "contracts": [c.model_dump() for c in graph.contracts],
            "parties": list(new_parties.values()),
            "clauses": [c.model_dump() for c in graph.clauses],
            "jurisdictions": list(new_laws.values()),
            "relationships": edges,
        }
    )


def normalize_graphs(graphs: dict[str, ContractGraph]) -> dict[str, ContractGraph]:
    """All contract graphs (keyed by contract_key) with shared party and
    jurisdiction names; same keys, same order."""
    parties = _canonical_parties(graphs)
    return {key: _normalize_one(graph, parties) for key, graph in graphs.items()}
