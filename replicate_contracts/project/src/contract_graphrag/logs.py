"""Structured logs for the API (phase 12): one JSON line per event.

A log service (Datadog, Loki, CloudWatch) searches fields, not sentences, so
every line is a JSON object: `event` says what happened, and the other keys
say about what (`thread_id`, `status`...). Values bound to the request
(`request_id`, `thread_id`) are added to every line written while it runs,
through contextvars. The standard `logging` of the libraries and of uvicorn
goes through the same renderer, so the whole output has one format.
"""

import logging
import sys
import time
import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import Request, Response
from structlog.tracebacks import ExceptionDictTransformer

# Run on every line, from structlog or from the standard library: the bound
# request values, the level, the logger's name and a UTC timestamp.
HANDLER_NAME = "contract_graphrag.json"

SHARED: list = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
]


def configure_logging(level: int = logging.INFO) -> None:
    """Send every log line to stderr as JSON. Safe to call more than once:
    our handler is replaced, not added again; other handlers (a test's log
    capture) are left alone."""
    structlog.configure(
        processors=[*SHARED, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=SHARED,  # lines from the standard library get the same fields
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            # An exception becomes a field, not extra lines. Without the local
            # variables of each frame (structlog's default shows them): they
            # hold the question's text and, in a driver's frames, passwords.
            structlog.processors.ExceptionRenderer(ExceptionDictTransformer(show_locals=False)),
            structlog.processors.JSONRenderer(),
        ],
    )
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)
    handler.set_name(HANDLER_NAME)
    root = logging.getLogger()
    root.handlers = [h for h in root.handlers if h.get_name() != HANDLER_NAME] + [handler]
    root.setLevel(level)
    # uvicorn brings its own handlers: its lines go to ours instead.
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    # The request middleware writes the one access line (plan D3).
    logging.getLogger("uvicorn.access").disabled = True
    # One INFO line per outgoing HTTP call (OpenArch, OpenAI) is noise here;
    # their failures still show, as warnings or as our own error events.
    for name in ("httpx2", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


REQUEST_ID_HEADER = "X-Request-ID"
MAX_REQUEST_ID = 128

log = structlog.get_logger(__name__)


def _request_id(sent: str | None) -> str:
    """The caller's id when it is one short printable line (plan D2); else a new one."""
    if sent and len(sent) <= MAX_REQUEST_ID and sent.isprintable():
        return sent
    return str(uuid.uuid4())


async def log_requests(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """HTTP middleware: bind a request id to every line the request writes,
    send it back as a header, and write one `request` line at the end with
    the status and the time it took. FastAPI copies the bound values into
    the worker thread of a sync route (contextvars), so its lines carry them."""
    # A new request starts clean: nothing left from the previous one.
    structlog.contextvars.clear_contextvars()
    request_id = _request_id(request.headers.get(REQUEST_ID_HEADER))
    structlog.contextvars.bind_contextvars(request_id=request_id)
    started = time.perf_counter()
    status = 500  # kept if the route raises: the 500 handler answers after us
    try:
        response = await call_next(request)
        status = response.status_code
    finally:
        duration_ms = round((time.perf_counter() - started) * 1000)
        log.info("request", method=request.method, path=request.url.path, status=status, duration_ms=duration_ms)
    response.headers[REQUEST_ID_HEADER] = request_id
    return response
