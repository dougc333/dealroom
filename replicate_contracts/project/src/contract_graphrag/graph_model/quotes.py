"""Verbatim-quote check: is the LLM's proof really written in its chunk?

What: every fact the extraction LLM returns carries a quote copied from the
chunk. quote_in_chunk answers whether that quote is in the chunk text.

Why: the quote is what a user will be shown as the source of an answer. A
paraphrased or invented quote (or one from another chunk) would cite words
that are not there, so the fact is dropped (spec 2, "Provenance"). Only
whitespace is forgiven: PDF text breaks lines mid-sentence and the LLM, like
CUAD, usually copies without those breaks. Case, punctuation and quote marks
must match, so a changed word or a look-alike character fails.
"""

import re

_WHITESPACE = re.compile(r"\s+")


def _collapse_whitespace(text: str) -> str:
    """Every run of spaces, tabs or line breaks becomes one space; ends trimmed."""
    return _WHITESPACE.sub(" ", text).strip()


def quote_in_chunk(quote: str, chunk_text: str) -> bool:
    """True when the quote is written in the chunk, whitespace aside.

    An empty or whitespace-only quote is False: it would be found in any
    text and prove nothing.
    """
    needle = _collapse_whitespace(quote)
    return bool(needle) and needle in _collapse_whitespace(chunk_text)
