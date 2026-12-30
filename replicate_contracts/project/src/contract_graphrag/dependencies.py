"""Dependencies every domain can ask for (FastAPI `Depends`)."""

from fastapi import Request

from contract_graphrag.clients import Clients


def get_clients(request: Request) -> Clients:
    """The connections the lifespan opened at start-up."""
    return request.app.state.clients
