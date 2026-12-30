"""OpenArchVectorStore: the VectorStore the API uses, over OpenArch's
embeddings search. OpenArch's HTTP answer is faked: no network."""

import json

import httpx2

from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.vector_store import OpenArchVectorStore
from contract_graphrag.vector_store import ChunkHit, VectorStore

DOC = "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9"
CHUNK = "0eab1602-0b39-5b5a-9f06-56c04e314ffd"
TEXT = "Each party hereby grants to the other a non-exclusive license"
HIT = {
    "sysembed_id": CHUNK,
    "sysembed_docId": DOC,
    "sysembed_text": TEXT,
    "sysembed_score": 0.0328,
}


def store_answering(hits: list[dict]) -> tuple[OpenArchVectorStore, list[httpx2.Request]]:
    sent: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={"embeddings": hits})

    http = httpx2.Client(transport=httpx2.MockTransport(answer))
    oa = OpenArchClient("http://openarch.test", "user", "password", http=http)
    return OpenArchVectorStore(oa), sent


def test_openarch_hits_become_chunk_hits():
    store, _ = store_answering([HIT])
    assert store.search([0.1, 0.2], limit=5) == [ChunkHit(doc_id=DOC, chunk_id=CHUNK, text=TEXT, score=0.0328)]


def test_the_vector_limit_filter_and_words_reach_openarch():
    store, sent = store_answering([])
    store.search([0.1, 0.2], limit=20, doc_id=DOC, text="anti-assignment clause")
    body = json.loads(sent[0].content)
    assert body["vector"] == [0.1, 0.2]
    assert body["limit"] == 20
    assert DOC in body["query"]  # the doc filter
    assert body["chunkFTS"] == "anti-assignment clause"  # hybrid: words too


def test_it_is_a_vector_store():
    # What the tools depend on; ty checks that OpenArchVectorStore fits it.
    store: VectorStore = store_answering([])[0]
    assert store.search([0.1], limit=1) == []
