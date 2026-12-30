"""Tests for the LLM extraction of one chunk (Task 4).

The real OpenAI client is replaced by a fake with the same shape
(client.responses.parse(...) -> response.output_parsed), as the embedding
tests do in phase 1: no network, no key, no cost. The fake records the
arguments of each call, so the tests can read the prompt that was sent.
"""

from types import SimpleNamespace

import httpx2  # the HTTP library the openai SDK itself uses; its errors take its Request
import openai
import pytest
from pydantic import ValidationError

from contract_graphrag.config import Settings
from contract_graphrag.graph_model.schema import CLAUSE_CATEGORIES
from contract_graphrag.ingestion.extraction.facts import (
    ChunkFacts,
    ClauseFact,
    ContractHeader,
    PartyFact,
)
from contract_graphrag.ingestion.extraction.llm import ExtractionError, extract_chunk, extract_header
from contract_graphrag.ingestion.extraction.prompt import CATEGORY_DEFINITIONS

MODEL = "test-model"
CHUNK = {"id": "chunk-20", "index": 20, "section": "16. GENERAL", "text": "Neither party may assign"}
PARTIES = [
    PartyFact(name="Excite, Inc.", role="Excite", aliases=["Excite"], quote="Excite, Inc."),
    PartyFact(
        name="Vitamin Shoppe Industries Inc.",
        role="Client",
        aliases=["Client"],
        quote="Vitamin Shoppe Industries Inc.",
    ),
]


class FakeResponses:
    """Stands in for client.responses: returns `result` or raises `error`."""

    def __init__(self, result=None, error=None):
        self.result, self.error = result, error
        self.calls = []  # keyword arguments of each call

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(output_parsed=self.result)


def fake_client(result=None, error=None) -> SimpleNamespace:
    return SimpleNamespace(responses=FakeResponses(result, error))


def no_facts() -> ChunkFacts:
    return ChunkFacts(clauses=[], jurisdiction=None, term=None)


def test_header_is_returned_parsed():
    header = ContractHeader(
        title="Sponsorship Agreement",
        contract_type="Sponsorship",
        agreement_date=None,
        effective_date=None,
        parties=PARTIES,
        quote="SPONSORSHIP AGREEMENT",
    )
    client = fake_client(result=header)
    assert extract_header(CHUNK, client=client, model=MODEL) == header
    assert client.responses.calls[0]["text_format"] is ContractHeader


def test_chunk_facts_are_returned_parsed():
    facts = ChunkFacts(
        clauses=[
            ClauseFact(
                category="Anti-Assignment",
                quote="Neither party may assign",
                binds=["Excite", "Client"],
                benefits=["Excite", "Client"],
            )
        ],
        jurisdiction=None,
        term=None,
    )
    client = fake_client(result=facts)
    assert extract_chunk(CHUNK, PARTIES, client=client, model=MODEL) == facts
    assert client.responses.calls[0]["text_format"] is ChunkFacts


def test_chunk_prompt_lists_the_parties_and_aliases():
    client = fake_client(result=no_facts())
    extract_chunk(CHUNK, PARTIES, client=client, model=MODEL)
    sent = client.responses.calls[0]["input"]
    for name in ("Excite, Inc.", "Vitamin Shoppe Industries Inc.", "Client"):
        assert name in sent
    assert CHUNK["text"] in sent


def test_instructions_list_every_clause_category():
    client = fake_client(result=no_facts())
    extract_chunk(CHUNK, PARTIES, client=client, model=MODEL)
    instructions = client.responses.calls[0]["instructions"]
    assert all(category in instructions for category in CLAUSE_CATEGORIES)


def test_every_category_is_sent_with_its_cuad_definition():
    # The first Vitamin Shoppe run over-extracted (Task 6 review): a bare
    # category name let the model guess, so each one now carries CUAD's own
    # description, the one the annotators followed.
    assert set(CATEGORY_DEFINITIONS) == set(CLAUSE_CATEGORIES)
    client = fake_client(result=no_facts())
    extract_chunk(CHUNK, PARTIES, client=client, model=MODEL)
    instructions = client.responses.calls[0]["instructions"]
    assert all(f"- {name}: {text}" in instructions for name, text in CATEGORY_DEFINITIONS.items())


def test_model_and_temperature_are_passed():
    client = fake_client(result=no_facts())
    extract_chunk(CHUNK, PARTIES, client=client, model=MODEL)
    call = client.responses.calls[0]
    assert call["model"] == MODEL
    assert call["temperature"] == 0  # same input, same answer, as far as the API allows


def test_refusal_raises_with_chunk_id():
    # The API returns no parsed object when the model refuses to answer.
    client = fake_client(result=None)
    with pytest.raises(ExtractionError, match="chunk-20"):
        extract_chunk(CHUNK, PARTIES, client=client, model=MODEL)


def test_api_error_raises_with_chunk_id():
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    client = fake_client(error=openai.APIConnectionError(request=request))
    with pytest.raises(ExtractionError, match="chunk-20"):
        extract_chunk(CHUNK, PARTIES, client=client, model=MODEL)


def test_answer_that_does_not_fit_the_shape_raises_with_chunk_id():
    # A cut-off answer or an impossible date ("1998-02-30") makes the SDK
    # raise pydantic's ValidationError, not an OpenAIError (review finding 1).
    with pytest.raises(ValidationError) as caught:
        ChunkFacts.model_validate_json('{"clauses": [')
    client = fake_client(error=caught.value)
    with pytest.raises(ExtractionError, match="chunk-20"):
        extract_chunk(CHUNK, PARTIES, client=client, model=MODEL)


def test_llm_model_setting_has_a_default():
    # LLM_MODEL may be left out of .env; the default is the model chosen at
    # the Task 4 review.
    assert Settings.model_fields["llm_model"].default == "gpt-5.4-mini"
