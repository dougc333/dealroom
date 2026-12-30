"""Tests for the verbatim-quote check (spec 2, "Provenance").

Every fact the LLM extracts comes with a quote as its proof. A fact is kept
only if that quote is written in its chunk: same words, same case, same
punctuation. Only whitespace is forgiven, because PDF text breaks lines in
the middle of sentences and the LLM usually copies without those breaks.
"""

import json

import pytest
from paths import ROOT
from paths import VITAMIN_FIXTURE as FIXTURE

from contract_graphrag.graph_model.quotes import quote_in_chunk
from contract_graphrag.graph_model.schema import ContractGraph

CHUNKS = ROOT / "data" / "interim" / "chunks" / "VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT.json"

# The governing-law sentence as it sits in the Vitamin Shoppe chunk, with the
# PDF's line break in the middle.
CHUNK = (
    "b) Governing Law. This Agreement will be governed by and construed in\n"
    "accordance with the laws of the State of California, notwithstanding the\n"
    "actual state or country of residence or incorporation of Excite or Client."
)


def test_exact_quote_is_found():
    quote = "the laws of the State of California"
    assert quote_in_chunk(quote, CHUNK)


def test_line_breaks_and_double_spaces_are_ignored():
    # As CUAD stores it: one line, with long runs of spaces.
    quote = "governed by and construed in      accordance with the laws"
    assert quote_in_chunk(quote, CHUNK)


def test_reworded_quote_is_rejected():
    # "subject to" instead of "governed by": a paraphrase is not a quote.
    quote = "This Agreement will be subject to and construed in accordance"
    assert not quote_in_chunk(quote, CHUNK)


def test_quote_from_another_chunk_is_rejected():
    quote = "Neither party may assign this Agreement"
    assert not quote_in_chunk(quote, CHUNK)


def test_empty_quote_is_rejected():
    # An empty string is "inside" every text; it proves nothing.
    assert not quote_in_chunk("", CHUNK)
    assert not quote_in_chunk("   \n ", CHUNK)


def test_case_change_is_rejected():
    quote = "the laws of the state of california"
    assert not quote_in_chunk(quote, CHUNK)


@pytest.mark.skipif(not CHUNKS.exists(), reason="saved chunks not found (data/ is not versioned)")
def test_ground_truth_quotes_are_in_their_chunks():
    # Regression guard: if the chunks change (as with the semicolon fix), every
    # quote of the ground truth must still be written in the chunk it cites.
    graph = ContractGraph.model_validate_json(FIXTURE.read_text())
    texts = {c["id"]: c["text"] for c in json.loads(CHUNKS.read_text())}
    for clause in graph.clauses:
        assert quote_in_chunk(clause.text, texts[clause.chunk_id]), clause.category
