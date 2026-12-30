"""Tests for what the OpenArch client puts into URLs and queries.

No OpenArch is needed: httpx2.MockTransport answers every request inside the
test and records it, so the tests see exactly what would have been sent.
"""

import json

import httpx2
import pytest

from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.constants import ROOT_ID


def client_with(handler) -> tuple[OpenArchClient, list[httpx2.Request]]:
    """An OpenArchClient whose HTTP calls go to `handler`, plus the request log."""
    sent: list[httpx2.Request] = []

    def record(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return handler(request)

    http = httpx2.Client(transport=httpx2.MockTransport(record))
    oa = OpenArchClient("http://openarch.test", "user", "password", http=http)
    return oa, sent


def test_doc_filter_rejects_anything_but_a_uuid():
    # doc_id goes into an HXQL query; a crafted value could widen the filter
    # to every contract. It must be refused before any request is sent.
    oa, sent = client_with(lambda r: httpx2.Response(200, json={"embeddings": []}))

    with pytest.raises(ValueError):
        oa.vector_search([1.0], limit=5, doc_id="x' OR sys_id <> 'x")
    assert sent == []


def test_doc_filter_accepts_a_uuid():
    oa, sent = client_with(lambda r: httpx2.Response(200, json={"embeddings": []}))
    doc_id = "3bfb317e-1ba9-49d8-9021-4c368a649caa"

    oa.vector_search([1.0], limit=5, doc_id=doc_id)
    assert f"sys_id = '{doc_id}'" in sent[0].content.decode()


def test_find_child_escapes_slashes_in_the_name():
    # A "/" left as is would turn the name into a deeper path, so the lookup
    # would never find the document and every run would create a new one.
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == f"/api/documents/{ROOT_ID}":
            return httpx2.Response(200, json={"sys_path": "/"})
        return httpx2.Response(404)

    oa, sent = client_with(handler)
    assert oa.find_child(ROOT_ID, "A/B agreement.pdf") is None
    assert sent[-1].url.raw_path.decode().endswith("/A%2FB%20agreement.pdf")


def test_question_text_goes_as_chunk_fts_for_hybrid_search():
    # With text, OpenArch fuses the vector ranking with a full-text ranking
    # of the chunks (Reciprocal Rank Fusion); without it, vector only.
    oa, sent = client_with(lambda r: httpx2.Response(200, json={"embeddings": []}))

    oa.vector_search([1.0], limit=5, text="Can a party assign the agreement?")
    oa.vector_search([1.0], limit=5)

    assert json.loads(sent[0].content)["chunkFTS"] == "Can a party assign the agreement?"
    assert "chunkFTS" not in json.loads(sent[1].content)
