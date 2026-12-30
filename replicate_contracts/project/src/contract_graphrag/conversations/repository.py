"""Reading a saved conversation from the agent's memory (Postgres).

The agent reads the thread back the way it does before each question
(`get_state`): a checkpoint row holds only what one step changed, and its
layout belongs to LangGraph, so no SQL of our own reads it. No LLM or tool
is called here.
"""

from langchain_core.messages import AnyMessage
from langgraph.graph.state import CompiledStateGraph


def messages(agent: CompiledStateGraph, thread_id: str) -> list[AnyMessage] | None:
    """Every message of the thread, in order; None when nothing is saved under it."""
    state = agent.get_state({"configurable": {"thread_id": thread_id}})
    return state.values.get("messages")
