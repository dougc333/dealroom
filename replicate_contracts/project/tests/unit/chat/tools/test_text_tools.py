"""The search_chunks tool on a fake vector store, with the embedding call
faked: no network, no cost. The real search runs in
tests/integration/test_search_tool.py."""

import pytest
from fake_vector_store import FakeVectorStore

from contract_graphrag.chat.tools import search
from contract_graphrag.chat.tools.inputs import ToolInputError
from contract_graphrag.chat.tools.text_tools import search_chunks
from contract_graphrag.config import Settings
from contract_graphrag.vector_store import ChunkHit

HIT = ChunkHit(
    doc_id="461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
    chunk_id="0eab1602-0b39-5b5a-9f06-56c04e314ffd",
    text="Each party hereby grants to the other a non-exclusive license",
    score=0.0328,
)


@pytest.fixture
def fake(monkeypatch):
    """A store that answers with one hit; the question's embedding is a fixed
    short vector instead of an OpenAI call."""
    store = FakeVectorStore([HIT])
    monkeypatch.setattr(search, "embed_texts", lambda texts, **kw: [[0.1, 0.2]])
    return {"store": store, "openai_client": None, "settings": Settings(openai_api_key="k")}, store


def test_search_returns_the_spec_shape(fake):
    deps, _store = fake
    result = search_chunks("Who may use the other's trademarks?", **deps)
    assert result.model_dump(mode="json") == {
        "chunks": [{"text": HIT.text, "chunk_id": HIT.chunk_id, "doc_id": HIT.doc_id, "score": 0.0328}]
    }


def test_search_is_hybrid(fake):
    deps, store = fake
    search_chunks("anti-assignment clause", k=3, **deps)
    [call] = store.calls
    assert call["vector"] == [0.1, 0.2]  # the question's embedding
    assert call["text"] == "anti-assignment clause"  # and its words


def test_search_filters_by_contract(fake):
    deps, store = fake
    search_chunks("license", doc_id=HIT.doc_id, **deps)
    assert store.calls[0]["doc_id"] == HIT.doc_id


def test_search_asks_for_more_candidates_and_keeps_k(fake):
    # Approximate search with a doc filter goes wrong with a tiny limit, so
    # the store is asked for at least 20 candidates and only k are kept.
    deps, store = fake
    store.hits = [ChunkHit(doc_id=HIT.doc_id, chunk_id=f"chunk-{i}", text="x", score=0.01) for i in range(20)]
    result = search_chunks("anti-assignment clause", k=3, **deps)
    assert store.calls[0]["limit"] == 20
    assert [c.chunk_id for c in result.chunks] == ["chunk-0", "chunk-1", "chunk-2"]


def test_search_bad_doc_id_or_k_never_reaches_the_store(fake):
    deps, store = fake
    with pytest.raises(ToolInputError, match="doc_id"):
        search_chunks("x", doc_id="x' OR 1=1", **deps)
    with pytest.raises(ToolInputError, match="k must"):
        search_chunks("x", k=50, **deps)
    assert store.calls == []
