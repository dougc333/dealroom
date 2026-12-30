"""The vector search the agent's tools depend on (phase 11).

The tools ask a `VectorStore` for the chunks closest to a question's vector;
they never see which database answers. OpenArch is the one in use
(openarch/vector_store.py); the unit tests use a fake. Moving the chunks to
another vector database means writing one class with this `search` method.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass
class ChunkHit:
    """One chunk found by a search, best first in the result list."""

    doc_id: str  # the contract it comes from
    chunk_id: str  # the stable chunk id (also used by the graph, phase 2)
    text: str
    score: float  # higher = closer to the question


class VectorStore(Protocol):
    """Anything with this method is a VectorStore: no base class to inherit
    (a Protocol); ty checks each use against the signature."""

    def search(
        self, vector: list[float], limit: int, doc_id: str | None = None, text: str | None = None
    ) -> list[ChunkHit]:
        """The `limit` chunks closest to `vector`, best first; only those of
        `doc_id` when given; ranked by the words of `text` too when given
        (hybrid search)."""
        ...
