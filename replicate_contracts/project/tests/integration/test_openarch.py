"""Integration test for the OpenArch client: one full round trip.

Needs the Docker Compose services running:
    docker compose -f infra/docker-compose.yml --env-file .env up -d
Run with:
    uv run pytest -m integration -v

It goes through every step a contract will take in OpenArch, with made-up
data: 3 chunks with random vectors (no OpenAI call, no cost). It proves that
OpenArch accepts our Parquet and finds the chunks again by vector.
Each run creates its own folder "test-<random id>" under the root, so runs
never mix with each other or with real contracts.
"""

import random
import uuid

import httpx2
import pytest
from pydantic import ValidationError

from contract_graphrag.ingestion.chunking import Chunk, chunk_id
from contract_graphrag.ingestion.parquet import write_embeddings_parquet
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.constants import ROOT_ID

pytestmark = pytest.mark.integration  # every test in this file is "integration"

# The smallest valid PDF: one empty page. OpenArch only stores it; its
# content does not matter here.
TINY_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\n"
    b"trailer<</Root 1 0 R>>\n"
    b"%%EOF\n"
)


@pytest.fixture
def test_folder(client):
    """A folder of its own for one test run, deleted afterwards.

    The code after `yield` runs when the test ends, even if it failed, so a
    run never leaves fake chunks behind in OpenArch.
    """
    name = f"test-{uuid.uuid4()}"
    folder_id = client.get_or_create(ROOT_ID, "SysFolder", name)
    yield folder_id
    if client.find_child(ROOT_ID, name):  # the test may have deleted it already
        client.delete(folder_id)


@pytest.fixture
def client() -> OpenArchClient:
    """A client built from .env; skip the test if OpenArch is not reachable."""
    try:
        settings = get_openarch_settings()
    except ValidationError:
        pytest.skip("no .env with the OpenArch settings")
    try:
        httpx2.get(settings.openarch_url, timeout=5)
    except httpx2.TransportError:
        pytest.skip(f"OpenArch is not running at {settings.openarch_url}")
    return OpenArchClient.from_settings(settings, httpx2.Client())


def test_round_trip_with_random_vectors(client, test_folder, tmp_path):
    # 1. test_folder (the fixture above) is this run's own folder.
    # 2. A contract document (SysFile) holding a PDF.
    doc_id = client.get_or_create(test_folder, "SysFile", "tiny.pdf")
    pdf = tmp_path / "tiny.pdf"
    pdf.write_bytes(TINY_PDF)
    client.set_file(doc_id, client.upload(pdf, "application/pdf"))

    # 3. The mixin that lets a document have embeddings. Adding it twice must
    #    not fail or duplicate it (ingestion will run more than once).
    client.add_mixin(doc_id, "SysHasEmbeddings")
    client.add_mixin(doc_id, "SysHasEmbeddings")
    assert client.get(doc_id)["sys_mixinTypes"].count("SysHasEmbeddings") == 1

    # 4. Three chunks with random vectors, written to Parquet and attached.
    # Chunk ids must be unique across ALL documents: OpenArch keys indexed
    # chunks by id, so a second document with the same ids takes them over.
    # A random contract key per run keeps runs from overwriting each other.
    key = f"test-{uuid.uuid4()}"
    chunks = [Chunk(chunk_id(key, i), i, None, f"Chunk number {i}.") for i in range(3)]
    vectors = [[random.random() for _ in range(1024)] for _ in chunks]
    parquet = write_embeddings_parquet(chunks, vectors, tmp_path / "embeddings.parquet")
    client.put_embeddings(doc_id, client.upload(parquet, "application/x-parquet"))

    # 5. Indexing runs in the background; wait for it, then search with the
    #    vector of chunk 0, only inside this document.
    assert client.wait_for_indexing()
    hits = client.vector_search(vectors[0], limit=3, doc_id=doc_id)

    # All 3 chunks came back (OpenArch read the Parquet), the closest one is
    # chunk 0 itself, and the filter kept only this document's chunks.
    assert len(hits) == 3
    assert hits[0]["sysembed_id"] == chunks[0].id
    assert all(h["sysembed_docId"] == doc_id for h in hits)


def test_delete_removes_the_chunks_from_search(client, test_folder, tmp_path):
    # Deleting a document must also remove its chunks from the search index,
    # not only its record; otherwise deleted contracts would still be found.
    folder_id = test_folder
    doc_id = client.get_or_create(folder_id, "SysFile", "tiny.pdf")
    client.add_mixin(doc_id, "SysHasEmbeddings")
    chunks = [Chunk(chunk_id(f"test-{uuid.uuid4()}", 0), 0, None, "The only chunk.")]
    vectors = [[random.random() for _ in range(1024)]]
    parquet = write_embeddings_parquet(chunks, vectors, tmp_path / "embeddings.parquet")
    client.put_embeddings(doc_id, client.upload(parquet, "application/x-parquet"))
    assert client.wait_for_indexing()
    assert len(client.vector_search(vectors[0], limit=1, doc_id=doc_id)) == 1

    client.delete(folder_id)
    assert client.wait_for_indexing()
    assert client.vector_search(vectors[0], limit=1, doc_id=doc_id) == []
