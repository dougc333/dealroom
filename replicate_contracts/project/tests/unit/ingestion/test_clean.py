"""Tests for cleaning the Markdown that LiteParse produces from CUAD PDFs.

Each test feeds a small piece of text shaped like the real Vitamin Shoppe
output and checks one cleaning rule.
"""

from contract_graphrag.ingestion.clean import clean_markdown


def test_code_fences_are_removed_but_their_content_is_kept():
    # LiteParse wraps some real contract text in code fences.
    text = "```\n5. ADVERTISING ON THE EXCITE NETWORK\n```"
    cleaned = clean_markdown(text)
    assert "```" not in cleaned
    assert "5. ADVERTISING ON THE EXCITE NETWORK" in cleaned


def test_page_furniture_lines_are_removed():
    # Page numbers and the SEC confidentiality banner repeat on every page.
    text = (
        "Client may update\n"
        "\n"
        "2 CONFIDENTIAL MATERIALS OMITTED AND FILED SEPARATELY WITH THE SECURITIES AND EXCHANGE COMMISSION.\n"
        "\n"
        "ASTERISKS DENOTE OMISSIONS.\n"
        "\n"
        "3\n"
        "WITH THE SECURITIES AND EXCHANGE COMMISSION.\n"
        "\n"
        "this list in writing"
    )
    cleaned = clean_markdown(text)
    assert "CONFIDENTIAL" not in cleaned
    assert "SECURITIES AND EXCHANGE" not in cleaned
    assert "ASTERISKS DENOTE" not in cleaned
    # The lone page number "3" is gone; the contract sentence survives.
    assert "\n3\n" not in cleaned
    assert "Client may update" in cleaned
    assert "this list in writing" in cleaned


def test_dash_separators_are_removed():
    # Lines made only of dashes separate pages or underline signatures.
    text = "first paragraph\n\n-----\n\nsecond paragraph\n- ----------"
    cleaned = clean_markdown(text)
    assert "---" not in cleaned
    assert "first paragraph" in cleaned
    assert "second paragraph" in cleaned


def test_escaped_asterisks_are_restored():
    # Markdown escapes "*" as "\*"; the contract (and CUAD) says [*****].
    text = r"delivery of [\*\*\*\*\*] impressions"
    assert clean_markdown(text) == "delivery of [*****] impressions"


def test_lone_zero_in_a_table_is_kept():
    # Page numbers start at 1, so a lone "0" is table data (the Vitamin
    # Shoppe Exhibit C lists impression counts of 0), never a page number.
    text = "Excite Links\n0\n0\nExcite Links, subtotal"
    assert clean_markdown(text) == text


def test_runs_of_blank_lines_become_one():
    # Removing noise leaves several blank lines in a row; keep just one.
    text = "Client may update\n\n\n\n\nthis list in writing"
    assert clean_markdown(text) == "Client may update\n\nthis list in writing"


def test_ordinary_contract_text_is_unchanged():
    # Text with nothing to clean must come out exactly as it went in, so
    # quotes extracted later still match the chunk word for word.
    text = (
        "1. SPONSORSHIP ON THE WEBCRAWLER HEALTH CHANNEL a) Client will be "
        "promoted as the preferred and dominant reseller of Vitamins.\n"
        "\n"
        "b) The parties will cooperate in good faith."
    )
    assert clean_markdown(text) == text


def test_greek_question_mark_becomes_semicolon():
    # LiteParse writes U+037E GREEK QUESTION MARK, which looks like ";" but
    # is another character; quotes copied by the LLM (or CUAD) use ";".
    text = "without the prior written consent of the other Party; provided"  # noqa: RUF001 (the Greek question mark, on purpose)
    assert clean_markdown(text) == "without the prior written consent of the other Party; provided"


def test_underline_tags_are_removed():
    # Underlined terms come out wrapped in <u>...</u>; the words stay.
    text = 'the company set forth below <u>("Company")</u> (each, individually'
    assert clean_markdown(text) == 'the company set forth below ("Company") (each, individually'


def test_full_width_cjk_punctuation_is_kept():
    # Only U+037E is replaced: a general Unicode normalization (NFKC) would
    # also rewrite the full-width punctuation of the Chinese contracts (Leju).
    text = "Beijing Yisheng（北京）；Licensor"  # noqa: RUF001 (full-width punctuation, on purpose)
    assert clean_markdown(text) == text
