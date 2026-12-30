"""Reading a saved conversation back: the scripted agent writes a thread in
LangGraph's in-memory checkpointer, the repository reads it. No network."""

from fake_llm import ScriptedLLM, call, final
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from contract_graphrag.chat.agent.agent import ask, build_agent
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.config import Settings
from contract_graphrag.conversations.repository import messages

SETTINGS = Settings(_env_file=None, openai_api_key="k")


@tool
def filter_contracts(party: str) -> str:
    """Count the contracts of a party."""
    return '{"count": 3}'


def test_a_saved_thread_is_read_back_as_its_messages():
    llm = ScriptedLLM(script=[call("filter_contracts", party="Excite"), final("Three contracts.")])
    agent = build_agent([filter_contracts], SETTINGS, model=llm, checkpointer=InMemorySaver())
    ask(agent, "How many contracts bind Excite?", thread_id="t1", limits=DEFAULT_LIMITS)

    saved = messages(agent, "t1")

    assert saved is not None
    # The question, the tool call, the tool's answer, the final answer.
    assert [type(m) for m in saved] == [HumanMessage, AIMessage, ToolMessage, AIMessage]
    assert saved[0].content == "How many contracts bind Excite?"
    assert saved[2].content == '{"count": 3}'


def test_a_thread_with_nothing_saved_is_none():
    agent = build_agent([], SETTINGS, model=ScriptedLLM(script=[]), checkpointer=InMemorySaver())
    assert messages(agent, "never-asked") is None
