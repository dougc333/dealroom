"""Phase 2's "done when": the Vitamin Shoppe graph, extracted by the real LLM,
holds every fact of the hand-written ground truth.

Needs a real OPENAI_API_KEY in .env and the phase-1 chunks saved in
data/interim/chunks (scripts/preview_chunks.py --all --save). Makes 31 LLM
calls (one header, one per chunk). Only `missing` fails the test (decision
D3); `extra` facts and the dropped facts are printed to be judged by hand
(run with -s to see them).
"""

from pathlib import Path

import pytest
from openai import OpenAI
from pydantic import ValidationError

from contract_graphrag.config import get_settings
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.extraction.compare import compare_graphs
from contract_graphrag.ingestion.extraction.extract import CHUNKS_DIR, MeteredClient, extract_contract

pytestmark = pytest.mark.integration

EXPECTED = Path("tests/fixtures/vitamin_shoppe_expected.json")


@pytest.fixture
def chunks_path() -> Path:
    paths = [p for p in CHUNKS_DIR.glob("*.json") if "VITAMINSHOPPE" in p.name.upper()]
    if not paths:
        pytest.skip(f"Vitamin Shoppe chunks not found in {CHUNKS_DIR}")
    return paths[0]


@pytest.fixture
def settings():
    try:
        return get_settings()
    except ValidationError:
        pytest.skip("no .env with the OpenAI settings")


def test_vitamin_shoppe_matches_ground_truth(chunks_path, settings):
    client = MeteredClient(OpenAI(api_key=settings.openai_api_key.get_secret_value()))
    actual, report = extract_contract(chunks_path, client, model=settings.llm_model)
    expected = ContractGraph.model_validate_json(EXPECTED.read_text(encoding="utf-8"))

    result = compare_graphs(actual, expected)
    print(f"\ncounts actual:   {result.counts_actual}\ncounts expected: {result.counts_expected}")
    print(f"extra ({len(result.extra)}):", *result.extra, sep="\n  ")
    print(f"report: {report}")
    print(f"usage: {client.usage}")

    assert result.missing == []
    for label in ("Contract", "Party", "Jurisdiction"):
        assert result.counts_actual[label] == result.counts_expected[label], label
