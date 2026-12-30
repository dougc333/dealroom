"""Input checks of the agent tools: values come from an LLM, so every bad
value must stop before Neo4j with a message the LLM can act on."""

import uuid
from datetime import date

import pytest

from contract_graphrag.chat.tools.inputs import (
    ToolInputError,
    check_chunk_ids,
    check_clause_category,
    check_date,
    check_doc_id,
    check_hops,
    check_k,
    check_limit,
    check_side,
    match_jurisdiction,
    match_party,
)

# Party names and aliases as the tools read them from Neo4j.
KNOWN_PARTIES = {
    "Excite, Inc.": ["EXCITE INC"],
    "Vitamin Shoppe Industries Inc.": [],
    "Vitamin World, Inc.": [],
    "Federated Securities Corp.": [],
}
KNOWN_LAWS = ["California", "New York", "England and Wales"]


def test_doc_id_must_be_a_uuid():
    real = str(uuid.uuid4())
    assert check_doc_id(real) == real
    with pytest.raises(ToolInputError, match="doc_id"):
        check_doc_id("x' OR 1=1")


@pytest.mark.parametrize("text", ["Anti-Assignment", "anti assignment", "ANTI_ASSIGNMENT"])
def test_clause_category_ignores_case_and_separators(text):
    assert check_clause_category(text) == "Anti-Assignment"


def test_unknown_clause_category_lists_the_valid_ones():
    with pytest.raises(ToolInputError) as err:
        check_clause_category("non compete clause")
    assert "Non-Compete" in str(err.value)
    assert "Anti-Assignment" in str(err.value)


@pytest.mark.parametrize("text", ["excite", "Excite Inc", "EXCITE, INC.", "excite inc"])
def test_party_written_like_a_person_would(text):
    assert match_party(text, KNOWN_PARTIES) == "Excite, Inc."


def test_party_by_its_first_words_when_only_one_fits():
    assert match_party("Vitamin Shoppe", KNOWN_PARTIES) == "Vitamin Shoppe Industries Inc."


def test_party_too_vague_lists_the_candidates():
    with pytest.raises(ToolInputError) as err:
        match_party("Vitamin", KNOWN_PARTIES)
    assert "Vitamin Shoppe Industries Inc." in str(err.value)
    assert "Vitamin World, Inc." in str(err.value)


def test_unknown_party_suggests_close_names():
    with pytest.raises(ToolInputError) as err:
        match_party("Exite", KNOWN_PARTIES)
    assert "Excite, Inc." in str(err.value)


@pytest.mark.parametrize("text", ["NY", "new york", "the laws of the State of New York"])
def test_jurisdiction_written_in_any_form(text):
    assert match_jurisdiction(text, KNOWN_LAWS) == "New York"


def test_unknown_jurisdiction_lists_the_known_ones():
    with pytest.raises(ToolInputError) as err:
        match_jurisdiction("Texas", KNOWN_LAWS)
    assert "California" in str(err.value)


def test_side_needs_a_party_and_a_valid_value():
    assert check_side("binds", party="Excite, Inc.") == "BINDS"
    assert check_side(None, party=None) is None
    with pytest.raises(ToolInputError, match="party"):
        check_side("BINDS", party=None)
    with pytest.raises(ToolInputError, match="BENEFITS"):
        check_side("OBLIGES", party="Excite, Inc.")


def test_limit_range():
    assert check_limit(20) == 20
    for bad in (0, 51):
        with pytest.raises(ToolInputError, match="limit"):
            check_limit(bad)


def test_dates_are_iso_text():
    assert check_date("2001-12-31", "expires_before") == date(2001, 12, 31)
    assert check_date(None, "expires_before") is None
    with pytest.raises(ToolInputError, match="expires_before"):
        check_date("12/31/2001", "expires_before")


def test_hops_is_one_or_two():
    assert check_hops(1) == 1 and check_hops(2) == 2
    with pytest.raises(ToolInputError, match="hops"):
        check_hops(3)


def test_chunk_ids_need_at_least_one_and_no_more_than_twenty():
    assert check_chunk_ids(["a", "b", "a"]) == ["a", "b"]  # repeats dropped, order kept
    with pytest.raises(ToolInputError, match="chunk_ids"):
        check_chunk_ids([])
    with pytest.raises(ToolInputError, match="chunk_ids"):
        check_chunk_ids([str(i) for i in range(21)])


def test_k_between_one_and_ten():
    assert check_k(5) == 5
    for bad in (0, 11):
        with pytest.raises(ToolInputError, match="k must"):
            check_k(bad)


@pytest.mark.parametrize("bad", [None, 123])
def test_doc_id_of_the_wrong_type_is_a_readable_error(bad):
    with pytest.raises(ToolInputError, match="doc_id"):
        check_doc_id(bad)


def test_one_chunk_id_as_text_is_not_split_into_letters():
    with pytest.raises(ToolInputError, match="list"):
        # Text where a list belongs, on purpose: what an LLM can send.
        check_chunk_ids("0eab1602-0b39-5b5a-9f06-56c04e314ffd")  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize("check,name", [(check_limit, "limit"), (check_k, "k"), (check_hops, "hops")])
@pytest.mark.parametrize("bad", ["5", True, 2.0])
def test_numbers_must_be_whole_numbers(check, name, bad):
    with pytest.raises(ToolInputError, match=name):
        check(bad)
