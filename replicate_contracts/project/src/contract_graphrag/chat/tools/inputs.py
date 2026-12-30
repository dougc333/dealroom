"""Check and normalize the values an LLM passes to the agent tools.

What: every tool argument goes through one of these functions before any
Cypher runs. A good value comes back in the exact form the graph uses
("excite" -> "Excite, Inc."); a bad one raises ToolInputError.

Why: the LLM writes names the way a person would, and sometimes invents
values. The error message is written for the LLM: it names the valid values
or the closest ones, so the agent can call the tool again with a fixed value.
"""

import difflib
import re
import uuid
from datetime import date

from contract_graphrag.graph_model.normalize import jurisdiction_name, party_key
from contract_graphrag.graph_model.schema import CLAUSE_CATEGORIES

SIDES = ("BINDS", "BENEFITS")
MAX_LIMIT = 50


class ToolInputError(ValueError):
    """A tool argument the graph cannot use; the message is for the LLM."""


def _whole_number(value, name: str) -> int:
    """A real int: not text ("5"), not a bool (True is an int in Python), not 2.0."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ToolInputError(f"{name} must be a whole number, got {value!r}.")
    return value


def check_doc_id(doc_id: str) -> str:
    """doc_id must be an OpenArch UUID, the id the other tools return."""
    try:
        return str(uuid.UUID(doc_id))
    except (ValueError, TypeError, AttributeError):  # wrong text, or not text at all
        raise ToolInputError(
            f"Invalid doc_id {doc_id!r}: use a doc_id returned by filter_contracts or search_chunks."
        ) from None


def _letters(text: str) -> str:
    """Lower case letters and digits only: "Anti-Assignment" -> "antiassignment"."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def check_clause_category(text: str) -> str:
    """The CUAD category in its exact spelling; case, spaces and dashes ignored."""
    for category in CLAUSE_CATEGORIES:
        if _letters(category) == _letters(text):
            return category
    raise ToolInputError(f"Unknown clause_category {text!r}. Valid values: {', '.join(CLAUSE_CATEGORIES)}.")


def match_party(text: str, known: dict[str, list[str]]) -> str:
    """The node name of the party the text means.

    `known` maps each Party node name to its aliases, as read from Neo4j.
    Match order: same key as a name or alias (party_key ignores case,
    punctuation and Inc./Corp.), then the text as the first words of exactly
    one name ("Vitamin Shoppe" -> "Vitamin Shoppe Industries Inc.").
    """
    key = party_key(text)
    # Every spelling of every party, by its key.
    keys = {party_key(spelling): name for name, aliases in known.items() for spelling in [name, *aliases]}
    if key in keys:
        return keys[key]

    starts = sorted({name for k, name in keys.items() if k.startswith(key + " ")})
    if len(starts) == 1:
        return starts[0]
    if starts:
        raise ToolInputError(f"Party {text!r} fits several parties; use one of these names: {'; '.join(starts)}")

    close = difflib.get_close_matches(key, list(keys), n=3, cutoff=0.6)
    # The names go last with no period after them: many end in "Inc.".
    hint = f" Closest names: {'; '.join(dict.fromkeys(keys[k] for k in close))}" if close else ""
    raise ToolInputError(f"No party named {text!r} in the graph.{hint}")


def match_jurisdiction(text: str, known: list[str]) -> str:
    """The Jurisdiction node name the text means ("NY" -> "New York")."""
    name = jurisdiction_name(text)
    for law in known:
        if law.lower() == name.lower():
            return law
    raise ToolInputError(f"No jurisdiction {text!r} in the graph. Known: {', '.join(sorted(known))}.")


def check_side(side: str | None, party: str | None) -> str | None:
    """BINDS or BENEFITS; it only means something for a given party."""
    if side is None:
        return None
    if party is None:
        raise ToolInputError("side needs a party: it says whether the clause binds or benefits that party.")
    if side.upper() not in SIDES:
        raise ToolInputError(f"Invalid side {side!r}. Valid values: {', '.join(SIDES)}.")
    return side.upper()


def check_limit(limit: int) -> int:
    """How many contracts a list may hold; small, to keep answers short."""
    if not 1 <= _whole_number(limit, "limit") <= MAX_LIMIT:
        raise ToolInputError(f"limit must be between 1 and {MAX_LIMIT}, got {limit}.")
    return limit


def check_date(text: str | None, field: str) -> date | None:
    """A date written as ISO text (YYYY-MM-DD), the only form accepted."""
    if text is None:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ToolInputError(f"{field} must be a date as YYYY-MM-DD, got {text!r}.") from None


MAX_CHUNK_IDS = 20


def check_hops(hops: int) -> int:
    """How far from the chunks' facts to look: 1 or 2 relationships."""
    if _whole_number(hops, "hops") not in (1, 2):
        raise ToolInputError(f"hops must be 1 or 2, got {hops}.")
    return hops


def check_chunk_ids(chunk_ids: list[str]) -> list[str]:
    """One to twenty chunk ids, repeats dropped, order kept."""
    # One id given as text would otherwise become a list of its letters.
    if not isinstance(chunk_ids, list) or not all(isinstance(c, str) for c in chunk_ids):
        raise ToolInputError("chunk_ids must be a list of chunk_id strings from search_chunks.")
    unique = list(dict.fromkeys(chunk_ids))
    if not 1 <= len(unique) <= MAX_CHUNK_IDS:
        raise ToolInputError(f"chunk_ids must hold 1 to {MAX_CHUNK_IDS} ids from search_chunks, got {len(unique)}.")
    return unique


MAX_K = 10


def check_k(k: int) -> int:
    """How many chunks a search returns; few, because each one is full text."""
    if not 1 <= _whole_number(k, "k") <= MAX_K:
        raise ToolInputError(f"k must be between 1 and {MAX_K}, got {k}.")
    return k
