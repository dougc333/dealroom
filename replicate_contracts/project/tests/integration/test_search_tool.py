"""The search_chunks tool against the real OpenArch, on the Vitamin Shoppe
contract loaded by phase 1.

Costs one embedding of the question per run (well under US$ 0.001). The
contract's doc_id is read from Neo4j, where phase 3 stored the OpenArch id.
"""

import httpx2
import pytest
from openai import OpenAI

from contract_graphrag.chat.tools.text_tools import search_chunks
from contract_graphrag.config import get_settings
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.vector_store import OpenArchVectorStore

pytestmark = pytest.mark.integration


@pytest.fixture
def vitamin_doc_id(driver):
    records = driver.execute_query(
        "MATCH (:Party {name: 'Vitamin Shoppe Industries Inc.'})-[:PARTY_TO]->(c:Contract) RETURN c.doc_id AS id"
    ).records
    if not records:
        pytest.skip("the real graph is not loaded (phase 3)")
    return records[0]["id"]


def test_hybrid_search_inside_one_contract(vitamin_doc_id):
    settings = get_settings()
    result = search_chunks(
        "Who owns the user data?",
        k=3,
        doc_id=vitamin_doc_id,
        store=OpenArchVectorStore(OpenArchClient.from_settings(get_openarch_settings(), httpx2.Client())),
        openai_client=OpenAI(api_key=settings.openai_api_key.get_secret_value()),
        settings=settings,
    )
    assert len(result.chunks) == 3
    assert {c.doc_id for c in result.chunks} == {vitamin_doc_id}  # the filter holds
    assert all(c.chunk_id and c.text for c in result.chunks)
    assert 0 < result.chunks[-1].score <= result.chunks[0].score  # best first
    # Measured at Task 6: two of the three are about user data.
    assert any("user data" in c.text.lower() for c in result.chunks)
