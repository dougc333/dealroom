"""The agent loop with a scripted LLM: no key, no network, no cost. The real
LLM runs in tests/integration/test_agent.py."""

import json

from fake_clients import unused_clients
from fake_llm import ScriptedLLM, call, final
from langchain_core.messages import SystemMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from contract_graphrag.chat.agent.agent import ask, build_agent
from contract_graphrag.chat.agent.prompt import SYSTEM_PROMPT
from contract_graphrag.chat.agent.sources import check_sources
from contract_graphrag.chat.agent.tools import as_json, build_tools
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.config import Settings

SETTINGS = Settings(_env_file=None, openai_api_key="k")


class Count(BaseModel):
    count: int
    chunk_ids: list[str]


@tool
def filter_contracts(party: str) -> str:
    """Count the contracts of a party."""
    return as_json(lambda: Count(count=3, chunk_ids=["c1"]))


def make(script, checkpointer=None, tools=None):
    llm = ScriptedLLM(script=script)
    return llm, build_agent(tools or [filter_contracts], SETTINGS, model=llm, checkpointer=checkpointer)


def test_one_tool_round_then_the_answer():
    _llm, agent = make(
        [call("filter_contracts", party="Excite"), final("Three contracts.", ("c1", "Neither party may assign"))]
    )
    result = ask(agent, "How many contracts bind Excite?", thread_id="t1", limits=DEFAULT_LIMITS)

    assert result.answer == "Three contracts."
    assert [(s.chunk_id, s.quote) for s in result.sources] == [("c1", "Neither party may assign")]
    assert result.tool_calls == ["filter_contracts"]  # the path, in order
    assert [r.tool for r in result.tool_results] == ["filter_contracts"]
    assert json.loads(result.tool_results[0].content) == {"count": 3, "chunk_ids": ["c1"]}


def test_the_llm_sees_our_prompt_and_only_our_tools():
    clients = unused_clients(SETTINGS)
    llm = ScriptedLLM(script=[final("Not found in the contracts.")])
    agent = build_agent(build_tools(clients), SETTINGS, model=llm)
    ask(agent, "What is the capital of France?", thread_id="t1", limits=DEFAULT_LIMITS)

    first = llm.sent[0][0]
    assert isinstance(first, SystemMessage) and first.content == SYSTEM_PROMPT
    # Deep Agents' own tools (files, sub-agents) are hidden: the 4 tools only.
    assert sorted(llm.tool_names) == sorted(
        ["search_chunks", "get_graph_context", "filter_contracts", "get_contract_details"]
    )


def test_tool_calls_are_this_questions_and_tool_results_the_threads():
    llm, agent = make(
        [call("filter_contracts", party="Excite"), final("Three contracts."), final("Two of them.")],
        checkpointer=InMemorySaver(),
    )
    ask(agent, "How many contracts bind Excite?", thread_id="t1", limits=DEFAULT_LIMITS)
    second = ask(agent, "And under New York law?", thread_id="t1", limits=DEFAULT_LIMITS)

    assert second.answer == "Two of them."
    # The path is this question's; the results to check sources against are
    # the whole thread's, which the LLM still sees (review finding 5).
    assert second.tool_calls == [] and [r.tool for r in second.tool_results] == ["filter_contracts"]
    # The memory: the second call to the LLM carried the first question.
    assert "How many contracts bind Excite?" in [m.content for m in llm.sent[2]]


class Passage(BaseModel):
    doc_id: str
    chunk_id: str
    text: str


@tool
def read_clause(doc_id: str) -> str:
    """Read a clause."""
    return as_json(lambda: Passage(doc_id=doc_id, chunk_id="c1", text="Neither party may assign this Agreement."))


def test_a_follow_up_may_cite_a_tool_result_of_an_earlier_question():
    # Review finding 5: the prompt says "what the tools returned in this
    # conversation", but only this question's results were checked, so a
    # source read in the first question was dropped in the second.
    _, agent = make(
        [
            call("read_clause", doc_id="d1"),
            final("It restricts assignment.", ("c1", "Neither party may assign")),
            final("Yes, without consent.", ("c1", "Neither party may assign")),
        ],
        checkpointer=InMemorySaver(),
        tools=[read_clause],
    )
    ask(agent, "What does the assignment clause say?", thread_id="t1", limits=DEFAULT_LIMITS)
    second = ask(agent, "Is that a restriction?", thread_id="t1", limits=DEFAULT_LIMITS)

    assert second.tool_calls == []  # nothing called in this question
    kept, dropped = check_sources(second.sources, second.tool_results)
    assert [(s.doc_id, s.chunk_id) for s in kept] == [("d1", "c1")] and dropped == []
