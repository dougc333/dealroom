"""Find the chunks closest in meaning to a question.

The question is embedded with the same model and size as the chunks (their
vectors are only comparable then), and the store is asked with both the
vector and the question's words: a hybrid search, ranked by meaning and by
wording. The store is any VectorStore (vector_store.py): OpenArch in the API,
a fake in the unit tests.
The agent of phase 5 uses this as its vector search tool.
"""

from openai import OpenAI

from contract_graphrag.config import Settings
from contract_graphrag.embeddings import embed_texts
from contract_graphrag.vector_store import ChunkHit, VectorStore

OVERSAMPLE = 4  # candidates asked per chunk returned
MIN_CANDIDATES = 20


def search_chunks(
    query: str,
    k: int = 5,
    doc_id: str | None = None,
    *,
    store: VectorStore,
    openai_client: OpenAI,
    settings: Settings,
) -> list[ChunkHit]:
    """Return the k chunks closest to the question, optionally in one contract.

    The arguments after `*` must be given by name (store=..., settings=...),
    which keeps calls readable.
    """
    [vector] = embed_texts(
        [query],
        client=openai_client,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
    )
    # The question goes twice: as a vector (meaning) and as words (hybrid).
    # The store is asked for more candidates than k: OpenArch's vector search is
    # approximate and applies the doc filter after it, so with a tiny limit
    # the right chunks of one contract may never be among the candidates
    # (measured at Task 6 of phase 4: limit 3 missed, limit 10 was stable).
    candidates = max(OVERSAMPLE * k, MIN_CANDIDATES)
    return store.search(vector, limit=candidates, doc_id=doc_id, text=query)[:k]
