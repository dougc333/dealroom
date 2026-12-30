"""Clause texts sent with filter_contracts: long ones are cut, but what is
left must still be a word-for-word copy of the passage."""

from contract_graphrag.chat.tools.graph_tools import QUOTE_CHARS, short_quote
from contract_graphrag.graph_model.quotes import quote_in_chunk

LONG = (
    "Neither party may assign this Agreement, in whole or in part, without the other party's "
    "written consent (which will not be unreasonably withheld), except that no such consent "
    "will be required in connection with (i) a merger, reorganization or sale of all, or "
    "substantially all, of such party's assets or (ii) Excite's assignment and/or delegation "
    "of its rights and responsibilities hereunder to a wholly-owned subsidiary or joint venture."
)


def test_a_short_text_is_kept_whole():
    assert short_quote("Provider may not assign this Agreement.") == "Provider may not assign this Agreement."


def test_a_long_text_is_cut_at_a_word_and_stays_verbatim():
    cut = short_quote(LONG)
    assert len(cut) <= QUOTE_CHARS
    assert LONG.startswith(cut)  # a prefix: no word changed, nothing added
    assert LONG[len(cut)] == " "  # cut between two words, not inside one
    assert quote_in_chunk(cut, LONG)  # passes the same check as the answer's sources


def test_a_text_with_no_space_is_still_cut():
    # Review finding 8: with no space to cut at, the whole text came back.
    text = "x" * (QUOTE_CHARS + 100)
    assert short_quote(text) == "x" * QUOTE_CHARS
