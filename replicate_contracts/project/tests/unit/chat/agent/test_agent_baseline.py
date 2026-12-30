"""The plain RAG baseline (spec 8.3): the same agent with search_chunks only.

Only the tools differ from GraphRAG: same model, same answer shape, same
source check, same rules for citing. Its prompt and its tool description name
no other tool, so it is never told about tools it does not have."""

from fake_clients import unused_clients
from fake_llm import ScriptedLLM, final
from langchain_core.messages import SystemMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from contract_graphrag.chat.agent.agent import ask, build_agent
from contract_graphrag.chat.agent.prompt import BASELINE_PROMPT, SYSTEM_PROMPT
from contract_graphrag.chat.agent.tools import build_baseline_tools, build_tools
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.chat.tools import TOOLS
from contract_graphrag.config import Settings

SETTINGS = Settings(_env_file=None, openai_api_key="k")
DEPS = unused_clients(SETTINGS)
OTHER_TOOLS = [f.__name__ for f in TOOLS if f.__name__ != "search_chunks"]


def json_schema(tool: BaseTool) -> dict:
    # LangChain types the schema loosely (a pydantic class, a v1 class or a dict); ours is a pydantic class.
    schema = tool.tool_call_schema
    assert isinstance(schema, type) and issubclass(schema, BaseModel)
    return schema.model_json_schema()


def test_the_baseline_has_only_search_chunks_with_the_same_arguments():
    (tool,) = build_baseline_tools(DEPS)
    graphrag = {t.name: t for t in build_tools(DEPS)}["search_chunks"]
    assert tool.name == "search_chunks"
    # Same arguments; only the description differs (next test).
    ours, theirs = (json_schema(t) for t in (tool, graphrag))
    assert ours["properties"] == theirs["properties"]
    assert ours.get("required") == theirs.get("required")


def test_its_tool_description_names_no_other_tool():
    (tool,) = build_baseline_tools(DEPS)
    assert not [name for name in OTHER_TOOLS if name in tool.description]
    assert "doc_id" in tool.description  # it can still search inside one contract


def test_its_prompt_names_no_other_tool_and_no_graph():
    assert not [name for name in OTHER_TOOLS if name in BASELINE_PROMPT]
    assert "graph" not in BASELINE_PROMPT.lower()
    assert len(BASELINE_PROMPT) <= 2_400


def test_its_prompt_keeps_the_rules_for_answering():
    # The rules on sources and "not found" are the same text as GraphRAG's,
    # so the two systems differ by their tools, not by how they answer.
    for rule in (
        "Use only what the tools returned in this conversation",
        "copied word for word from the text a tool returned",
        "say it was not found in the contracts, and give no sources",
        "Write company names as the tools write them",
    ):
        assert rule in " ".join(SYSTEM_PROMPT.split())
        assert rule in " ".join(BASELINE_PROMPT.split())


def test_the_llm_sees_the_baseline_prompt_and_one_tool():
    llm = ScriptedLLM(script=[final("Not found in the contracts.")])
    agent = build_agent(build_baseline_tools(DEPS), SETTINGS, model=llm, system_prompt=BASELINE_PROMPT)
    result = ask(agent, "What is the capital of France?", thread_id="t1", limits=DEFAULT_LIMITS)

    first = llm.sent[0][0]
    assert isinstance(first, SystemMessage) and first.content == BASELINE_PROMPT
    assert llm.tool_names == ["search_chunks"]
    assert result.answer == "Not found in the contracts." and result.sources == []
