"""Structured logs (phase 12): one JSON line per event, read back from the
real output (stderr)."""

import json
import logging

import structlog
from api_fakes import answer, client
from neo4j.exceptions import ServiceUnavailable

from contract_graphrag.chat.agent.agent import AgentLimitError, Source
from contract_graphrag.logs import _request_id, configure_logging


def lines(captured: str) -> list[dict]:
    return [json.loads(line) for line in captured.splitlines() if line.strip()]


def test_a_structlog_event_is_one_json_line(capfd):
    configure_logging()
    structlog.get_logger("contract_graphrag.test").info("source_dropped", thread_id="abc", reason="quote not found")
    [line] = lines(capfd.readouterr().err)
    assert line["event"] == "source_dropped"
    assert line["thread_id"] == "abc" and line["reason"] == "quote not found"
    assert line["level"] == "info" and line["logger"] == "contract_graphrag.test"
    assert line["timestamp"].endswith("Z")  # UTC, ISO 8601


def test_a_standard_logging_line_is_json_too(capfd):
    # Libraries (and uvicorn) log with the standard library: same format.
    configure_logging()
    logging.getLogger("some.library").warning("connection lost to %s", "neo4j")
    [line] = lines(capfd.readouterr().err)
    assert line["event"] == "connection lost to neo4j"
    assert line["level"] == "warning" and line["logger"] == "some.library"


def test_an_exception_is_kept_in_the_line(capfd):
    configure_logging()
    try:
        raise KeyError("structured_response")
    except KeyError:
        structlog.get_logger("contract_graphrag.test").exception("unexpected_error")
    [line] = lines(capfd.readouterr().err)
    assert line["event"] == "unexpected_error"
    assert "KeyError" in json.dumps(line["exception"])


def test_uvicorn_access_lines_are_off():
    # The request middleware writes the one access line (plan D3).
    configure_logging()
    assert logging.getLogger("uvicorn.access").disabled


def test_one_line_per_outgoing_http_call_is_not_logged(capfd):
    configure_logging()
    logging.getLogger("httpx2").info('HTTP Request: POST https://api.openai.com "HTTP/1.1 200 OK"')
    assert capfd.readouterr().err == ""


# --- The request id (Task 2): through the real app, with fake services. ---


def test_each_request_gets_an_id_back(capfd):
    response = client().get("/health")
    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 36  # a new UUID
    [line] = [x for x in lines(capfd.readouterr().err) if x["event"] == "request"]
    assert line["request_id"] == request_id
    assert (line["method"], line["path"], line["status"]) == ("GET", "/health", 200)
    assert isinstance(line["duration_ms"], int)


def test_the_callers_request_id_is_kept(capfd):
    # A proxy or the UI can then find its own request in our logs (plan D2).
    response = client().get("/health", headers={"X-Request-ID": "ui-42"})
    assert response.headers["X-Request-ID"] == "ui-42"
    assert [x["request_id"] for x in lines(capfd.readouterr().err) if x["event"] == "request"] == ["ui-42"]


def test_a_request_id_that_is_not_a_short_line_is_replaced(capfd):
    response = client().get("/health", headers={"X-Request-ID": "x" * 500})
    assert len(response.headers["X-Request-ID"]) == 36


def test_a_500_is_logged_with_its_request_id(capfd):
    def ask(question, thread_id):
        raise KeyError("structured_response")

    response = client(ask).post("/ask", json={"question": "Which contracts?"})
    assert response.status_code == 500
    logged = {x["event"]: x for x in lines(capfd.readouterr().err)}
    assert logged["request"]["status"] == 500
    assert logged["unexpected_error"]["request_id"] == logged["request"]["request_id"]


def test_configuring_twice_keeps_one_line_per_event(capfd, caplog):
    configure_logging()
    configure_logging()  # create_app runs it each time
    structlog.get_logger("contract_graphrag.test").info("once")
    assert len(lines(capfd.readouterr().err)) == 1
    assert "once" in caplog.text  # pytest's own capture still works


# --- Done when (Task 3): one POST /ask followed through its lines. ---


def test_one_question_can_be_followed_through_the_logs(capfd):
    def ask(question, thread_id):
        # One source holds, one was invented: /ask keeps one, drops one.
        return answer(
            Source(chunk_id="c1", quote="Neither party may assign"), Source(chunk_id="c1", quote="an invented sentence")
        )

    response = client(ask).post("/ask", json={"question": "Which contracts?", "thread_id": "abc"})
    assert response.status_code == 200
    logged = lines(capfd.readouterr().err)
    request_id = response.headers["X-Request-ID"]

    assert {x["request_id"] for x in logged} == {request_id}  # every line, one request
    events = [x["event"] for x in logged]
    assert events == ["ask_received", "source_dropped", "ask_answered", "request"]
    by_event = {x["event"]: x for x in logged}
    for event in ("ask_received", "source_dropped", "ask_answered"):
        assert by_event[event]["thread_id"] == "abc"
    assert by_event["ask_received"]["question_chars"] == len("Which contracts?")
    assert "Which contracts?" not in json.dumps(logged)  # the question itself is not logged
    assert by_event["ask_answered"]["tool_calls"] == ["filter_contracts"]
    assert (by_event["ask_answered"]["sources_kept"], by_event["ask_answered"]["sources_dropped"]) == (1, 1)
    assert by_event["request"]["status"] == 200


def test_a_stopped_agent_is_an_event_with_its_reason(capfd):
    def ask(question, thread_id):
        raise AgentLimitError("no answer within 12 steps")

    client(ask).post("/ask", json={"question": "Which contracts?", "thread_id": "abc"})
    [stopped] = [x for x in lines(capfd.readouterr().err) if x["event"] == "agent_stopped"]
    assert stopped["thread_id"] == "abc" and "12 steps" in stopped["reason"]


# --- Phase 12 review: what an error line must not carry. ---

CLIENT_QUESTION = "SECRET CLIENT QUESTION about Acme"


def test_an_error_line_holds_no_question_and_no_local_variables(capfd):
    # Review finding 1: a traceback with every frame's local variables put
    # the question (and, through psycopg, a database password) in the logs.
    def fails(question, thread_id):
        raise KeyError("structured_response")

    def down(question, thread_id):
        raise ServiceUnavailable("Unable to connect")

    for ask in (fails, down):
        client(ask).post("/ask", json={"question": CLIENT_QUESTION, "thread_id": "abc"})
    output = capfd.readouterr().err
    assert "SECRET CLIENT QUESTION" not in output
    assert '"locals"' not in output
    assert "KeyError" in output and "ServiceUnavailable" in output  # the error itself is kept


def test_a_password_in_a_failing_frame_stays_out(capfd):
    configure_logging()

    def connect(conninfo):
        raise OSError("connection refused")

    try:
        connect("postgresql://app:hunter2pw@127.0.0.1:1/db")
    except OSError:
        structlog.get_logger("contract_graphrag.test").exception("service_down")
    assert "hunter2pw" not in capfd.readouterr().err


def test_a_500_sends_its_request_id_back(capfd):
    # Review finding 2: the caller most needs the id when the request failed.
    def fails(question, thread_id):
        raise KeyError("structured_response")

    response = client(fails).post("/ask", json={"question": "Which contracts?"})
    assert response.status_code == 500
    [request] = [x for x in lines(capfd.readouterr().err) if x["event"] == "request"]
    assert response.headers["X-Request-ID"] == request["request_id"]


def test_a_failing_question_leaves_a_line_with_its_thread(capfd):
    # Review finding 3: the 500 handler and the request line run outside the
    # route's thread, so they cannot see thread_id; the service names it.
    def fails(question, thread_id):
        raise KeyError("structured_response")

    client(fails).post("/ask", json={"question": "Which contracts?", "thread_id": "abc"})
    [failed] = [x for x in lines(capfd.readouterr().err) if x["event"] == "ask_failed"]
    assert failed["thread_id"] == "abc" and failed["error"] == "KeyError"


def test_a_sent_request_id_with_a_control_character_is_replaced():
    # Review finding 4: it would break the line it is written into.
    assert _request_id("ui\t42") != "ui\t42"
    assert _request_id("ui-42") == "ui-42"
