"""What the LLM receives for each tool (name, description, JSON Schema) is
pinned in tests/fixtures/tool_schemas.json. It was written from the phase 5
`_as_tool` before phase 9 replaced it with `@tool`: any change to what the
LLM reads must show up here as a diff, on purpose."""

import json

from fake_clients import unused_clients
from paths import FIXTURES

from contract_graphrag.chat.agent.tools import build_baseline_tools, build_tools

SNAPSHOT = FIXTURES / "tool_schemas.json"
DEPS = unused_clients()


def view(tools) -> list[dict]:
    return [
        {"name": t.name, "description": t.description, "schema": t.tool_call_schema.model_json_schema()} for t in tools
    ]


def test_the_llm_reads_the_same_tools():
    expected = json.loads(SNAPSHOT.read_text())
    assert view(build_tools(DEPS)) == expected["agent"]
    assert view(build_baseline_tools(DEPS)) == expected["baseline"]
