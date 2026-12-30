"""The answers of POST /ask that are not an answer: 409 and 504."""

from fastapi import HTTPException


class ConversationBusy(HTTPException):
    def __init__(self) -> None:
        super().__init__(409, "This conversation is still answering a question; try again when it is done.")


class AgentStopped(HTTPException):
    """A limit stopped the agent: steps, total time, a graph query or the LLM."""

    def __init__(self, reason: str) -> None:
        super().__init__(504, f"The agent stopped: {reason}.")
