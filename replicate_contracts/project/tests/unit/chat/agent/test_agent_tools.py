"""The phase 4 functions as LangChain tools: the LLM sees only its own
arguments, reads the docstring, gets JSON back, and reads input errors as
text. No network: the clients are never called here."""

import inspect
import json

import pytest
from fake_clients import unused_clients
from pydantic import BaseModel

from contract_graphrag.chat.agent.tools import as_json, build_tools
from contract_graphrag.chat.tools import TOOLS, graph_tools, text_tools
from contract_graphrag.chat.tools.inputs import ToolInputError

DEPS = unused_clients()


def schema(tool) -> dict:
    return tool.tool_call_schema.model_json_schema()


def test_one_tool_per_function_with_the_same_name():
    assert [t.name for t in build_tools(DEPS)] == [f.__name__ for f in TOOLS]


def test_the_llm_sees_only_its_own_arguments():
    tools = {t.name: t for t in build_tools(DEPS)}
    assert list(schema(tools["filter_contracts"])["properties"]) == [
        "party",
        "clause_category",
        "side",
        "jurisdiction",
        "expires_before",
        "expires_after",
        "limit",
    ]
    assert list(schema(tools["search_chunks"])["properties"]) == ["query", "k", "doc_id"]
    assert schema(tools["get_contract_details"])["required"] == ["doc_id"]
    for tool in tools.values():
        assert not {"driver", "oa", "openai_client", "settings"} & set(schema(tool)["properties"])


def test_the_description_is_the_docstring():
    # Without the code's indentation: the LLM reads plain lines.
    for tool, function in zip(build_tools(DEPS), TOOLS, strict=True):
        assert function.__doc__ is not None
        assert tool.description == inspect.cleandoc(function.__doc__)


class Answer(BaseModel):
    party: str
    count: int


def test_the_answer_is_the_json_of_the_model():
    assert json.loads(as_json(lambda: Answer(party="Excite, Inc.", count=3))) == {"party": "Excite, Inc.", "count": 3}


def test_an_input_error_is_text_the_llm_can_read():
    def call() -> Answer:
        raise ToolInputError("Unknown party 'Exite'. Closest names: Excite, Inc.")

    assert as_json(call) == "Error: Unknown party 'Exite'. Closest names: Excite, Inc."


def test_any_other_error_is_not_hidden():
    def call() -> Answer:
        raise RuntimeError("Neo4j is down")

    with pytest.raises(RuntimeError, match="Neo4j is down"):
        as_json(call)


def test_the_bound_client_reaches_the_function(monkeypatch):
    # The closure calls the phase 4 function by its module, at call time.
    seen = {}

    def details(doc_id, *, driver):
        seen["driver"] = driver
        return Answer(party=doc_id, count=1)

    monkeypatch.setattr(graph_tools, "get_contract_details", details)
    tools = {t.name: t for t in build_tools(DEPS)}
    tools["get_contract_details"].invoke({"doc_id": "d1"})
    assert seen["driver"] is DEPS.driver


# One call per tool, each argument with its own value (none of them the
# default), so a value handed to the wrong parameter shows up.
CALLS = {
    "get_graph_context": (graph_tools, {"chunk_ids": ["c1", "c2"], "hops": 1}),
    "filter_contracts": (
        graph_tools,
        {
            "party": "Excite, Inc.",
            "clause_category": "Exclusivity",
            "side": "binds",
            "jurisdiction": "Delaware",
            "expires_before": "2030-01-01",
            "expires_after": "2020-01-01",
            "limit": 7,
        },
    ),
    "get_contract_details": (graph_tools, {"doc_id": "d1"}),
    "search_chunks": (text_tools, {"query": "termination notice", "k": 3, "doc_id": "d1"}),
}


@pytest.mark.parametrize("name", list(CALLS))
def test_each_argument_reaches_the_parameter_of_its_name(monkeypatch, name):
    module, arguments = CALLS[name]
    real = getattr(module, name)
    seen = {}

    def record(*args, **kwargs):
        # bind() names each value as the real function would receive it,
        # whether the tool passed it by position or by name.
        seen.update(inspect.signature(real).bind(*args, **kwargs).arguments)
        return Answer(party="x", count=1)

    monkeypatch.setattr(module, name, record)
    tool = {t.name: t for t in build_tools(DEPS)}[name]
    tool.invoke(arguments)
    assert {key: seen[key] for key in arguments} == arguments
