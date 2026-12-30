"""GET /conversations/{thread_id}: a saved conversation, read back (spec 6.4)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from langchain_core.messages import AnyMessage

from contract_graphrag.conversations import service
from contract_graphrag.conversations.dependencies import valid_conversation
from contract_graphrag.conversations.schemas import Conversation

router = APIRouter()


# A plain `def`: the checkpointer is synchronous, so FastAPI runs it in a
# worker thread instead of blocking the server.
@router.get(
    # `:path` lets the id hold a "/": POST /ask accepts any thread_id, so
    # "user/42" must be readable too.
    "/conversations/{thread_id:path}",
    response_model=Conversation,
    summary="Read back a conversation",
    responses={404: {"description": "Nothing is saved under this thread_id"}, 503: {"description": "Postgres is down"}},
)
def get_conversation(
    thread_id: str,
    saved: Annotated[list[AnyMessage], Depends(valid_conversation)],  # already read; 404 or 503 raised there
) -> Conversation:
    return Conversation(thread_id=thread_id, turns=service.turns(saved))
