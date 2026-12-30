"""The sentence that proves a law or a party edge.

What: for each GOVERNED_BY and PARTY_TO edge, find in its chunk the sentence
that names the law or the party, cut to at most MAX_CHARS characters around
the name. The loader stores it on the edge as `text`.

Why: those facts are edges, and an edge held only its chunk_id. With no text,
filter_contracts had nothing to quote for "which contracts are governed by
Delaware law?", the agent quoted a bare "Delaware", and the source check
dropped it (phase 5, Task 10). The sentence is cut out of the chunk itself, so
it is word for word by construction; the same check as phase 2 confirms it.
"""

import re

from contract_graphrag.graph_model.normalize import LAW_ALIASES
from contract_graphrag.graph_model.quotes import quote_in_chunk
from contract_graphrag.graph_model.schema import ContractGraph

MAX_CHARS = 300  # the same length as a clause quote (tools.graph_tools.QUOTE_CHARS)
_CONTEXT = 120  # characters kept before the name when a sentence is cut

# A sentence ends at ".", ";", "!" or "?" followed by space and a capital or
# a digit ("Inc. and" does not end one).
_SENTENCE_END = re.compile(r"(?<=[.;!?])\s+(?=[A-Z0-9(])")


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for match in _SENTENCE_END.finditer(text):
        spans.append((start, match.start()))
        start = match.end()
    spans.append((start, len(text)))
    return spans


def _name_pattern(name: str) -> re.Pattern:
    # Whole words only where the name begins or ends with a letter or digit,
    # so "Excite" does not match "Excited".
    left = r"\b" if name[:1].isalnum() else ""
    right = r"\b" if name[-1:].isalnum() else ""
    return re.compile(left + re.escape(name) + right, re.IGNORECASE)


def _cut(chunk: str, start: int, end: int, at: int) -> str:
    """chunk[start:end] in at most MAX_CHARS characters, keeping the text
    around position `at` (where the name is), whitespace collapsed."""
    if end - start > MAX_CHARS:
        # Keep some words before the name, starting at a word boundary.
        cut = max(start, at - _CONTEXT)
        if cut > start:
            cut = chunk.find(" ", cut, at) + 1 or at
        start, end = cut, min(end, cut + MAX_CHARS)
    text = " ".join(chunk[start:end].split())
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS].rsplit(" ", 1)[0]  # never half a word


def naming_sentence(chunk: str, names: list[str], prefer: tuple[str, ...] = ()) -> str | None:
    """The first sentence of the chunk that names one of `names` (tried in order),
    cut to MAX_CHARS around the name, whitespace collapsed; None if none does.

    `prefer` lists regular expressions, best first: a naming sentence that
    matches an earlier one wins over a sentence that matches a later one or
    none, whatever their order in the chunk. For a law: the sentence about the
    governing law, not the court's city or where a company was formed.
    """
    spans = _sentence_spans(chunk)
    found = []  # (sentence start, end, name position), in the order to try
    for name in filter(str.strip, names):
        for match in _name_pattern(name).finditer(chunk):
            start, end = next((s, e) for s, e in spans if s <= match.start() < e)
            found.append((start, end, match.start()))
    wanted = [re.compile(p, re.IGNORECASE) for p in prefer]

    def rank(f):  # index of the first pattern the sentence matches; len(wanted) if none
        return next((i for i, w in enumerate(wanted) if w.search(chunk[f[0] : f[1]])), len(wanted))

    found.sort(key=rank)  # a stable sort: the chunk order is kept within a rank
    for start, end, at in found:
        text = _cut(chunk, start, end, at)
        if quote_in_chunk(text, chunk):
            return text
    return None


# For a law edge: a sentence with "govern" first, then one with "law(s)".
LAW_WORDS = (r"govern", r"\blaws?\b")


def _law_names(name: str) -> list[str]:
    """The law's name, then the short forms phase 3 maps to it ("PRC", "China")."""
    short = [alias for alias, full in LAW_ALIASES.items() if full == name and not alias.startswith("the ")]
    return [name, *sorted(set(short) - {name.lower()}, key=len, reverse=True)]


def edge_texts(graph: ContractGraph, chunks: dict[str, str]) -> dict[tuple[str, str, str], str]:
    """(type, source, target) -> the sentence naming the law or the party, for
    every GOVERNED_BY and PARTY_TO edge whose chunk names it."""
    party_names = {p.name: [p.name, *p.aliases] for p in graph.parties}
    texts = {}
    for rel in graph.relationships:
        if rel.type == "PARTY_TO":
            names, prefer = party_names.get(rel.source, [rel.source]), ()
        elif rel.type == "GOVERNED_BY":
            names, prefer = _law_names(rel.target), LAW_WORDS
        else:
            continue
        text = naming_sentence(chunks.get(rel.chunk_id, ""), names, prefer)
        if text:
            texts[(rel.type, rel.source, rel.target)] = text
    return texts
