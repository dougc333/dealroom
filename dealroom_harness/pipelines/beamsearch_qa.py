"""Beam Search stage 1, `beamsearch_qa`: one beam answers its question, searching first.

Modeled on `email_qa.py` in assignment1-harness: retrieval runs before the first model call, so the model starts
with evidence in front of it. After that it is the shared search / read / conclude loop.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from dealroom_harness.pipelines.cross_doc_qa import _format_doc_window, _format_search_results, verify_cross_doc
from tools.file_numbers import FileNumbers, of_paths
from dealroom_harness.types import DocRecord, DocWindow, FindingRecord, LMCallable, SearchResult

DEFAULT_K = 6


def first_look(
    question: str,
    search_fn: Callable[..., List[SearchResult]],
    read_fn: Callable[..., DocWindow],
    *,
    query: str = "",
    doc_id: str = "",
    start_line: int = 1,
    files: Optional[FileNumbers] = None,
) -> Tuple[str, Set[str]]:
    """Return (evidence text, doc_ids it came from): the passage behind the lead, then BM25 results."""
    parts: List[str] = []
    seen: Set[str] = set()
    if doc_id:
        try:
            win = read_fn(doc_id, start_line)
            parts.append(_format_doc_window(win, files))
            seen.add(win["doc_id"])
        except Exception:
            pass  # the search below still gives the beam something to start from
    try:
        hits = [h for h in search_fn(query or question, DEFAULT_K) or [] if h["doc_id"] != doc_id]
    except Exception:
        hits = []
    if hits:
        parts.append(_format_search_results(hits, files))
        seen.update(h["doc_id"] for h in hits)
    return "\n\n".join(parts), seen


def answer_beamsearch_qa(
    question: str,
    search_fn: Callable[..., List[SearchResult]],
    read_fn: Callable[..., DocWindow],
    docs_by_id: Dict[str, DocRecord],
    lm: LMCallable,
    *,
    query: str = "",
    doc_id: str = "",
    start_line: int = 1,
    hop_budget: int = 2,
    baseline_context: str = "",
    search_first: bool = True,
    given: str = "",
    given_doc_ids: Sequence[str] = (),
) -> FindingRecord:
    """Investigate one beam's question. The first look does not use up any of `hop_budget`.

    `given` is text already known from `given_doc_ids` (notes, for example); it comes before the first look."""
    extra: Dict[str, Any] = {}
    if search_first:
        evidence, seen = first_look(question, search_fn, read_fn, query=query, doc_id=doc_id, start_line=start_line, files=of_paths(docs_by_id))
        extra = {"first_evidence": evidence, "first_doc_ids": seen}
    if given:
        extra = {
            "first_evidence": "\n\n".join(x for x in (given, extra.get("first_evidence", "")) if x),
            "first_doc_ids": {*given_doc_ids, *extra.get("first_doc_ids", ())},
        }
    return verify_cross_doc(
        question,
        search_fn,
        read_fn,
        docs_by_id,
        lm,
        hop_budget=hop_budget,
        baseline_context=baseline_context,
        **extra,
    )
