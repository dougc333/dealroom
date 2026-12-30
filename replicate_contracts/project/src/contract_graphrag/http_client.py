"""The one HTTP client of the API (phase 11), shared by everything it calls
over HTTP: OpenArch and the OpenAI API (chat model and embeddings).

The API runs as a long-lived pod in Kubernetes. One client means one pool of
connections, reused between requests, with one limit on how many sockets the
pod opens, and one place to close them when Kubernetes stops the pod (the
lifespan's exit). Each caller still sets its own time limit per request.
"""

from collections.abc import Generator
from contextlib import contextmanager

import httpx2

# How many connections may be open at once. FastAPI runs each sync route in
# one of anyio's worker threads (40 by default, one uvicorn worker), and one
# question makes at most a few outgoing calls at the same time: the LLM may
# ask for several tools in one step, and they run in parallel. Below that, a
# call would wait in the queue for a free connection.
SERVER_THREADS = 40
CALLS_PER_QUESTION = 4
LIMITS = httpx2.Limits(max_connections=SERVER_THREADS * CALLS_PER_QUESTION, max_keepalive_connections=SERVER_THREADS)
TIMEOUT_S = 60.0  # for a request that sets none; OpenArch and OpenAI set their own


@contextmanager
def open_http_client() -> Generator[httpx2.Client]:
    """The shared client; its connections close when the `with` block ends."""
    with httpx2.Client(limits=LIMITS, timeout=TIMEOUT_S) as client:
        yield client
