"""The calls to the OpenAI API.

What: extract_header (pass 1, on the first chunk), extract_chunk (pass 2,
on any chunk) and check_clause (the check of one extracted clause, Task 6b)
send the instructions and the text, ask for a structured response, and
return the parsed Pydantic object.

Why the wrapping: a failure on one chunk must say which chunk, so the run can
report it and stop instead of writing a partial graph silently (plan, Review
Focus 5). A refusal (no parsed object) counts as a failure too.
"""

import openai
from pydantic import BaseModel, ValidationError

from contract_graphrag.graph_model.schema import ClauseNode
from contract_graphrag.ingestion.extraction.facts import ChunkFacts, ClauseVerdict, ContractHeader, PartyFact
from contract_graphrag.ingestion.extraction.prompt import (
    CHECK_INSTRUCTIONS,
    CHUNK_INSTRUCTIONS,
    HEADER_INSTRUCTIONS,
    check_input,
    chunk_input,
)


class ExtractionError(RuntimeError):
    """The LLM could not answer for one chunk or clause; the message names it."""


def _parse[T: BaseModel](client, *, model: str, instructions: str, text: str, shape: type[T], what: str) -> T:
    """One structured call; any API error or refusal becomes ExtractionError."""
    try:
        response = client.responses.parse(
            model=model,
            instructions=instructions,
            input=text,
            text_format=shape,
            temperature=0,
        )
    except openai.OpenAIError as error:
        raise ExtractionError(f"{what}: API error: {error}") from error
    except ValidationError as error:
        # The SDK parses the answer with pydantic: a cut-off answer or an
        # impossible value (a date such as 1998-02-30) fails here.
        raise ExtractionError(f"{what}: the answer does not fit {shape.__name__}: {error}") from error
    if response.output_parsed is None:
        raise ExtractionError(f"{what}: the model gave no parsed answer (refusal)")
    return response.output_parsed


def extract_header(chunk: dict, *, client, model: str) -> ContractHeader:
    """Pass 1: title, dates and parties from the first chunk (the preamble)."""
    return _parse(
        client,
        model=model,
        instructions=HEADER_INSTRUCTIONS,
        text=chunk["text"],
        shape=ContractHeader,
        what=f"chunk {chunk['id']}",
    )


def extract_chunk(chunk: dict, parties: list[PartyFact], *, client, model: str) -> ChunkFacts:
    """Pass 2: clauses, governing law and term stated in one chunk."""
    return _parse(
        client,
        model=model,
        instructions=CHUNK_INSTRUCTIONS,
        text=chunk_input(chunk["text"], parties),
        shape=ChunkFacts,
        what=f"chunk {chunk['id']}",
    )


def check_clause(clause: ClauseNode, passage: str, *, client, model: str) -> ClauseVerdict:
    """Task 6b: does this extracted clause fit its CUAD category? passage is
    the text of the chunk the clause was quoted from."""
    return _parse(
        client,
        model=model,
        instructions=CHECK_INSTRUCTIONS,
        text=check_input(clause.category, clause.text, passage),
        shape=ClauseVerdict,
        what=f"clause {clause.category} in chunk {clause.chunk_id}",
    )
