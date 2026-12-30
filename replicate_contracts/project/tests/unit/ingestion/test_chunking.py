"""Tests for cutting a cleaned contract into chunks.

Each test uses a small hand-written text shaped like the real CUAD output.
"""

import uuid
from itertools import pairwise

from contract_graphrag.ingestion.chunking import split_into_chunks


def test_splits_on_numbered_sections():
    text = (
        # Text before the first section (title, parties, recitals).
        "SPONSORSHIP AGREEMENT This agreement is entered into by Excite and Client.\n"
        "\n"
        # Real CUAD shape: the section title is glued to its first clause.
        "1. SPONSORSHIP ON THE WEBCRAWLER HEALTH CHANNEL a) Client will be promoted.\n"
        "\n"
        "2. FEES; REVENUE SHARE\n"
        "Client will pay Excite the fees.\n"
    )
    chunks = split_into_chunks(text, contract_key="test")
    # The preamble is a chunk of its own, with no section title.
    assert [c.section for c in chunks] == [
        None,
        "1. SPONSORSHIP ON THE WEBCRAWLER HEALTH CHANNEL",
        "2. FEES; REVENUE SHARE",
    ]
    # Each section's text starts with its own heading line.
    assert chunks[1].text.startswith("1. SPONSORSHIP")
    assert "Client will pay Excite the fees." in chunks[2].text


def test_subclauses_stay_inside_their_section():
    # "1.1", "1.17." and "a)" are parts of section 1, not new sections.
    text = (
        "1. TERM\n"
        "1.1 The term is one year.\n"
        "\n"
        "1.17. ONLINE COMMUNITY shall mean a forum.\n"
        "\n"
        "a) Either party may renew.\n"
    )
    chunks = split_into_chunks(text, contract_key="test")
    assert len(chunks) == 1
    assert chunks[0].section == "1. TERM"


def test_title_stops_at_the_first_subclause_number():
    # Real CUAD shapes: the first sub-clause follows the section title on the
    # same line, also in upper case. The title must not swallow it.
    text = (
        "16. MISCELLANEOUS 16.1 GOVERNING LAW. This Agreement shall be governed by the laws.\n"
        "\n"
        "9. DISCLAIMER OF WARRANTY 9.1. DISCLAIMER OF WARRANTIES. EXCEPT AS SET FORTH HEREIN\n"
    )
    chunks = split_into_chunks(text, contract_key="test")
    assert [c.section for c in chunks] == ["16. MISCELLANEOUS", "9. DISCLAIMER OF WARRANTY"]


def test_markdown_headings_also_start_sections():
    # Some contracts (Leju) come out of LiteParse with "#" headings.
    text = "# ARTICLE I DEFINITIONS\nTerms used in this Agreement.\n\n# ARTICLE II TERM\nThe term is one year.\n"
    chunks = split_into_chunks(text, contract_key="test")
    assert [c.section for c in chunks] == ["ARTICLE I DEFINITIONS", "ARTICLE II TERM"]


def test_long_section_is_capped_with_overlap():
    # One section of about 7,000 characters, made of short paragraphs.
    paragraphs = [f"Paragraph {i} of the long clause. " * 4 for i in range(55)]
    text = "1. LONG CLAUSE\n" + "\n\n".join(paragraphs)
    assert len(text) > 7_000

    chunks = split_into_chunks(text, contract_key="test", max_chars=3000, overlap=300)
    assert len(chunks) >= 3
    # No chunk is longer than the cap, and all keep the section title.
    assert all(len(c.text) <= 3000 for c in chunks)
    assert all(c.section == "1. LONG CLAUSE" for c in chunks)
    # Each chunk starts with the last 300 characters of the previous one.
    for prev, nxt in pairwise(chunks):
        assert nxt.text[:300] == prev.text[-300:]


def test_ids_are_stable_and_no_chunk_is_empty():
    # Leading blank lines must not produce an empty preamble chunk.
    text = "\n\n\n1. TERM\nOne year.\n\n2. FEES\nTen dollars.\n"
    first = split_into_chunks(text, contract_key="vitaminshoppe")
    second = split_into_chunks(text, contract_key="vitaminshoppe")

    # Same input, same ids: the graph (phase 2) links facts to these ids.
    assert [c.id for c in first] == [c.id for c in second]
    # Every id is a valid UUID (OpenArch keeps UUID ids as they are).
    for c in first:
        uuid.UUID(c.id)
    # Positions are 0, 1, 2, ... and no chunk is blank.
    assert [c.index for c in first] == list(range(len(first)))
    assert all(c.text.strip() for c in first)
    # Another contract with the same text gets different ids.
    other = split_into_chunks(text, contract_key="netgrocer")
    assert {c.id for c in first}.isdisjoint(c.id for c in other)


def test_attachments_start_sections_but_filing_labels_do_not():
    text = (
        "Exhibit 10.26\n"  # SEC filing label: not a section
        "SPONSORSHIP AGREEMENT between Excite and Client.\n"
        "\n"
        "1. TERM\nOne year.\n"
        "\n"
        "EXHIBIT A Severity Levels\nLevel 1 means down.\n"
        "\n"
        "# SCHEDULE C-1\nPrices.\n"
    )
    chunks = split_into_chunks(text, contract_key="test")
    assert [c.section for c in chunks] == [None, "1. TERM", "EXHIBIT A", "SCHEDULE C-1"]


def test_words_and_mentions_are_not_attachment_identifiers():
    text = (
        "1. TERM\n"
        # Mentions inside a sentence that happen to start a line.
        "Exhibit A, attached hereto, lists the prices.\n"
        "Exhibit A; the Licensee shall pay.\n"
        "\n"
        # An English word after the keyword is not an identifier like A or B.
        "SCHEDULE OF PAYMENTS\nTen dollars.\n"
        "\n"
        "# SCHEDULE TO Software License Agreement\nTerms.\n"
        "\n"
        # The identifier is a whole word: not "ABC" out of "ABCD".
        "EXHIBIT ABCD\nText.\n"
    )
    sections = [c.section for c in split_into_chunks(text, contract_key="test")]
    assert sections == ["1. TERM", "SCHEDULE TO Software License Agreement"]


def test_long_text_without_paragraph_breaks_is_still_capped():
    # No blank line to cut at: the text is cut hard at the cap.
    text = "1. LONG CLAUSE\n" + "word " * 1400  # about 7,000 characters
    chunks = split_into_chunks(text, contract_key="test", max_chars=3000, overlap=300)
    assert len(chunks) == 3
    assert all(len(c.text) <= 3000 for c in chunks)
    for prev, nxt in pairwise(chunks):
        assert nxt.text[:300] == prev.text[-300:]
