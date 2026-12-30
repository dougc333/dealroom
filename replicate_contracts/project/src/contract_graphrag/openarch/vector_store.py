"""OpenArch as the API's VectorStore: its embeddings search, with its JSON
fields (sysembed_*) turned into ChunkHit."""

from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.vector_store import ChunkHit


class OpenArchVectorStore:
    """A VectorStore (vector_store.py) over an OpenArchClient."""

    def __init__(self, client: OpenArchClient) -> None:
        self._client = client

    def search(
        self, vector: list[float], limit: int, doc_id: str | None = None, text: str | None = None
    ) -> list[ChunkHit]:
        hits = self._client.vector_search(vector, limit=limit, doc_id=doc_id, text=text)
        return [
            ChunkHit(
                doc_id=h["sysembed_docId"],
                chunk_id=h["sysembed_id"],
                text=h["sysembed_text"],
                score=h["sysembed_score"],
            )
            for h in hits
        ]
