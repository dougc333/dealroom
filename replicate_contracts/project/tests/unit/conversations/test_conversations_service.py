"""Saved messages → the turns a client reads: each question with the answer
and sources POST /ask gave. The messages are written here by hand, in the
shape the agent saves them."""

import json

from fake_llm import final
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from contract_graphrag.chat.agent.sources import UNVERIFIED
from contract_graphrag.conversations.service import turns

CHUNK = "c1"
CLAUSE = "Neither party may assign this Agreement without the other party's written consent."
QUOTE = "Neither party may assign this Agreement"


def tool_round(call_id: str) -> list:
    """The agent calls filter_contracts and reads one contract with its clause."""
    result = {"count": 1, "contracts": [{"doc_id": "doc-1", "quotes": [{"chunk_id": CHUNK, "text": CLAUSE}]}]}
    return [
        AIMessage(content="", tool_calls=[{"name": "filter_contracts", "args": {"party": "Excite"}, "id": call_id}]),
        ToolMessage(content=json.dumps(result), name="filter_contracts", tool_call_id=call_id),
    ]


def test_one_question_with_its_answer_and_checked_source():
    [turn] = turns([HumanMessage("How many?"), *tool_round("1"), final("One contract.", (CHUNK, QUOTE))])
    assert turn.question == "How many?"
    assert turn.answer == "One contract."
    assert [(s.doc_id, s.chunk_id, s.quote) for s in turn.sources] == [("doc-1", CHUNK, QUOTE)]


def test_turns_come_in_the_order_they_were_asked():
    saved = [
        HumanMessage("How many?"),
        *tool_round("1"),
        final("One contract."),
        HumanMessage("Under which law?"),
        final("Not found in the contracts."),
    ]
    assert [(t.question, t.answer) for t in turns(saved)] == [
        ("How many?", "One contract."),
        ("Under which law?", "Not found in the contracts."),
    ]


def test_a_later_answer_may_cite_what_an_earlier_question_read():
    # The /ask rule (phase 5, review finding 5): sources are checked against
    # what the tools returned in the whole conversation so far.
    saved = [
        HumanMessage("How many?"),
        *tool_round("1"),
        final("One contract."),
        HumanMessage("Quote the clause."),
        final("It restricts assignment.", (CHUNK, QUOTE)),
    ]
    assert [s.quote for s in turns(saved)[1].sources] == [QUOTE]


def test_a_question_the_agent_stopped_on_has_no_answer():
    # Out of steps or time (504): the tool call was saved, no final answer.
    [turn] = turns([HumanMessage("How many?"), *tool_round("1")])
    assert turn.question == "How many?"
    assert turn.answer is None
    assert turn.sources == []


def test_an_answer_whose_sources_all_fail_says_so():
    saved = [HumanMessage("How many?"), *tool_round("1"), final("One contract.", (CHUNK, "an invented sentence here"))]
    [turn] = turns(saved)
    assert turn.answer == "One contract." + UNVERIFIED
    assert turn.sources == []
