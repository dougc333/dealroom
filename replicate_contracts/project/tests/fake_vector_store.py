"""A VectorStore for unit tests: no database, no HTTP. It answers with the
hits it was given and records every call, so a test can check what the
search asked for."""

from contract_graphrag.vector_store import ChunkHit


class FakeVectorStore:
    def __init__(self, hits: list[ChunkHit] | None = None) -> None:
        self.hits = hits or []
        self.calls: list[dict] = []

    def search(
        self, vector: list[float], limit: int, doc_id: str | None = None, text: str | None = None
    ) -> list[ChunkHit]:
        self.calls.append({"vector": vector, "limit": limit, "doc_id": doc_id, "text": text})
        return self.hits[:limit]
