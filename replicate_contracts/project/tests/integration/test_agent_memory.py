"""Conversation memory in the real Postgres, with the scripted LLM: no
OpenAI call, no cost. Each test uses its own thread_id and deletes it."""

import uuid
from typing import cast

import psycopg
import pytest
from fake_llm import ScriptedLLM, final
from langgraph.checkpoint.serde import jsonplus
from psycopg_pool import ConnectionPool

from contract_graphrag.chat.agent.agent import ask, build_agent
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.config import get_settings
from contract_graphrag.database import get_postgres_settings, open_checkpointer, ping_postgres

pytestmark = pytest.mark.integration


@pytest.fixture
def thread():
    thread_id = f"test-{uuid.uuid4()}"
    yield thread_id
    with open_checkpointer(get_postgres_settings()) as saver:
        saver.delete_thread(thread_id)


def contents(call) -> list[str]:
    return [m.content for m in call]


def test_the_second_question_sees_the_first(thread):
    settings = get_settings()
    llm = ScriptedLLM(script=[final("Three contracts."), final("Two of them.")])
    with open_checkpointer(get_postgres_settings()) as saver:
        agent = build_agent([], settings, model=llm, checkpointer=saver)
        ask(agent, "How many contracts bind Excite?", thread_id=thread, limits=DEFAULT_LIMITS)
        ask(agent, "And which are under New York law?", thread_id=thread, limits=DEFAULT_LIMITS)
    second = contents(llm.sent[1])
    assert "How many contracts bind Excite?" in second
    assert any("Three contracts." in c for c in second)  # its own earlier answer


def test_memory_survives_a_restart(thread):
    # The reason for Postgres: the API can stop and start again.
    settings = get_settings()
    llm = ScriptedLLM(script=[final("Three contracts."), final("Two of them.")])
    with open_checkpointer(get_postgres_settings()) as saver:
        ask(
            build_agent([], settings, model=llm, checkpointer=saver),
            "How many contracts bind Excite?",
            thread_id=thread,
            limits=DEFAULT_LIMITS,
        )
    with open_checkpointer(get_postgres_settings()) as saver:  # a new connection, a new agent
        ask(
            build_agent([], settings, model=llm, checkpointer=saver),
            "And under New York law?",
            thread_id=thread,
            limits=DEFAULT_LIMITS,
        )
    assert "How many contracts bind Excite?" in contents(llm.sent[1])


def test_another_thread_starts_empty(thread):
    settings = get_settings()
    other = f"{thread}-other"
    llm = ScriptedLLM(script=[final("Three contracts."), final("Not found in the contracts.")])
    try:
        with open_checkpointer(get_postgres_settings()) as saver:
            agent = build_agent([], settings, model=llm, checkpointer=saver)
            ask(agent, "How many contracts bind Excite?", thread_id=thread, limits=DEFAULT_LIMITS)
            ask(agent, "And under New York law?", thread_id=other, limits=DEFAULT_LIMITS)
        assert "How many contracts bind Excite?" not in contents(llm.sent[1])
    finally:
        with open_checkpointer(get_postgres_settings()) as saver:
            saver.delete_thread(other)


def test_our_answer_type_is_allowed_in_the_checkpoint(thread, caplog, recwarn, monkeypatch):
    # LangGraph will refuse to load types it was not told about (a saved
    # checkpoint could otherwise make Python build any object).
    # It warns once per process: forget earlier warnings so this test sees its own.
    monkeypatch.setattr(jsonplus, "_warned_unregistered_types", set())
    settings = get_settings()
    llm = ScriptedLLM(script=[final("Three contracts."), final("Two of them.")])
    with open_checkpointer(get_postgres_settings()) as saver:
        agent = build_agent([], settings, model=llm, checkpointer=saver)
        ask(agent, "How many contracts bind Excite?", thread_id=thread, limits=DEFAULT_LIMITS)
        ask(agent, "And under New York law?", thread_id=thread, limits=DEFAULT_LIMITS)  # loads the saved FinalAnswer
    said = caplog.text + " ".join(str(w.message) for w in recwarn)
    assert "unregistered type" not in said


def test_memory_comes_back_after_postgres_drops_the_connection():
    # Review finding 2: one connection for the app's whole life; after a
    # Postgres restart every question got 503 until the API was restarted.
    with open_checkpointer(get_postgres_settings()) as saver:
        ping_postgres(saver)
        pool = cast(ConnectionPool, saver.conn)  # open_checkpointer always gives the saver a pool
        with pool.connection() as conn:
            pid = conn.info.backend_pid
        # What a Postgres restart does to the app's open connection.
        with psycopg.connect(get_postgres_settings().postgres_url.get_secret_value(), autocommit=True) as admin:
            admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
        ping_postgres(saver)  # a fresh connection, no restart of the app
        assert saver.get_tuple({"configurable": {"thread_id": f"test-{uuid.uuid4()}"}}) is None
