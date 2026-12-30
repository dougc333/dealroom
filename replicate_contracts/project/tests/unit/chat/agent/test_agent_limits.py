"""Step and time limits per question (spec 9.1), with the scripted LLM."""

import time

import httpx2
import pytest
from fake_llm import ScriptedLLM, call, final
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from contract_graphrag.chat.agent.agent import AgentLimitError, ask, build_agent, chat_model
from contract_graphrag.chat.agent.tools import as_json
from contract_graphrag.chat.config import ChatSettings
from contract_graphrag.config import Settings

SETTINGS = Settings(_env_file=None, openai_api_key="k")


def limits(**values) -> ChatSettings:
    return ChatSettings(_env_file=None, **values)


class Count(BaseModel):
    count: int


@tool
def slow_count(party: str) -> str:
    """Count contracts, slowly."""
    time.sleep(0.2)
    return as_json(lambda: Count(count=3))


def tools():
    return [slow_count]


def loop_forever(n=50):
    # An LLM that never stops asking for the tool.
    return [call("slow_count", call_id=f"call_{i}", party="Excite") for i in range(n)]


def test_it_stops_after_the_step_limit():
    s = limits(agent_recursion_limit=6, agent_timeout_s=60)
    agent = build_agent(tools(), SETTINGS, model=ScriptedLLM(script=loop_forever()))
    with pytest.raises(AgentLimitError, match="6 steps"):
        ask(agent, "How many?", thread_id="t1", limits=s)


def test_an_answer_given_before_the_step_limit_fires_is_kept():
    # Phase 10 review finding 1: with 5 tool calls the LLM answers at step 11,
    # and the limit of 12 fires on a middleware step after it. The answer is
    # saved in the thread, so a 504 would leave it remembering a reply the
    # client never saw (and GET /conversations would show it).
    s = limits(agent_recursion_limit=12, agent_timeout_s=60)
    llm = ScriptedLLM(script=[*loop_forever(5), final("Three contracts.")])
    agent = build_agent(tools(), SETTINGS, model=llm)
    assert ask(agent, "How many?", thread_id="t1", limits=s).answer == "Three contracts."


def test_it_stops_after_the_time_limit():
    s = limits(agent_recursion_limit=100, agent_timeout_s=0.5)
    agent = build_agent(tools(), SETTINGS, model=ScriptedLLM(script=loop_forever()))
    started = time.monotonic()
    with pytest.raises(AgentLimitError, match=r"0\.5 seconds"):
        ask(agent, "How many?", thread_id="t1", limits=s)
    assert time.monotonic() - started < 0.5 + 0.5  # at most one step over


def test_the_conversation_goes_on_after_a_stop():
    # A stop can leave a tool call without its answer in the saved state;
    # the next question of the same thread must still work.
    s = limits(agent_recursion_limit=6, agent_timeout_s=60)
    llm = ScriptedLLM(script=[*loop_forever(3), final("Three contracts.")])
    agent = build_agent(tools(), SETTINGS, model=llm, checkpointer=InMemorySaver())
    with pytest.raises(AgentLimitError):
        ask(agent, "How many?", thread_id="t1", limits=s)
    assert ask(agent, "How many, again?", thread_id="t1", limits=s).answer == "Three contracts."


def test_one_llm_call_cannot_outlast_the_time_limit():
    # Review finding 1: the OpenAI client retries twice by default, so one
    # hung call took three times the limit. No retry, and the limit as timeout.
    model = chat_model(SETTINGS, timeout_s=7, http=httpx2.Client())
    assert model.max_retries == 0
    assert model.request_timeout == 7


class SlowLLM(ScriptedLLM):
    """Each reply takes 0.3 seconds."""

    def _generate(self, *args, **kwargs):
        time.sleep(0.3)
        return super()._generate(*args, **kwargs)


def test_an_answer_that_arrives_just_late_is_kept():
    # Review finding 4: the final reply came after the deadline, the user got
    # 504, and the thread kept the answer the user never saw.
    s = limits(agent_recursion_limit=100, agent_timeout_s=0.1)
    agent = build_agent(tools(), SETTINGS, model=SlowLLM(script=[final("Done.")]))
    assert ask(agent, "How many?", thread_id="t1", limits=s).answer == "Done."


def test_the_next_question_of_an_answered_thread_still_has_a_time_limit():
    # The saved state keeps the last answer; it must not switch the clock off.
    s = limits(agent_recursion_limit=100, agent_timeout_s=0.5)
    agent = build_agent(
        tools(),
        SETTINGS,
        model=ScriptedLLM(script=[final("Done."), *loop_forever()]),
        checkpointer=InMemorySaver(),
    )
    ask(agent, "First?", thread_id="t1", limits=s)
    with pytest.raises(AgentLimitError, match=r"0\.5 seconds"):
        ask(agent, "And now?", thread_id="t1", limits=s)
