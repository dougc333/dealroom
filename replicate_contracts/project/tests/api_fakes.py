"""Fakes for the API tests: no agent, no database, no cost."""

import json

from fastapi.testclient import TestClient

from contract_graphrag.chat.agent.agent import AgentAnswer, Source, ToolResult
from contract_graphrag.chat.dependencies import get_ask
from contract_graphrag.health.dependencies import get_checks
from contract_graphrag.main import create_app

CLAUSE = "Neither party may assign this Agreement, in whole or in part"
RESULT = ToolResult(
    tool="filter_contracts",
    content=json.dumps(
        {"count": 1, "contracts": [{"doc_id": "doc-1", "quotes": [{"chunk_id": "c1", "text": CLAUSE}]}]}
    ),
)


def answer(*sources: Source) -> AgentAnswer:
    return AgentAnswer(
        answer="One contract.", sources=list(sources), tool_calls=["filter_contracts"], tool_results=[RESULT]
    )


def ok():
    return None


def client(ask=None, **checks) -> TestClient:
    """The app with its dependencies replaced; the lifespan does not run (no
    `with`), so no connection is opened."""
    app = create_app()
    app.dependency_overrides[get_ask] = lambda: ask or (lambda question, thread_id: answer())
    app.dependency_overrides[get_checks] = lambda: checks or {"neo4j": ok, "openarch": ok, "postgres": ok}
    return TestClient(app, raise_server_exceptions=False)
