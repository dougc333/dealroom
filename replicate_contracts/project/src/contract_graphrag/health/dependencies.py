"""What GET /health needs: one check per service, each raising if it is down."""

from collections.abc import Callable
from functools import partial
from typing import Annotated

from fastapi import Depends

from contract_graphrag.clients import Clients
from contract_graphrag.database import ping_postgres
from contract_graphrag.dependencies import get_clients

Checks = dict[str, Callable[[], None]]


def get_checks(clients: Annotated[Clients, Depends(get_clients)]) -> Checks:
    return {
        "neo4j": clients.driver.verify_connectivity,
        "openarch": clients.openarch.ping,
        "postgres": partial(ping_postgres, clients.saver),
    }
