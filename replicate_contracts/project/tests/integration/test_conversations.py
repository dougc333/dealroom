"""Phase 10 done-when: a client reads back a thread it wrote with POST /ask.

The real Postgres memory and the real routes, with a scripted LLM: no
OpenAI call, no cost. The thread is deleted when the test ends."""

import json
import uuid
from types import SimpleNamespace
from typing import cast

import pytest
from fake_llm import ScriptedLLM, call, final
from fastapi.testclient import TestClient
from langchain_core.tools import tool

from contract_graphrag.chat.agent.agent import build_agent
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.clients import Clients
from contract_graphrag.config import get_settings
from contract_graphrag.database import get_postgres_settings, open_checkpointer
from contract_graphrag.dependencies import get_clients
from contract_graphrag.main import create_app

pytestmark = pytest.mark.integration

CLAUSE = "Neither party may assign this Agreement without the other party's written consent."


@tool
def filter_contracts(party: str) -> str:
    """Count the contracts of a party."""
    return json.dumps({"count": 1, "contracts": [{"doc_id": "doc-1", "quotes": [{"chunk_id": "c1", "text": CLAUSE}]}]})


def test_a_client_reads_back_the_thread_it_wrote():
    thread = f"test-{uuid.uuid4()}"
    llm = ScriptedLLM(
        script=[
            call("filter_contracts", party="Excite"),
            final("One contract.", ("c1", "Neither party may assign this Agreement")),
            # The second answer cites a quote no tool returned: /ask drops it.
            final("It needs consent.", ("c1", "an invented sentence about consent")),
        ]
    )
    with open_checkpointer(get_postgres_settings()) as saver:
        agent = build_agent([filter_contracts], get_settings(), model=llm, checkpointer=saver)
        app = create_app()
        clients = cast(Clients, SimpleNamespace(agent=agent, saver=saver, limits=DEFAULT_LIMITS))
        app.dependency_overrides[get_clients] = lambda: clients
        api = TestClient(app)
        try:
            questions = ["How many contracts bind Excite?", "What does the clause require?"]
            replies = [api.post("/ask", json={"question": q, "thread_id": thread}).json() for q in questions]

            response = api.get(f"/conversations/{thread}")

            assert response.status_code == 200
            assert response.json() == {
                "thread_id": thread,
                "turns": [
                    {"question": q, "answer": r["answer"], "sources": r["sources"]}
                    for q, r in zip(questions, replies, strict=True)
                ],
            }
            assert len(replies[0]["sources"]) == 1  # kept by /ask, kept on read
            assert replies[1]["sources"] == []  # dropped by /ask, dropped on read
        finally:
            saver.delete_thread(thread)
