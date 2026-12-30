"""Cut a cleaned contract into chunks, one per section, with a size cap.

A chunk is the unit that gets embedded, stored in OpenArch and returned by
search. Cutting by contract section keeps each chunk about one subject.
"""

import re
from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid5

# Fixed namespace for chunk ids: the same (contract, position) always gives
# the same UUID, so ids stay stable across runs (the graph links facts to them).
CHUNK_NAMESPACE = uuid5(NAMESPACE_URL, "contract-graphrag/chunks")

# A Markdown heading: "# ARTICLE VIII INDEMNIFICATION" (one to six "#").
_MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")

# A top-level numbered section: an integer, a dot, a space, then a title in
# upper case. The title ends at the first word with a lower-case letter, so in
# "1. SPONSORSHIP ON THE WEBCRAWLER HEALTH CHANNEL a) Client will ..." it is
# "SPONSORSHIP ON THE WEBCRAWLER HEALTH CHANNEL". Sub-clauses such as "1.1"
# or "1.17." do not match: after the first number comes a digit, not a space.
# The title also ends before a sub-clause number on the same line, so in
# "16. MISCELLANEOUS 16.1 GOVERNING LAW." it is "MISCELLANEOUS".
_UPPER_WORD = r"(?!\d+\.\d)[A-Z0-9][^\sa-z]*(?=\s|$)"
_NUMBERED_HEADING = re.compile(rf"^(\d+)\.\s+({_UPPER_WORD}(?:\s+{_UPPER_WORD})*)")

# An attachment at the end of a contract: "EXHIBIT B", "# SCHEDULE A",
# "Exhibit A Severity Levels", "Schedule C-1". The identifier is a letter
# (optionally "-number") or a whole number. Excluded, as seen in the 30 CUAD
# contracts: SEC filing labels with a decimal ("Exhibit 10.26", first line of
# many filings) and mentions inside a sentence that happen to start a line,
# where a lower-case word or a comma/semicolon follows ("Exhibit A as amended
# from time to time", "Exhibit A, attached hereto"). Short English words are
# not identifiers ("SCHEDULE OF PAYMENTS", "# SCHEDULE TO Software License").
_NOT_IDENTIFIERS = r"(?:TO|OF|IN|ON|AT|BY|FOR|AND|THE|OR)\b"
_ATTACHMENT_HEADING = re.compile(
    # (?i:...) ignores case for the keyword only; the rest stays case-sensitive.
    r"^\s*#*\s*(?i:(EXHIBIT|SCHEDULE|ANNEX|APPENDIX|ATTACHMENT))\s+"
    rf"(?!{_NOT_IDENTIFIERS})"
    r"([A-Z]{1,3}(?:-\d+)?|\d+)\b"  # identifier, a whole word: A, B, C-1, 1, 2 ...
    r"(?!\.?\d)"  # not a decimal filing label such as 10.26 or 2.01
    r"(?![,;]|[.:]?\s+[a-z])"  # not followed by a comma, semicolon or lower-case word
)

# SEC filing labels at the top of a filing ("Exhibit 10.26", "# Exhibit 10.12",
# "Exhibit 28 (h) (1) (a) under Form N-1A"): never a section, even as "#".
_FILING_LABEL = re.compile(r"^\s*#*\s*(?i:exhibit)\s+\d+(?:\.\d|\s*\()")


@dataclass(frozen=True)
class Chunk:
    """One piece of a contract, ready to be embedded."""

    id: str  # stable UUID (see chunk_id)
    index: int  # position in the contract: 0, 1, 2, ...
    section: str | None  # section title, or None for text before the first one
    text: str


def chunk_id(contract_key: str, index: int) -> str:
    """Return the stable UUID of the chunk at this position of this contract."""
    return str(uuid5(CHUNK_NAMESPACE, f"{contract_key}:{index}"))


def _section_title(line: str) -> str | None:
    """Return the section title if this line starts a section, else None."""
    if _FILING_LABEL.match(line):
        return None
    # Checked first, so "# EXHIBIT B ..." gets the short title "EXHIBIT B".
    if match := _ATTACHMENT_HEADING.match(line):
        keyword, identifier = match.groups()
        return f"{keyword.upper()} {identifier.upper()}"
    if match := _MARKDOWN_HEADING.match(line):
        return match.group(1)
    if match := _NUMBERED_HEADING.match(line):
        number, title = match.groups()
        # Require a real word (two capitals in a row), not a lone letter.
        if re.search(r"[A-Z]{2}", title):
            return f"{number}. {title}"
    return None


def _split_into_sections(text: str) -> list[tuple[str | None, str]]:
    """Group the lines into (title, text) sections, dropping empty ones."""
    sections: list[tuple[str | None, str]] = []
    title: str | None = None  # text before the first heading has no title
    lines: list[str] = []

    def close_section() -> None:
        body = "\n".join(lines).strip()
        if body:  # blank sections (e.g. leading empty lines) produce nothing
            sections.append((title, body))

    for line in text.splitlines():
        new_title = _section_title(line)
        if new_title is not None:
            # A heading closes the current section and opens a new one,
            # which starts with the heading line itself.
            close_section()
            title, lines = new_title, [line]
        else:
            lines.append(line)
    close_section()
    return sections


def _split_long_text(text: str, max_chars: int, overlap: int) -> list[str]:
    """Cut text into windows of at most max_chars, each one starting with the
    last `overlap` characters of the previous one."""
    pieces = []
    start = 0
    while True:
        end = min(start + max_chars, len(text))
        if end < len(text):
            # Prefer to cut right after a paragraph break, as long as the
            # window stays at least half full.
            cut = text.rfind("\n\n", start + max_chars // 2, end)
            if cut != -1:
                end = cut + 2
        pieces.append(text[start:end])
        if end >= len(text):
            return pieces
        # Step back so the next window repeats the end of this one.
        start = end - overlap


def split_into_chunks(markdown: str, contract_key: str, max_chars: int = 3000, overlap: int = 300) -> list[Chunk]:
    """Cut a cleaned contract into chunks: one per section, long sections
    split into overlapping windows of at most max_chars characters."""
    # Each window advances by at least max_chars // 2 - overlap characters;
    # this guard keeps that positive, so the loop always ends.
    if overlap >= max_chars // 2:
        raise ValueError("overlap must be smaller than half of max_chars")

    chunks = []
    for title, body in _split_into_sections(markdown):
        for piece in _split_long_text(body, max_chars, overlap):
            index = len(chunks)  # numbering runs across the whole contract
            chunks.append(Chunk(chunk_id(contract_key, index), index, title, piece))
    return chunks
