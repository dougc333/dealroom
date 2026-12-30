"""The connections the API opens once, at start-up, and closes at shutdown."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass

import httpx2
import openai
from langgraph.graph.state import CompiledStateGraph
from neo4j import Driver, GraphDatabase

from contract_graphrag.chat.agent.agent import build_agent, chat_model
from contract_graphrag.chat.agent.tools import ToolClients, build_tools
from contract_graphrag.chat.config import ChatSettings, get_chat_settings
from contract_graphrag.config import Settings, get_settings
from contract_graphrag.database import LazyPostgresSaver, get_postgres_settings, open_checkpointer
from contract_graphrag.http_client import open_http_client
from contract_graphrag.neo4j_db.client import TimedDriver
from contract_graphrag.neo4j_db.config import get_neo4j_settings
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.vector_store import OpenArchVectorStore


@dataclass
class Clients:
    settings: Settings
    limits: ChatSettings  # steps and seconds per question
    http: httpx2.Client  # the one HTTP client: OpenArch and OpenAI (http_client.py)
    driver: Driver
    openarch: OpenArchClient
    saver: LazyPostgresSaver  # conversation memory (Postgres)
    agent: CompiledStateGraph


def embeddings_client(settings: Settings, timeout_s: float, http: httpx2.Client) -> openai.OpenAI:
    """The OpenAI client search_chunks embeds questions with, on the shared
    HTTP client: like the chat model, one call may last at most the time
    limit, with no retry."""
    return openai.OpenAI(
        api_key=settings.openai_api_key.get_secret_value(), timeout=timeout_s, max_retries=0, http_client=http
    )


def tool_clients(
    driver: Driver,
    oa: OpenArchClient,
    settings: Settings,
    query_timeout_s: float,
    limits: ChatSettings,
    http: httpx2.Client,
) -> ToolClients:
    """What the tools need. The driver gets a time limit on each query, so a
    stuck graph query ends as GraphQueryTimeout (504) instead of hanging."""
    return ToolClients(
        driver=TimedDriver(driver, query_timeout_s),
        store=OpenArchVectorStore(oa),
        openai_client=embeddings_client(settings, limits.agent_timeout_s, http),
        settings=settings,
    )


@contextmanager
def open_clients() -> Generator[Clients]:
    """Open every connection once, build the agent, and close them on exit
    (the shared HTTP client included)."""
    settings = get_settings()
    limits = get_chat_settings()
    neo4j = get_neo4j_settings()
    with (
        open_http_client() as http,
        GraphDatabase.driver(
            neo4j.neo4j_uri, auth=(neo4j.neo4j_user, neo4j.neo4j_password.get_secret_value())
        ) as driver,
        open_checkpointer(get_postgres_settings()) as saver,
    ):
        oa = OpenArchClient.from_settings(get_openarch_settings(), http)
        tools = build_tools(tool_clients(driver, oa, settings, neo4j.neo4j_query_timeout_s, limits, http))
        model = chat_model(settings, limits.agent_timeout_s, http)
        agent = build_agent(tools, settings, model=model, checkpointer=saver)
        yield Clients(settings=settings, limits=limits, http=http, driver=driver, openarch=oa, saver=saver, agent=agent)
