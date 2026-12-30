"""The system prompt: sent first in every LLM call (never saved in the
conversation), so it stays short and keeps the rules the answer depends on."""

from contract_graphrag.chat.agent.prompt import SYSTEM_PROMPT
from contract_graphrag.chat.tools import TOOLS


def test_it_is_short():
    # It travels with every step of every question: about 4 characters a token.
    assert len(SYSTEM_PROMPT) <= 2_400


def test_it_names_every_tool():
    for tool in TOOLS:
        assert tool.__name__ in SYSTEM_PROMPT


def test_it_says_how_to_cite():
    text = SYSTEM_PROMPT.lower()
    assert "word for word" in text  # the quote is checked against the tool results
    assert "chunk_id" in text
    assert "only" in text and "tool" in text  # cite only what a tool returned


def test_it_says_what_to_do_when_nothing_is_found():
    assert "not found" in SYSTEM_PROMPT.lower()


def test_it_says_to_quote_the_quotes_and_name_parties_as_the_tools_do():
    text = SYSTEM_PROMPT.lower()
    # Task 10: with a law or party filter the agent quoted a bare "Delaware";
    # filter_contracts now returns the sentence naming them, in quotes.
    assert "filter_contracts returns quotes" in text
    # Task 10: asked about "Exite", it answered "Exite, Inc." after the tool said "Excite, Inc.".
    assert "as the tools write them" in text


def test_it_says_to_search_inside_the_contract_the_question_names():
    text = SYSTEM_PROMPT.lower()
    # Task 10: "the Vitamin Shoppe agreement" was answered with the same
    # sentence from the CyberShop contract: two Excite contracts share it.
    assert "doc_id first" in text
    # A second run added a guessed clause_category to that first filter and found nothing.
    assert "party only" in text
    assert "the one the question names" in text
