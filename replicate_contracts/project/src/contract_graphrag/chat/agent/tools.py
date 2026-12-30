"""The phase 4 functions as LangChain tools for the agent.

Each tool is a small `@tool` function made inside `build_tools`, so it keeps
the clients it needs (a closure): the LLM sees only the parameters written
here, and reads the phase 4 function's docstring as the description. These
parameters must match the phase 4 function's; tests/fixtures/tool_schemas.json
pins what the LLM reads, so a difference fails a test.
"""

import inspect
from collections.abc import Callable
from dataclasses import dataclass

from langchain_core.tools import BaseTool, tool
from openai import OpenAI
from pydantic import BaseModel

from contract_graphrag.chat.tools import graph_tools, text_tools
from contract_graphrag.chat.tools.graph_tools import GraphDriver
from contract_graphrag.chat.tools.inputs import ToolInputError
from contract_graphrag.config import Settings
from contract_graphrag.vector_store import VectorStore


@dataclass
class ToolClients:
    """What the tools call: the graph for three of them, the vector store
    and the OpenAI embeddings for search_chunks."""

    driver: GraphDriver
    store: VectorStore
    openai_client: OpenAI
    settings: Settings


def description(function: Callable) -> str:
    """The function's docstring without the code's indentation: the LLM reads plain lines."""
    return inspect.getdoc(function) or ""


def as_json(call: Callable[[], BaseModel]) -> str:
    """Run one tool call and give the LLM its result as JSON."""
    try:
        return call().model_dump_json()
    except ToolInputError as error:
        # A bad value from the LLM: it reads the message and can retry.
        # Any other error is a bug or a service down and must not be hidden.
        return f"Error: {error}"


def _search_tool(clients: ToolClients, text: str) -> BaseTool:
    """search_chunks with the vector store and OpenAI client bound; `text` is its description."""

    @tool(description=text)
    def search_chunks(query: str, k: int = 5, doc_id: str | None = None) -> str:
        return as_json(
            lambda: text_tools.search_chunks(
                query=query,
                k=k,
                doc_id=doc_id,
                store=clients.store,
                openai_client=clients.openai_client,
                settings=clients.settings,
            )
        )

    return search_chunks


def build_tools(clients: ToolClients) -> list[BaseTool]:
    """The four tools of the spec, in its order, with their clients bound."""
    driver = clients.driver

    @tool(description=description(graph_tools.get_graph_context))
    def get_graph_context(chunk_ids: list[str], hops: int = 2) -> str:
        return as_json(lambda: graph_tools.get_graph_context(chunk_ids=chunk_ids, hops=hops, driver=driver))

    @tool(description=description(graph_tools.filter_contracts))
    def filter_contracts(
        party: str | None = None,
        clause_category: str | None = None,
        side: str | None = None,
        jurisdiction: str | None = None,
        expires_before: str | None = None,
        expires_after: str | None = None,
        limit: int = 20,
    ) -> str:
        return as_json(
            lambda: graph_tools.filter_contracts(
                party=party,
                clause_category=clause_category,
                side=side,
                jurisdiction=jurisdiction,
                expires_before=expires_before,
                expires_after=expires_after,
                limit=limit,
                driver=driver,
            )
        )

    @tool(description=description(graph_tools.get_contract_details))
    def get_contract_details(doc_id: str) -> str:
        return as_json(lambda: graph_tools.get_contract_details(doc_id=doc_id, driver=driver))

    search_chunks = _search_tool(clients, description(text_tools.search_chunks))
    return [search_chunks, get_graph_context, filter_contracts, get_contract_details]


# search_chunks as the plain RAG baseline sees it: its docstring without the
# sentence that sends the LLM to filter_contracts and get_contract_details,
# tools the baseline does not have.
BASELINE_SEARCH_DESCRIPTION = """\
Find contract passages by meaning and wording (hybrid search over all contracts).

Args:
    query: The question, or the words to look for, in English.
    k: How many passages to return, 1 to 10.
    doc_id: Search inside one contract only: a doc_id returned by an earlier search.

Returns the passages best first, each with text, chunk_id (cite it), doc_id
and a rank score: higher is better, about 0.01 to 0.03, not a similarity."""


def build_baseline_tools(clients: ToolClients) -> list[BaseTool]:
    """The plain RAG baseline's only tool: search_chunks (spec 8.3)."""
    return [_search_tool(clients, BASELINE_SEARCH_DESCRIPTION)]
