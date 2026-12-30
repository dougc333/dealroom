"""POST /ask: read the request, hand it to the service."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from contract_graphrag.chat import service
from contract_graphrag.chat.dependencies import get_ask, get_busy
from contract_graphrag.chat.schemas import AskRequest, AskResponse
from contract_graphrag.chat.service import Ask, BusyThreads

router = APIRouter()


# A plain `def`: FastAPI runs it in a worker thread, so a slow agent does not
# block other requests.
@router.post("/ask", response_model=AskResponse)
def post_ask(
    body: AskRequest,
    ask: Annotated[Ask, Depends(get_ask)],  # clients already inside: the caller passes only question and thread_id
    busy: Annotated[BusyThreads, Depends(get_busy)],  # the shared tracker of busy threads; the service checks it (409)
) -> AskResponse:
    thread_id = body.thread_id or str(uuid.uuid4())
    return service.answer_question(ask, busy, body.question, thread_id)
