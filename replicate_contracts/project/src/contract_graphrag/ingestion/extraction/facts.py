"""What the extraction LLM is allowed to return (structured output).

What: Pydantic models passed to the OpenAI API as the response format. The
API makes the model answer in exactly this shape, and the SDK turns the
answer back into these objects.

Why separate from schema.py: these are raw facts from one chunk, each with
the quote that proves it, and parties are named as the chunk names them
("Client"). schema.py is the graph after the facts are checked and merged
(Task 5). Every field is required (no defaults): the API's strict mode needs
the model to fill every field, with null where the chunk says nothing.
"""

from datetime import date

from pydantic import BaseModel, ConfigDict

from contract_graphrag.graph_model.schema import ClauseCategory


class _Fact(BaseModel):
    """Base for every model here: unknown fields are an error."""

    model_config = ConfigDict(extra="forbid")


class PartyFact(_Fact):
    """A party as the preamble introduces it."""

    name: str  # full legal name, e.g. "Vitamin Shoppe Industries Inc."
    role: str  # the defined term the contract uses for it, e.g. "Client"
    aliases: list[str]  # every other name the contract defines for it
    quote: str


class ContractHeader(_Fact):
    """Pass 1: what the first chunk (the preamble) says about the contract."""

    title: str
    contract_type: str | None
    agreement_date: date | None
    effective_date: date | None
    parties: list[PartyFact]
    quote: str  # the sentence that names the agreement and its date


class ClauseFact(_Fact):
    """One clause of one of the 33 CUAD categories found in a chunk."""

    category: ClauseCategory
    quote: str
    binds: list[str]  # parties it imposes an obligation or restriction on
    benefits: list[str]  # parties it grants a right or protection to


class JurisdictionFact(_Fact):
    name: str  # short name of the state or country, e.g. "California"
    quote: str


class TermFact(_Fact):
    term_text: str
    expiration_date: date | None  # only when the text gives a calendar date
    auto_renew: bool | None
    notice_period_days: int | None
    quote: str


class ChunkFacts(_Fact):
    """Pass 2: everything one chunk says, with empty lists or nulls when it
    says nothing of that kind."""

    clauses: list[ClauseFact]
    jurisdiction: JurisdictionFact | None
    term: TermFact | None


class ClauseVerdict(_Fact):
    """The check of one extracted clause (Task 6b): does it fit its category?"""

    reason: str  # one sentence, asked before the answer so the answer follows it
    fits: bool
