"""get_ask: what POST /ask runs once the API tests' override is gone."""

from types import SimpleNamespace
from typing import cast

from contract_graphrag.chat import dependencies
from contract_graphrag.chat.config import ChatSettings
from contract_graphrag.clients import Clients

# Limits unlike the spec defaults (12 steps, 60 s): if these reach ask, the
# .env values do too.
LIMITS = ChatSettings.model_construct(agent_recursion_limit=3, agent_timeout_s=5)


class FakeSaver:
    def __init__(self):
        self.tables_ensured = False

    def ensure_tables(self):
        self.tables_ensured = True


def test_get_ask_creates_the_tables_and_hands_the_limits_to_the_agent(monkeypatch):
    seen = {}

    def ask(agent, question, thread_id, limits):
        seen.update(agent=agent, question=question, thread_id=thread_id, limits=limits)
        return "the answer"

    monkeypatch.setattr(dependencies, "ask", ask)
    saver = FakeSaver()
    agent = object()
    clients = cast(Clients, SimpleNamespace(saver=saver, agent=agent, limits=LIMITS))

    result = dependencies.get_ask(clients)("Which contracts?", "t1")

    assert result == "the answer"
    assert saver.tables_ensured
    assert seen == {"agent": agent, "question": "Which contracts?", "thread_id": "t1", "limits": LIMITS}
