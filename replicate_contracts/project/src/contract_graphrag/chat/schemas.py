"""What POST /ask receives and what it sends back (spec 6)."""

from typing import Annotated

from pydantic import BaseModel, StringConstraints

from contract_graphrag.chat.agent.sources import CheckedSource


class AskRequest(BaseModel):
    # Spaces are stripped first, so a question of spaces only is empty (422).
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    thread_id: str | None = None  # same thread_id = same conversation


class AskResponse(BaseModel):
    answer: str
    sources: list[CheckedSource]
    thread_id: str
