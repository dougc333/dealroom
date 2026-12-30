"""The docstring of each tool is the description the LLM reads to choose it
(phase 5 turns it into the tool's JSON Schema). These checks keep it useful."""

import inspect

import pytest

from contract_graphrag.chat.tools import TOOLS

MAX_WORDS = 160  # every description is sent on every LLM call


def _llm_params(tool) -> list[str]:
    """The parameters the LLM fills: those before the `*` (clients come after)."""
    return [p.name for p in inspect.signature(tool).parameters.values() if p.kind is not inspect.Parameter.KEYWORD_ONLY]


def test_the_four_tools_of_the_spec():
    assert [t.__name__ for t in TOOLS] == [
        "search_chunks",
        "get_graph_context",
        "filter_contracts",
        "get_contract_details",
    ]


def docstring(tool) -> str:
    doc = inspect.getdoc(tool)
    assert doc is not None, f"{tool.__name__} has no docstring"
    return doc


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t.__name__)
def test_description_says_when_to_use_and_when_not(tool):
    doc = docstring(tool)
    assert "Use " in doc and "Do not use" in doc


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t.__name__)
def test_description_explains_every_parameter(tool):
    args = docstring(tool).split("Args:")[1]
    for name in _llm_params(tool):
        assert f"{name}:" in args, f"{tool.__name__}: parameter {name} is not described"


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t.__name__)
def test_description_is_short(tool):
    assert len(docstring(tool).split()) <= MAX_WORDS
