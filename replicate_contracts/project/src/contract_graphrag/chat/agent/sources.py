"""The source check: the LLM's sources are kept only if they can be proven.

The LLM writes each source as a chunk_id and a quote. It can invent a quote
or change a word while copying (both seen in the first real runs), so a
source is kept only when its quote is written, word for word, in the text a
tool returned for that same chunk_id in this conversation. The comparison is the
phase 2 one (quote_in_chunk): only spacing and line breaks may differ.
"""

import json

from pydantic import BaseModel

from contract_graphrag.chat.agent.agent import Source, ToolResult
from contract_graphrag.graph_model.quotes import quote_in_chunk


class CheckedSource(BaseModel):
    """A source as the API returns it (spec 6.2)."""

    doc_id: str
    chunk_id: str
    quote: str


def _passages(value, doc_id: str | None, found: dict[str, list[tuple[str, str | None]]]) -> None:
    """Collect every {"chunk_id", "text"} object of a tool's JSON, with the
    nearest doc_id around it: search chunks, contract clauses and
    filter_contracts quotes all have that shape."""
    if isinstance(value, dict):
        doc_id = value.get("doc_id", doc_id)
        if isinstance(value.get("chunk_id"), str) and isinstance(value.get("text"), str):
            found.setdefault(value["chunk_id"], []).append((value["text"], doc_id))
        for item in value.values():
            _passages(item, doc_id, found)
    elif isinstance(value, list):
        for item in value:
            _passages(item, doc_id, found)


MIN_QUOTE_WORDS = 3


def check_sources(sources: list[Source], tool_results: list[ToolResult]) -> tuple[list[CheckedSource], list[str]]:
    """The sources that hold, with their doc_id, and the reason for each one
    dropped (for the logs; the user never sees a dropped source)."""
    passages: dict[str, list[tuple[str, str | None]]] = {}
    for result in tool_results:
        try:
            _passages(json.loads(result.content), None, passages)
        except json.JSONDecodeError:
            continue  # an "Error: ..." answer holds no passage

    kept: list[CheckedSource] = []
    dropped: list[str] = []
    for source in sources:
        # One or two words ("Delaware", "of") are in many texts and prove nothing.
        if len(source.quote.split()) < MIN_QUOTE_WORDS:
            dropped.append(f"chunk {source.chunk_id}: quote too short to prove anything: {source.quote!r}")
            continue
        texts = passages.get(source.chunk_id)
        if not texts:
            dropped.append(f"chunk {source.chunk_id}: no tool returned its text in this conversation")
            continue
        docs = [doc_id for text, doc_id in texts if quote_in_chunk(source.quote, text)]
        if not docs:
            dropped.append(f"chunk {source.chunk_id}: quote not found word for word: {source.quote[:80]!r}")
            continue
        if docs[0] is None:  # every tool shape carries a doc_id; this guards a new one
            dropped.append(f"chunk {source.chunk_id}: no contract around its text")
            continue
        checked = CheckedSource(doc_id=docs[0], chunk_id=source.chunk_id, quote=source.quote)
        if checked not in kept:  # the same source twice is listed once
            kept.append(checked)
    return kept, dropped


UNVERIFIED = "\n\n(The sources given for this answer could not be verified, so none is shown.)"


def shown_answer(answer: str, sources: list[Source], kept: list[CheckedSource]) -> str:
    """The answer as the client reads it: when the LLM gave sources and none
    of them holds, the answer says so (spec 6.2). /ask and GET /conversations
    both build it here, so a turn read back is the one the client was sent."""
    return answer + (UNVERIFIED if sources and not kept else "")
