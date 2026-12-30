"""Scoring in Python (plan D4): the answers Python can read are scored here;
the rest (None) go to the subagents. No LLM, no network."""

import pytest

from contract_graphrag.evaluation.scoring import (
    _companies,
    answer_evaluator,
    score_answer,
    source_support,
)


def q(kind: str, answer, **extra) -> dict:
    return {"id": "x", "answer_kind": kind, "answer": answer, **extra}


# --- Laws ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "The agreement is governed by the laws of the State of New York.",
        "New York law governs it.",
    ],
)
def test_law_found_in_any_wording(text):
    assert score_answer(q("law", "New York"), text).correct is True


def test_law_alias_counts():
    golden = q("law", "People's Republic of China")
    assert score_answer(golden, "It is governed by PRC law.").correct is True


def test_wrong_law_or_not_found_is_wrong():
    assert score_answer(q("law", "New York"), "It is governed by California law.").correct is False
    assert score_answer(q("law", "New York"), "This was not found in the contracts.").correct is False


# --- Dates --------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "It is dated March 31, 1998.",
        "Entered into as of the 31st day of March, 1998.",
        "The agreement date is 1998-03-31.",
        "Signed on 3/31/98.",
        "Dated 31 March 1998.",
    ],
)
def test_date_found_in_any_format(text):
    assert score_answer(q("date", "1998-03-31"), text).correct is True


def test_another_date_is_wrong_and_no_date_goes_to_the_subagents():
    golden = q("date", "1998-03-31")
    assert score_answer(golden, "It is dated April 1, 1998.").correct is False
    assert score_answer(golden, "It has no stated date.").correct is None


def test_not_found_is_wrong_when_the_golden_set_has_an_answer():
    assert score_answer(q("date", "1998-03-31"), "Not found in the contracts.").correct is False


# --- Yes / no -----------------------------------------------------------------


def test_yes_no_read_from_the_first_word():
    assert score_answer(q("yes_no", "yes"), "Yes. Section 12.4 forbids assignment.").correct is True
    assert score_answer(q("yes_no", "yes"), "No, it does not.").correct is False
    assert score_answer(q("yes_no", "no"), "No — there is no such clause.").correct is True


def test_yes_no_without_a_clear_first_word_goes_to_the_subagents():
    assert score_answer(q("yes_no", "no"), "I could not find a liquidated damages clause.").correct is None


# --- Counts -------------------------------------------------------------------


@pytest.mark.parametrize(
    "text", ["8 contracts are governed by Pennsylvania law.", "Eight contracts.", "There are eight (8) such contracts."]
)
def test_count_found_as_digit_or_word(text):
    assert score_answer(q("count", 8), text).correct is True


def test_a_different_count_is_wrong():
    assert score_answer(q("count", 8), "7 contracts are governed by Pennsylvania law.").correct is False


def test_count_ignores_years_and_dates():
    text = "Two contracts: one dated March 31, 1998 and one from 1997."
    assert score_answer(q("count", 2), text).correct is True


def test_several_numbers_including_the_golden_go_to_the_subagents():
    text = "Excite has 4 contracts; 2 of them have a revenue sharing clause."
    assert score_answer(q("count", 2), text).correct is None


def test_zero_in_words():
    assert score_answer(q("count", 0), "None of its contracts has an insurance clause.").correct is True
    assert score_answer(q("count", 0), "No contract of Federated has one.").correct is True


# --- Lists of companies -------------------------------------------------------


def test_list_needs_every_party_and_no_other():
    golden = q("list", ["Bank of America", "Cardlytics"])
    assert score_answer(golden, "The parties are Bank of America, N.A. and Cardlytics, Inc.").correct is True
    assert score_answer(golden, "Only Cardlytics, Inc.").correct is False
    extra = score_answer(golden, "Bank of America, Cardlytics and Converge.")
    assert extra.correct is False and "Converge" in extra.reason


def test_list_matches_apostrophes_and_suffixes():
    golden = q("list", ["Premier Nutrition", "Stremick's Heritage Foods"])
    text = "Premier Nutrition Corporation and Stremicks Heritage Foods, LLC."
    assert score_answer(golden, text).correct is True


def test_list_of_contracts_goes_to_the_subagents():
    assert (
        score_answer(
            q("contracts", ["the sponsorship agreement between Excite and N2K"]),
            "EXCITE: N2KINC_10_16_1997 sponsorship agreement",
        ).correct
        is None
    )


# --- Errors, sources and the LangSmith shape ----------------------------------


def test_an_error_or_a_timeout_is_wrong():
    verdict = score_answer(q("law", "New York"), None)
    assert verdict.correct is False and "no answer" in verdict.reason


def test_source_support_is_a_share_and_none_without_sources():
    assert source_support([True, True, False, True]) == 0.75
    assert source_support([]) is None


def test_langsmith_evaluator_shape():
    result = answer_evaluator({"answer": "New York law."}, {"answer": "New York", "answer_kind": "law"})
    assert result == {"key": "correct", "score": 1, "comment": result["comment"]}
    pending = answer_evaluator({"answer": "See the list."}, {"answer": ["x"], "answer_kind": "contracts"})
    assert pending["score"] is None  # the subagents' feedback fills it later


def test_every_golden_answer_written_plainly_is_scored_correct():
    # The scorer against the real frozen set: if it cannot read the golden
    # answer itself, it would mark a right agent wrong.
    import json
    from pathlib import Path

    for line in Path("docs/evaluation/golden-set.jsonl").read_text().splitlines():
        question = json.loads(line)
        golden, kind = question["answer"], question["answer_kind"]
        if kind == "contracts":
            continue
        text = {
            "law": f"It is governed by the laws of {golden}.",
            "date": f"The date is {golden}.",
            "yes_no": f"{str(golden).capitalize()}.",
            "count": f"{golden} contracts.",
            "list": f"The parties are {', '.join(golden) if isinstance(golden, list) else golden}.",
        }[kind]
        verdict = score_answer(question, text)
        assert verdict.correct is True, (question["id"], verdict.reason)


def test_the_golden_date_among_others_goes_to_the_subagents():
    # Dry run: "appears to be November 4, 2010, though one schedule refers to
    # it as dated November 5, 2010". A hedge between two dates is for the
    # judges, as several numbers are (judge-instructions: right and wrong
    # value together is incorrect).
    text = "It appears to be November 4, 2010, though one schedule says November 5, 2010."
    assert score_answer(q("date", "2010-11-04"), text).correct is None


@pytest.mark.parametrize(
    "text",
    [
        "Governed by Delaware law; disputes in New York courts.",
        "Not found in the contracts. The New York office is mentioned.",
    ],
)
def test_the_golden_law_next_to_another_law_or_not_found_goes_to_the_judges(text):
    # Review finding 2: naming the golden law anywhere scored correct, while
    # the judges count "the right value and also a wrong one" as incorrect.
    assert score_answer(q("law", "New York"), text).correct is None


def test_none_next_to_a_total_goes_to_the_judges():
    # Review finding 4: the 5 is how many contracts were looked at, not the
    # count; "none" and a number together need reading.
    verdict = score_answer(q("count", 0), "None of Premier Nutrition's 5 contracts has it.")
    assert verdict.correct is None


@pytest.mark.parametrize("text", ["VerticalNet Solutions and Converge", "Vertical Enterprises LLC and Converge, Inc."])
def test_vertical_enterprises_by_its_short_names(text):
    # Review finding 5: only CUAD's full name ("Vertical Enterprises LLC
    # formerly known as Tradeum...") was read, so the company was always missing.
    assert _companies(text) == {"Vertical Enterprises (VerticalNet Solutions)", "Converge"}
