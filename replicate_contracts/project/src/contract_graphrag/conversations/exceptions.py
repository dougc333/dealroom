"""The answer of GET /conversations/{thread_id} when there is no conversation: 404."""

from fastapi import HTTPException


class ConversationNotFound(HTTPException):
    def __init__(self, thread_id: str) -> None:
        super().__init__(404, f"No conversation is saved under thread_id {thread_id!r}.")
