"""Clean the Markdown that LiteParse produces from CUAD contract PDFs.

Only layout noise is removed (code fences, page numbers, the SEC banner,
dash separators). Contract sentences are never rewritten, so quotes extracted
later can still be found word for word in the chunks.
"""

import re

# A line made only of a page number, e.g. "3". Page numbers start at 1, so a
# lone "0" is kept: it is table data (Vitamin Shoppe Exhibit C), not a page.
# Checked on the 30-contract subset, where every lone number from 1 up was a
# page number; check again before using this on more contracts.
_PAGE_NUMBER = re.compile(r"^\s*[1-9]\d*\s*$")

# Three or more line breaks in a row (blank lines may hold spaces or tabs).
_BLANK_RUN = re.compile(r"\n(?:[ \t]*\n){2,}")

# The SEC confidentiality banner repeated on every page of many CUAD filings,
# optionally preceded by the page number: "2 CONFIDENTIAL MATERIALS OMITTED ...",
# "WITH THE SECURITIES AND EXCHANGE COMMISSION.", "ASTERISKS DENOTE OMISSIONS."
_SEC_BANNER = re.compile(r"^\s*(\d+\s+)?(CONFIDENTIAL MATERIALS|WITH THE SECURITIES|ASTERISKS DENOTE)")

# A line made only of dashes and spaces, with at least three dashes:
# page separators ("-----") and signature underlines ("- ----------").
_DASH_LINE = re.compile(r"^[\s-]*-{3,}[\s-]*$")

# Underline markup around defined terms: <u>("Company")</u>.
_UNDERLINE_TAG = re.compile(r"</?u>")

# U+037E GREEK QUESTION MARK: LiteParse writes it in place of ";" in many CUAD
# PDFs (368 times in the subset). It looks identical but is another character,
# so quotes with a real ";" were not found in the chunks. Replaced one to one,
# not by a general Unicode normalization (NFKC), which would also rewrite the
# full-width punctuation of the Chinese contracts.
_GREEK_QUESTION_MARK = "\u037e"  # looks like ";" but is not


def _is_noise(line: str) -> bool:
    """Tell whether a line is layout noise rather than contract text."""
    return (
        line.startswith("```")  # code fence marker; the lines inside are kept
        or bool(_PAGE_NUMBER.match(line))
        or bool(_SEC_BANNER.match(line))
        or bool(_DASH_LINE.match(line))
    )


def clean_markdown(text: str) -> str:
    """Return the text without layout noise, contract sentences untouched."""
    # Keep every line that is not noise, in its original order.
    kept = [line for line in text.splitlines() if not _is_noise(line)]
    cleaned = "\n".join(kept)

    # Dropping noise lines leaves runs of blank lines; keep a single one.
    cleaned = _BLANK_RUN.sub("\n\n", cleaned)

    # Markdown escapes "*" as "\*"; restore the redaction marks "[*****]"
    # so the text matches the contract and the CUAD annotations.
    cleaned = cleaned.replace("\\*", "*")

    # Characters that differ from the contract text only in encoding or
    # markup: the look-alike semicolon and the underline tags.
    cleaned = cleaned.replace(_GREEK_QUESTION_MARK, ";")
    return _UNDERLINE_TAG.sub("", cleaned)
