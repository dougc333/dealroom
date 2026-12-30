"""What GET /conversations/{thread_id} needs: the thread's saved messages,
read before the route runs. Tests replace `get_clients` with
`app.dependency_overrides`."""

from typing import Annotated

import structlog
from fastapi import Depends
from langchain_core.messages import AnyMessage

from contract_graphrag.clients import Clients
from contract_graphrag.conversations import repository
from contract_graphrag.conversations.exceptions import ConversationNotFound
from contract_graphrag.dependencies import get_clients
from contract_graphrag.exceptions import SERVICE_ERRORS, ServiceDown

log = structlog.get_logger(__name__)


def valid_conversation(thread_id: str, clients: Annotated[Clients, Depends(get_clients)]) -> list[AnyMessage]:
    """The messages saved under `thread_id` (the path's); 404 when there are
    none, 503 when Postgres is down."""
    structlog.contextvars.bind_contextvars(thread_id=thread_id)
    try:
        # If Postgres came up after the API, its tables are created now.
        clients.saver.ensure_tables()
        saved = repository.messages(clients.agent, thread_id)
    except SERVICE_ERRORS as error:
        log.exception("service_down")
        raise ServiceDown() from error
    if saved is None:
        raise ConversationNotFound(thread_id)
    log.info("conversation_read", messages=len(saved))
    return saved
