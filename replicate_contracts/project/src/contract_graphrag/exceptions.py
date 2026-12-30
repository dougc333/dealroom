"""Errors every part of the API shares: a service down (503) and the rest (500)."""

import httpx2
import openai
import psycopg
import structlog
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from neo4j.exceptions import ServiceUnavailable, SessionExpired

from contract_graphrag.logs import REQUEST_ID_HEADER
from contract_graphrag.openarch.exceptions import OpenArchError

log = structlog.get_logger(__name__)

# A dependency that cannot be reached: Neo4j, OpenArch, Postgres, or the
# OpenAI API itself. The client gets 503 ("try again later"), not 500.
SERVICE_ERRORS = (
    ServiceUnavailable,
    SessionExpired,
    psycopg.OperationalError,
    httpx2.TransportError,
    OpenArchError,
    openai.APIConnectionError,
)


class ServiceDown(HTTPException):
    def __init__(self) -> None:
        super().__init__(503, "A service the agent needs is unavailable; try again later.")


async def unexpected_error(request: Request, error: Exception) -> JSONResponse:
    # Details go to the logs (and LangSmith), never to the client (spec 6.5).
    log.exception("unexpected_error", path=request.url.path, exc_info=error)
    # This answer is built after the request middleware gave up on the
    # response, so the request id goes back here (it is still bound).
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    headers = {REQUEST_ID_HEADER: request_id} if request_id else None
    return JSONResponse({"detail": "Internal error."}, status_code=500, headers=headers)
