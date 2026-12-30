"""ToolClients for tests that build the tools but never reach a client."""

from typing import cast

from fake_vector_store import FakeVectorStore
from openai import OpenAI

from contract_graphrag.chat.agent.tools import ToolClients
from contract_graphrag.chat.tools.graph_tools import GraphDriver
from contract_graphrag.config import Settings


def unused_clients(settings: Settings | None = None) -> ToolClients:
    """Building the tools needs the clients; these tests never call them. Each
    stand-in is its own object, so a test can check which one reached a tool;
    cast tells the type checker the stand-in takes the real type's place."""
    return ToolClients(
        driver=cast(GraphDriver, object()),
        store=FakeVectorStore(),
        openai_client=cast(OpenAI, object()),
        settings=settings if settings is not None else cast(Settings, object()),
    )
