"""The app as a whole: start-up (lifespan), the dependencies, the 500 handler,
the wiring of the tools."""

from contextlib import contextmanager
from types import SimpleNamespace
from typing import cast

import httpx2
from api_fakes import client
from fastapi.testclient import TestClient
from neo4j import Driver
from neo4j.exceptions import ServiceUnavailable

from contract_graphrag import clients
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.clients import embeddings_client, tool_clients
from contract_graphrag.config import Settings
from contract_graphrag.main import create_app
from contract_graphrag.neo4j_db.client import TimedDriver
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.vector_store import OpenArchVectorStore


def test_any_other_error_is_500_with_no_detail():
    def ask(question, thread_id):
        raise KeyError("structured_response")

    response = client(ask).post("/ask", json={"question": "Which contracts?"})
    assert response.status_code == 500
    assert "structured_response" not in response.text  # details go to the logs only


def test_the_embeddings_client_has_the_same_limit():
    client_ = embeddings_client(Settings(_env_file=None, openai_api_key="k"), timeout_s=7, http=httpx2.Client())
    assert client_.max_retries == 0 and client_.timeout == 7


def test_the_tools_get_the_driver_with_the_query_time_limit():
    # Review finding 2 (phase 7): the API must hand the tools the timed driver,
    # not the plain one; a stuck graph query then ends as GraphQueryTimeout.
    settings = Settings(_env_file=None, openai_api_key="k")
    plain_driver = cast(Driver, object())  # stand-ins: never called here
    oa = cast(OpenArchClient, "oa")
    clients = tool_clients(
        plain_driver, oa=oa, settings=settings, query_timeout_s=3, limits=DEFAULT_LIMITS, http=httpx2.Client()
    )
    assert isinstance(clients.driver, TimedDriver)
    assert clients.driver.timeout_s == 3
    assert (
        isinstance(clients.store, OpenArchVectorStore)
        and clients.settings is settings
        and clients.openai_client.max_retries == 0
    )


# The lifespan runs only when the client is used in a `with` block, as uvicorn
# runs it at start-up.


def test_the_lifespan_opens_the_clients_and_closes_them(monkeypatch):
    events = []
    opened = object()

    @contextmanager
    def fake_open_clients():
        events.append("opened")
        yield opened
        events.append("closed")

    monkeypatch.setattr(clients, "open_clients", fake_open_clients)
    app = create_app()
    assert events == []  # nothing opens before start-up
    with TestClient(app):
        assert events == ["opened"]
        assert app.state.clients is opened
    assert events == ["opened", "closed"]


class FakePool:
    @contextmanager
    def connection(self, timeout):
        yield SimpleNamespace(execute=lambda query: None)


def test_health_checks_the_clients_the_lifespan_opened(monkeypatch):
    # No override: GET /health goes through get_clients and get_checks.
    def neo4j_down():
        raise ServiceUnavailable("Unable to connect")

    opened = SimpleNamespace(
        driver=SimpleNamespace(verify_connectivity=neo4j_down),
        openarch=SimpleNamespace(ping=lambda: None),
        saver=SimpleNamespace(conn=FakePool(), ensure_tables=lambda: None),
    )

    @contextmanager
    def fake_open_clients():
        yield opened

    monkeypatch.setattr(clients, "open_clients", fake_open_clients)
    with TestClient(create_app()) as started:
        response = started.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "down", "neo4j": "down", "openarch": "ok", "postgres": "ok"}
