"""The agent with the real LLM, on the full graph and OpenArch of phases 1-3.

Costs a few LLM calls per run (about US$ 0.02 with gpt-5.4-mini). The
answers vary a little between runs, so the tests check the path and the
shape, not the wording.
"""

import httpx2
import pytest
from openai import OpenAI

from contract_graphrag.chat.agent.agent import ask, build_agent, chat_model
from contract_graphrag.chat.agent.tools import ToolClients, build_tools
from contract_graphrag.chat.config import DEFAULT_LIMITS
from contract_graphrag.config import get_settings
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.vector_store import OpenArchVectorStore

pytestmark = pytest.mark.integration


@pytest.fixture
def agent(driver):
    settings = get_settings()
    clients = ToolClients(
        driver=driver,
        store=OpenArchVectorStore(OpenArchClient.from_settings(get_openarch_settings(), httpx2.Client())),
        openai_client=OpenAI(api_key=settings.openai_api_key.get_secret_value()),
        settings=settings,
    )
    model = chat_model(settings, DEFAULT_LIMITS.agent_timeout_s, httpx2.Client())
    return build_agent(build_tools(clients), settings, model=model)


def test_a_counting_question_goes_to_filter_contracts(agent):
    # Spec 5.2: "How many contracts bind Excite to an anti-assignment clause?" → 3 → answer.
    result = ask(
        agent,
        "How many contracts bind Excite to an anti-assignment clause?",
        thread_id="test-count",
        limits=DEFAULT_LIMITS,
    )
    assert result.tool_calls[0] == "filter_contracts"
    assert "search_chunks" not in result.tool_calls  # counting is not a search
    assert result.answer
    # Shown with -s, to read the run at the review.
    print("\npath:", result.tool_calls)
    for r in result.tool_results:
        print(f"{r.tool} returned:", r.content[:600])
    print("answer:", result.answer, "\nsources:", result.sources)
