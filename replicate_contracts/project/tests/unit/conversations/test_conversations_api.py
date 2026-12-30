"""GET /conversations/{thread_id} (spec 6.4). Only the lifespan's clients are
replaced: the dependency, the repository and the service run for real, on
an agent with a scripted LLM and an in-memory checkpointer. No network."""

from types import SimpleNamespace
from typing import cast

import httpx2  # the HTTP library the openai SDK uses; its errors take its Request
import openai
import psycopg
from fake_llm import ScriptedLLM, final
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from contract_graphrag.chat.agent.agent import ask, build_agent
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.clients import Clients
from contract_graphrag.config import Settings
from contract_graphrag.dependencies import get_clients
from contract_graphrag.main import create_app

SETTINGS = Settings(_env_file=None, openai_api_key="k")


class FakeSaver:
    def __init__(self):
        self.tables_ensured = False

    def ensure_tables(self):
        self.tables_ensured = True


def client_for(agent, saver=None) -> TestClient:
    app = create_app()
    clients = cast(Clients, SimpleNamespace(agent=agent, saver=saver or FakeSaver(), limits=DEFAULT_LIMITS))
    app.dependency_overrides[get_clients] = lambda: clients
    return TestClient(app, raise_server_exceptions=False)


def agent_with_one_thread():
    llm = ScriptedLLM(script=[final("Not found in the contracts.")])
    agent = build_agent([], SETTINGS, model=llm, checkpointer=InMemorySaver())
    ask(agent, "What is the capital of France?", thread_id="t1", limits=DEFAULT_LIMITS)
    return agent


def test_a_saved_thread_comes_back_as_turns():
    saver = FakeSaver()
    response = client_for(agent_with_one_thread(), saver).get("/conversations/t1")
    assert response.status_code == 200
    assert response.json() == {
        "thread_id": "t1",
        "turns": [
            {"question": "What is the capital of France?", "answer": "Not found in the contracts.", "sources": []}
        ],
    }
    assert saver.tables_ensured  # Postgres may have come up after the API


def test_a_thread_id_with_a_slash_is_read_back():
    # Phase 10 review finding 2: POST /ask takes any thread_id, so a client
    # may write "user/42" and must be able to read it back.
    llm = ScriptedLLM(script=[final("Not found in the contracts.")])
    agent = build_agent([], SETTINGS, model=llm, checkpointer=InMemorySaver())
    ask(agent, "What is the capital of France?", thread_id="user/42", limits=DEFAULT_LIMITS)
    response = client_for(agent).get("/conversations/user/42")
    assert response.status_code == 200
    assert response.json()["thread_id"] == "user/42"


class DownLLM(ScriptedLLM):
    """An LLM whose API cannot be reached."""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise openai.APIConnectionError(request=httpx2.Request("POST", "https://api.openai.com"))


def test_a_question_that_got_a_503_comes_back_with_no_answer():
    # Phase 10 review finding 3: the question is saved before the LLM runs.
    agent = build_agent([], SETTINGS, model=DownLLM(script=[]), checkpointer=InMemorySaver())
    api = client_for(agent)
    assert api.post("/ask", json={"question": "How many?", "thread_id": "t1"}).status_code == 503
    assert api.get("/conversations/t1").json()["turns"] == [{"question": "How many?", "answer": None, "sources": []}]


def test_a_thread_with_nothing_saved_is_404():
    response = client_for(agent_with_one_thread()).get("/conversations/never-asked")
    assert response.status_code == 404
    assert "never-asked" in response.json()["detail"]


def test_postgres_down_is_503():
    def get_state(config):
        raise psycopg.OperationalError("connection refused")

    response = client_for(SimpleNamespace(get_state=get_state)).get("/conversations/t1")
    assert response.status_code == 503
