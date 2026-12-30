"""End-to-end test: one real contract goes all the way in and is searched.

Vitamin Shoppe PDF -> parse -> clean -> chunks -> OpenAI embeddings ->
Parquet -> OpenArch -> search. This is phase 1's "done when".

Needs Docker Compose running, a real OPENAI_API_KEY in .env and the CUAD
data in data/raw. Costs about US$ 0.0003 per run (two OpenAI calls).
It uses the real "contracts" folder, not a throwaway one: chunk ids are
global in OpenArch, so a second copy of the contract elsewhere would take
the real one's chunks over. Ingesting again replaces the chunks in place.
"""

from pathlib import Path

import httpx2
import pytest
from openai import OpenAI
from pydantic import ValidationError

from contract_graphrag.chat.tools.search import search_chunks
from contract_graphrag.config import get_settings
from contract_graphrag.ingestion.ingest import ingest_contract
from contract_graphrag.ingestion.subset import select_subset
from contract_graphrag.openarch.client import OpenArchClient, document_name
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.constants import ROOT_ID
from contract_graphrag.openarch.vector_store import OpenArchVectorStore

pytestmark = pytest.mark.integration

CUAD_DIR = Path("data/raw/CUAD_v1")


@pytest.fixture
def settings():
    try:
        settings = get_settings()
        openarch_url = get_openarch_settings().openarch_url
    except ValidationError:
        pytest.skip("no .env with the OpenAI and OpenArch settings")
    try:
        httpx2.get(openarch_url, timeout=5)
    except httpx2.TransportError:
        pytest.skip(f"OpenArch is not running at {openarch_url}")
    if not CUAD_DIR.exists():
        pytest.skip("CUAD data not found in data/raw")
    return settings


def _all_hits(oa, doc_id: str, settings) -> list[dict]:
    """Every chunk OpenArch has for this document (vector does not matter)."""
    probe = [0.0] * (settings.embedding_dimensions - 1) + [1.0]
    return oa.vector_search(probe, limit=500, doc_id=doc_id)


def test_vitamin_shoppe_end_to_end(settings):
    oa = OpenArchClient.from_settings(get_openarch_settings(), httpx2.Client())
    openai_client = OpenAI(api_key=settings.openai_api_key.get_secret_value())
    folder_id = oa.get_or_create(ROOT_ID, "SysFolder", "contracts")
    pdf = next(p for p in select_subset(CUAD_DIR) if "VITAMINSHOPPE" in p.name.upper())

    # 1. The whole pipeline for one contract.
    result = ingest_contract(pdf, folder_id, oa, openai_client, settings)
    assert result.n_chunks > 0

    # 2. Every chunk sent is in the index: asking for all of them, filtered
    #    to this contract, returns exactly that many (no silent zero rows).
    every_chunk = _all_hits(oa, result.doc_id, settings)
    assert len(every_chunk) == result.n_chunks

    # 3. A real question finds real text: Excite is the sponsor in this contract.
    hits = search_chunks(
        "Who sponsors the Vitamin Shoppe area?",
        k=5,
        doc_id=result.doc_id,
        store=OpenArchVectorStore(oa),
        openai_client=openai_client,
        settings=settings,
    )
    assert len(hits) == 5
    assert all(h.doc_id == result.doc_id for h in hits)
    assert any("Excite" in h.text for h in hits)


def _pdf(name_part: str) -> Path:
    """The one subset PDF whose file name contains name_part."""
    [pdf] = [p for p in select_subset(CUAD_DIR) if name_part in p.name]
    return pdf


# A short name, and a 105-character one: OpenArch cuts names at 100, which
# once made every rerun of that contract create a new document.
@pytest.mark.parametrize("name_part", ["VITAMINSHOPPE", "SECONDAMENDMENT"])
def test_rerun_is_idempotent(settings, name_part):
    # Ingesting the same contract twice must update it in place: same
    # document, one document with that name, same number of chunks.
    oa = OpenArchClient.from_settings(get_openarch_settings(), httpx2.Client())
    openai_client = OpenAI(api_key=settings.openai_api_key.get_secret_value())
    folder_id = oa.get_or_create(ROOT_ID, "SysFolder", "contracts")
    pdf = _pdf(name_part)

    first = ingest_contract(pdf, folder_id, oa, openai_client, settings)
    second = ingest_contract(pdf, folder_id, oa, openai_client, settings)

    assert second.doc_id == first.doc_id
    assert second.n_chunks == first.n_chunks
    assert len(_all_hits(oa, second.doc_id, settings)) == second.n_chunks
    oa.wait_for_indexing()
    same_name = oa._call(
        "POST",
        "/api/query",
        json={
            "query": (
                f"SELECT * FROM SysContent WHERE sys_parentId = '{folder_id}' "
                f"AND sys_name = '{document_name(pdf.name)}'"
            )
        },
    ).json()["documents"]
    assert len(same_name) == 1


def test_doc_filter_isolates_contracts(settings):
    # With two contracts in the index, a search filtered by one contract
    # returns only that contract's chunks (Review Focus 4).
    oa = OpenArchClient.from_settings(get_openarch_settings(), httpx2.Client())
    openai_client = OpenAI(api_key=settings.openai_api_key.get_secret_value())
    folder_id = oa.get_or_create(ROOT_ID, "SysFolder", "contracts")

    vitamin = ingest_contract(_pdf("VITAMINSHOPPE"), folder_id, oa, openai_client, settings)
    cardlytics = ingest_contract(_pdf("Maintenance Agreement4"), folder_id, oa, openai_client, settings)

    for result in (vitamin, cardlytics):
        hits = _all_hits(oa, result.doc_id, settings)
        assert len(hits) == result.n_chunks
        assert {h["sysembed_docId"] for h in hits} == {result.doc_id}
