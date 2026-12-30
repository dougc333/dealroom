"""The text tool of the agent (spec 5, tool 1): hybrid search on the vector store.

A thin layer over search.py: it checks the LLM's arguments and
returns a Pydantic model, like the graph tools, so all four tools answer in
the same way.
"""

from openai import OpenAI
from pydantic import BaseModel

from contract_graphrag.chat.tools import search
from contract_graphrag.chat.tools.inputs import check_doc_id, check_k
from contract_graphrag.config import Settings
from contract_graphrag.vector_store import VectorStore


class ChunkResult(BaseModel):
    text: str
    chunk_id: str  # cite it; get_graph_context takes it
    doc_id: str  # the contract; get_contract_details takes it
    score: float  # rank score of the hybrid search: higher is better, about 0.01 to 0.03


class SearchResult(BaseModel):
    chunks: list[ChunkResult]  # best first


def search_chunks(
    query: str,
    k: int = 5,
    doc_id: str | None = None,
    *,
    store: VectorStore,
    openai_client: OpenAI,
    settings: Settings,
) -> SearchResult:
    """Find contract passages by meaning and wording (hybrid search over all contracts).

    Use for questions about what a contract says, and when you do not yet know
    which contract is involved. Do not use to count or list contracts (use
    filter_contracts) or to get every clause of a known contract (use
    get_contract_details).

    Args:
        query: The question, or the words to look for, in English.
        k: How many passages to return, 1 to 10.
        doc_id: Search inside one contract only: a doc_id returned by another tool.

    Returns the passages best first, each with text, chunk_id (cite it), doc_id
    and a rank score: higher is better, about 0.01 to 0.03, not a similarity.
    """
    k = check_k(k)
    if doc_id is not None:
        doc_id = check_doc_id(doc_id)  # a bad id stops here, before the store
    hits = search.search_chunks(query, k, doc_id, store=store, openai_client=openai_client, settings=settings)
    return SearchResult(
        chunks=[ChunkResult(text=h.text, chunk_id=h.chunk_id, doc_id=h.doc_id, score=h.score) for h in hits]
    )
