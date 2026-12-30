"""Every source the LLM writes is checked against what the tools returned in
the same question: the quote must be written, word for word, in the text a
tool returned for that chunk_id. Built from the real runs of Task 4."""

import json

from contract_graphrag.chat.agent.agent import Source, ToolResult
from contract_graphrag.chat.agent.sources import UNVERIFIED, check_sources, shown_answer

N2K = "f99b62c4-89cd-5d1f-84b7-a01b8dd1b1e7"
VITAMIN = "60e0caa2-6f15-5582-9d8d-ce4573ca80ce"
CLAUSE = (
    "Neither party may assign this Agreement, in whole or in part, without the other party's "
    "written consent (which will not be unreasonably withheld), except that no such consent "
    "will be required in connection with (i) a merger"
)

FILTER = ToolResult(
    tool="filter_contracts",
    content=json.dumps(
        {
            "count": 1,
            "contracts": [
                {
                    "doc_id": "doc-n2k",
                    "title": "Sponsorship Agreement",
                    "counterparties": ["N2K Inc."],
                    "chunk_ids": [N2K],
                    "quotes": [{"chunk_id": N2K, "text": CLAUSE}],
                }
            ],
        }
    ),
)
SEARCH = ToolResult(
    tool="search_chunks",
    content=json.dumps(
        {
            "chunks": [
                {
                    "text": "Excite shall own all user data collected\nthrough the Excite Site.",
                    "chunk_id": VITAMIN,
                    "doc_id": "doc-vitamin",
                    "score": 0.03,
                }
            ]
        }
    ),
)
DETAILS = ToolResult(
    tool="get_contract_details",
    content=json.dumps(
        {
            "doc_id": "doc-vitamin",
            "title": "Sponsorship Agreement",
            "jurisdiction": "California",
            "parties": [],
            "amends": [],
            "amended_by": [],
            "clauses": [
                {
                    "category": "Cap On Liability",
                    "text": "THE LIABILITY OF EITHER PARTY SHALL NOT EXCEED",
                    "chunk_id": "cap-chunk",
                    "binds": [],
                    "benefits": [],
                }
            ],
        }
    ),
)


def test_a_real_quote_is_kept_with_its_contract():
    [kept], dropped = check_sources([Source(chunk_id=N2K, quote="Neither party may assign this Agreement")], [FILTER])
    assert (kept.doc_id, kept.chunk_id, kept.quote) == ("doc-n2k", N2K, "Neither party may assign this Agreement")
    assert dropped == []


def test_one_changed_word_drops_it():
    # Task 4, second run: "will not be required" for "will be required".
    changed = "except that no such consent will not be required"
    kept, [reason] = check_sources([Source(chunk_id=N2K, quote=changed)], [FILTER])
    assert kept == []
    assert N2K in reason and "word for word" in reason


def test_an_invented_quote_is_dropped():
    # Task 4, first run: a plausible sentence no tool returned.
    kept, [_] = check_sources([Source(chunk_id=N2K, quote="Excite may not assign this Agreement")], [FILTER])
    assert kept == []


def test_a_quote_from_another_chunk_is_dropped():
    # Real text, wrong chunk_id: the source would point at the wrong passage.
    kept, [reason] = check_sources([Source(chunk_id=VITAMIN, quote="Neither party may assign")], [FILTER, SEARCH])
    assert kept == []
    assert "word for word" in reason


def test_a_chunk_no_tool_returned_is_dropped():
    kept, [reason] = check_sources([Source(chunk_id="made-up-id", quote="Neither party may assign")], [FILTER])
    assert kept == [] and "no tool returned" in reason


def test_spacing_and_line_breaks_do_not_matter():
    [kept], _ = check_sources(
        [Source(chunk_id=VITAMIN, quote="Excite shall own all user data collected through")], [SEARCH]
    )
    assert kept.doc_id == "doc-vitamin"


def test_clause_text_from_contract_details_counts():
    [kept], _ = check_sources([Source(chunk_id="cap-chunk", quote="THE LIABILITY OF EITHER PARTY")], [DETAILS])
    assert kept.doc_id == "doc-vitamin"  # from the contract around the clause


def test_an_error_result_is_not_a_source_of_text():
    error = ToolResult(tool="filter_contracts", content="Error: Unknown party 'Exite'. Closest names: Excite, Inc.")
    kept, [_] = check_sources([Source(chunk_id=N2K, quote="Neither party")], [error])
    assert kept == []


def test_the_same_source_twice_is_kept_once():
    source = Source(chunk_id=N2K, quote="Neither party may assign")
    kept, _ = check_sources([source, source], [FILTER])
    assert len(kept) == 1


def test_a_quote_of_one_or_two_words_is_dropped():
    # Review finding 7: "Delaware" or even "of" is in the text, word for word,
    # but proves nothing about the claim.
    kept, dropped = check_sources(
        [Source(chunk_id=N2K, quote="Neither"), Source(chunk_id=N2K, quote="may assign")], [FILTER]
    )
    assert kept == [] and all("too short" in reason for reason in dropped)


# The answer the client reads: /ask and GET /conversations both build it here.
REAL = Source(chunk_id=N2K, quote="Neither party may assign this Agreement")
INVENTED = Source(chunk_id=N2K, quote="Neither party may ever sell this Agreement")


def test_an_answer_with_a_source_that_holds_is_shown_as_written():
    kept, _ = check_sources([REAL, INVENTED], [FILTER])
    assert shown_answer("One contract.", [REAL, INVENTED], kept) == "One contract."


def test_an_answer_whose_sources_all_fail_says_so():
    kept, _ = check_sources([INVENTED], [FILTER])
    assert shown_answer("One contract.", [INVENTED], kept) == "One contract." + UNVERIFIED


def test_an_answer_that_gave_no_source_is_shown_as_written():
    # "Not found in the contracts." cites nothing, and nothing failed.
    assert shown_answer("Not found in the contracts.", [], []) == "Not found in the contracts."
