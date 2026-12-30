"""Answering one question: the thread lock, the agent, the source check.

No HTTP here except the exceptions it raises: the router only reads the
request and hands it over.
"""

import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager

import openai
import structlog

from contract_graphrag.chat.agent.agent import AgentAnswer, AgentLimitError
from contract_graphrag.chat.agent.sources import check_sources, shown_answer
from contract_graphrag.chat.exceptions import AgentStopped, ConversationBusy
from contract_graphrag.chat.schemas import AskResponse
from contract_graphrag.exceptions import SERVICE_ERRORS, ServiceDown
from contract_graphrag.neo4j_db.exceptions import GraphQueryTimeout

log = structlog.get_logger(__name__)

# One question in one conversation: (question, thread_id) → the agent's answer.
Ask = Callable[[str, str], AgentAnswer]


class BusyThreads:
    """Threads answering right now. Two runs on one thread would each save
    over the other's memory, so a second question waits for the first (409).
    One process only: several API workers would need a shared lock."""

    def __init__(self) -> None:
        self._busy: set[str] = set()
        self._lock = threading.Lock()

    @contextmanager
    def hold(self, thread_id: str) -> Generator[None]:
        with self._lock:
            if thread_id in self._busy:
                raise ConversationBusy()
            self._busy.add(thread_id)
        try:
            yield
        finally:
            with self._lock:
                self._busy.discard(thread_id)


def answer_question(ask: Ask, busy: BusyThreads, question: str, thread_id: str) -> AskResponse:
    """Run the agent on the thread, then keep only the sources it can prove."""
    # Every line written from here on, in this request, names the thread.
    structlog.contextvars.bind_contextvars(thread_id=thread_id)
    log.info("ask_received", question_chars=len(question))  # its length only: it may hold client data
    with busy.hold(thread_id):
        try:
            result = ask(question, thread_id)
        except (AgentLimitError, GraphQueryTimeout) as error:
            log.warning("agent_stopped", reason=str(error))
            raise AgentStopped(str(error)) from error
        except openai.APITimeoutError as error:
            # Checked before SERVICE_ERRORS: openai counts a timeout as a
            # connection error, but it is the time limit (spec 6.5).
            log.warning("agent_stopped", reason="the language model did not answer in time")
            raise AgentStopped("the language model did not answer in time") from error
        except SERVICE_ERRORS as error:
            log.exception("service_down")
            raise ServiceDown() from error
        except Exception as error:
            # The 500 handler logs the traceback, but outside this thread it
            # cannot see thread_id: this line ties the thread to the failure.
            log.error("ask_failed", error=type(error).__name__)
            raise

    kept, dropped = check_sources(result.sources, result.tool_results)
    for reason in dropped:
        log.warning("source_dropped", reason=reason)
    log.info("ask_answered", tool_calls=result.tool_calls, sources_kept=len(kept), sources_dropped=len(dropped))
    return AskResponse(answer=shown_answer(result.answer, result.sources, kept), sources=kept, thread_id=thread_id)
