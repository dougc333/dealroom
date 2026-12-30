"""POST /ask (spec 6) with fake services: no agent, no database, no cost."""

import threading

import httpx2  # the HTTP library the openai SDK itself uses; its errors take its Request
import openai
import pytest
from api_fakes import answer, client
from neo4j.exceptions import ServiceUnavailable

from contract_graphrag.chat.agent.agent import AgentLimitError, Source
from contract_graphrag.neo4j_db.exceptions import GraphQueryTimeout


def test_ask_returns_the_spec_shape_with_checked_sources():
    seen = {}

    def ask(question, thread_id):
        seen.update(question=question, thread_id=thread_id)
        return answer(
            Source(chunk_id="c1", quote="Neither party may assign"), Source(chunk_id="c1", quote="an invented sentence")
        )

    response = client(ask).post("/ask", json={"question": "Which contracts?", "thread_id": "abc"})
    assert response.status_code == 200
    assert response.json() == {
        "answer": "One contract.",
        "thread_id": "abc",
        "sources": [{"doc_id": "doc-1", "chunk_id": "c1", "quote": "Neither party may assign"}],
    }
    assert seen == {"question": "Which contracts?", "thread_id": "abc"}


def test_a_new_thread_id_when_none_is_sent():
    body = client().post("/ask", json={"question": "Which contracts?"}).json()
    assert len(body["thread_id"]) == 36  # a UUID


def test_an_answer_whose_sources_all_fail_says_so():
    ask = lambda question, thread_id: answer(Source(chunk_id="c1", quote="an invented sentence"))  # noqa: E731 (a one-line fake)
    body = client(ask).post("/ask", json={"question": "Which contracts?"}).json()
    assert body["sources"] == []
    assert "could not be verified" in body["answer"]


@pytest.mark.parametrize("question", ["", "   ", "x" * 2001])  # spaces only: review finding 6
def test_an_empty_or_too_long_question_is_422(question):
    assert client().post("/ask", json={"question": question}).status_code == 422


def test_the_limits_are_504():
    def ask(question, thread_id):
        raise AgentLimitError("no answer within 12 steps")

    response = client(ask).post("/ask", json={"question": "Which contracts?"})
    assert response.status_code == 504
    assert "12 steps" in response.json()["detail"]


def test_an_llm_timeout_is_504_not_503():
    # Review finding 1: openai's timeout error is a kind of connection error,
    # so it fell into the 503 group; it is the time limit, so 504.
    def ask(question, thread_id):
        raise openai.APITimeoutError(request=httpx2.Request("POST", "https://api.openai.com/v1/responses"))

    assert client(ask).post("/ask", json={"question": "Which contracts?"}).status_code == 504


def test_a_service_down_is_503():
    def ask(question, thread_id):
        raise ServiceUnavailable("Unable to connect to localhost:7687")

    assert client(ask).post("/ask", json={"question": "Which contracts?"}).status_code == 503


def test_a_second_question_while_the_thread_is_answering_is_409():
    started, release = threading.Event(), threading.Event()

    def ask(question, thread_id):
        started.set()
        release.wait(5)
        return answer()

    api = client(ask)
    first = {}
    worker = threading.Thread(target=lambda: first.update(r=api.post("/ask", json={"question": "a", "thread_id": "t"})))
    worker.start()
    assert started.wait(5)
    try:
        assert api.post("/ask", json={"question": "b", "thread_id": "t"}).status_code == 409
        assert api.post("/ask", json={"question": "c", "thread_id": "other"}).status_code == 200
    finally:
        release.set()
        worker.join(5)
    assert first["r"].status_code == 200
    # Once the first one is done, the thread takes questions again.
    assert api.post("/ask", json={"question": "d", "thread_id": "t"}).status_code == 200


def test_a_graph_query_past_its_time_limit_is_504():
    def ask(question, thread_id):
        raise GraphQueryTimeout("a graph query did not finish within 10 s")

    response = client(ask=ask).post("/ask", json={"question": "q"})
    assert response.status_code == 504
    assert "graph" in response.json()["detail"]
