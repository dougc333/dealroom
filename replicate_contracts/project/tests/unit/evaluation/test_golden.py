"""The golden set: questions and answers built from CUAD rows (spec 8.3)."""

import json

import pytest

from contract_graphrag.evaluation import golden
from contract_graphrag.evaluation.golden import (
    CONTRACT_NAMES,
    PARTY_NAMES,
    cross_questions,
    select,
    single_questions,
    write_jsonl,
)
from contract_graphrag.graph_model.schema import CLAUSE_CATEGORIES

VITAMIN = "VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT.PDF"
NETGROCER = "NETGROCERINC_07_31_1998-EX-10.15-SPONSORSHIP AGREEMENT.PDF"
N2K = "N2KINC_10_16_1997-EX-10.16-SPONSORSHIP AGREEMENT.PDF"
CARDLYTICS_SCHEDULE = "CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement2.pdf"


def row(
    filename: str,
    parties: str = "",
    law: str = "",
    agreement: str = "",
    effective: str = "",
    expiration: str = "",
    clauses: tuple[str, ...] = (),
) -> dict:
    """A master_clauses.csv row with only the columns the golden set reads."""
    data = {
        "Filename": filename,
        "Parties-Answer": parties,
        "Governing Law-Answer": law,
        "Agreement Date-Answer": agreement,
        "Effective Date-Answer": effective,
        "Expiration Date-Answer": expiration,
    }
    for category in CLAUSE_CATEGORIES:
        data[f"{category}-Answer"] = "Yes" if category in clauses else "No"
    return data


def vitamin() -> dict:
    return row(
        VITAMIN,
        'Excite, Inc. ("Excite"); Vitamin Shoppe Industries, Inc. ("Client")',
        "California",
        "9/23/98",
        "9/23/98",
        "",
        ("Exclusivity", "Anti-Assignment"),
    )


def netgrocer() -> dict:
    return row(
        NETGROCER,
        'Excite, Inc. ("Excite"); NetGrocer, Inc. ("NetGrocer")',
        "California",
        "12/15/97",
        "12/15/97",
        "12/15/99",
        ("Exclusivity",),
    )


def n2k() -> dict:
    return row(N2K, 'Excite, Inc. ("Excite"); N2K Inc. ("N2K")', "New York", "9/23/97", "9/23/97", "9/23/99", ())


def by_type(questions, type_):
    return [q for q in questions if q.type == type_]


# --- The hand-written name tables ---------------------------------------------


def test_every_subset_contract_has_a_readable_name():
    # 30 contracts, each with its own name: the question must point at one.
    assert len(CONTRACT_NAMES) == 30
    assert len(set(CONTRACT_NAMES.values())) == 30
    assert all(key == key.lower() and "." not in key[-4:] for key in CONTRACT_NAMES)


def test_noisy_party_keys_have_no_readable_name():
    # "supplier" is a role, not a company: a question listing it would be wrong.
    assert "supplier" not in PARTY_NAMES
    assert PARTY_NAMES["excite"] == "Excite"


# --- Single-passage questions -------------------------------------------------


def test_governing_law_question_names_the_contract_and_takes_cuad_answer():
    (q,) = by_type(single_questions(vitamin()), "governing_law")
    assert q.group == "single"
    assert "the sponsorship agreement between Excite and Vitamin Shoppe" in q.question
    assert q.answer == "California"
    assert q.answer_kind == "law"
    assert q.contracts == [golden.contract_key(VITAMIN)]


def test_two_excite_sponsorships_get_different_questions():
    a = by_type(single_questions(vitamin()), "governing_law")[0]
    b = by_type(single_questions(netgrocer()), "governing_law")[0]
    assert a.question != b.question
    assert a.id != b.id


def test_dates_become_iso_and_a_missing_date_makes_no_question():
    questions = single_questions(vitamin())
    (agreement,) = by_type(questions, "agreement_date")
    assert agreement.answer == "1998-09-23"
    assert agreement.answer_kind == "date"
    # CUAD gives Vitamin Shoppe no expiration date: no question about it.
    assert by_type(questions, "expiration_date") == []
    (expiration,) = by_type(single_questions(netgrocer()), "expiration_date")
    assert expiration.answer == "1999-12-15"


def test_parties_question_lists_readable_names_sorted():
    (q,) = by_type(single_questions(vitamin()), "parties")
    assert q.answer == ["Excite", "Vitamin Shoppe Industries"]
    assert q.answer_kind == "list"


def test_a_contract_with_a_noisy_party_gets_no_parties_question():
    schedule = row(CARDLYTICS_SCHEDULE, "Bank of America, N.A.; Supplier")
    assert by_type(single_questions(schedule), "parties") == []


def test_clause_questions_cover_yes_and_no():
    questions = by_type(single_questions(vitamin()), "has_clause")
    answers = {q.question: q.answer for q in questions}
    assert len(questions) == len(CLAUSE_CATEGORIES)
    yes = [q for q in questions if q.answer == "yes"]
    assert {q.id.split(":")[-1] for q in yes} == {"Exclusivity", "Anti-Assignment"}
    assert all(q.answer_kind == "yes_no" for q in questions)
    assert any("an Exclusivity clause" in text for text in answers)


def test_unknown_contract_is_an_error():
    with pytest.raises(KeyError):
        single_questions(row("NOT_IN_SUBSET.pdf", law="Texas"))


# --- Cross-document questions -------------------------------------------------


def test_count_by_law_counts_contracts():
    questions = by_type(cross_questions([vitamin(), netgrocer(), n2k()]), "count_by_law")
    answers = {q.question: q.answer for q in questions}
    assert answers["How many contracts are governed by the laws of California?"] == 2
    assert answers["How many contracts are governed by the laws of New York?"] == 1
    california = next(q for q in questions if "California" in q.question)
    assert california.answer_kind == "count"
    assert sorted(california.contracts) == sorted([golden.contract_key(VITAMIN), golden.contract_key(NETGROCER)])


def test_contracts_of_a_party_list_contract_names():
    questions = by_type(cross_questions([vitamin(), netgrocer(), n2k()]), "contracts_of_party")
    (excite,) = [q for q in questions if "Excite" in q.question]
    assert excite.answer == sorted(CONTRACT_NAMES[golden.contract_key(f)] for f in (VITAMIN, NETGROCER, N2K))
    # A party in one contract only is not a cross-document question.
    assert not any("NetGrocer" in q.question for q in questions)


def test_party_clause_counts_include_zero():
    questions = by_type(cross_questions([vitamin(), netgrocer(), n2k()]), "count_party_clause")
    answers = {q.question: q.answer for q in questions}
    assert answers["How many of Excite's contracts have an Exclusivity clause?"] == 2
    assert answers["How many of Excite's contracts have a Non-Compete clause?"] == 0


def test_parties_with_a_clause():
    questions = by_type(cross_questions([vitamin(), netgrocer(), n2k()]), "parties_with_clause")
    answers = {q.question: q.answer for q in questions}
    assert answers["Which parties are in a contract with an Exclusivity clause?"] == [
        "Excite",
        "NetGrocer",
        "Vitamin Shoppe Industries",
    ]
    # No contract has it: no question (an empty list says nothing).
    assert not any("Non-Compete" in text for text in answers)


# --- Selection and file -------------------------------------------------------


def test_selection_is_fixed_by_seed_and_covers_every_type():
    questions = (
        single_questions(vitamin()) + single_questions(netgrocer()) + cross_questions([vitamin(), netgrocer(), n2k()])
    )
    first = select(questions, per_group=8, seed=6)
    assert [q.id for q in first] == [q.id for q in select(questions, per_group=8, seed=6)]
    assert len([q for q in first if q.group == "single"]) == 8
    single_types = {q.type for q in first if q.group == "single"}
    assert single_types == {
        "governing_law",
        "agreement_date",
        "effective_date",
        "expiration_date",
        "parties",
        "has_clause",
    }
    assert len({q.id for q in first}) == len(first)


def test_jsonl_has_one_question_per_line(tmp_path):
    path = tmp_path / "golden.jsonl"
    questions = single_questions(vitamin())[:2]
    write_jsonl(questions, path)
    lines = path.read_text().splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert set(first) == {"id", "group", "type", "question", "answer", "answer_kind", "contracts"}


# --- Fixes after reading the first generated set ------------------------------

FEDERATED = "FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT.PDF"
FEDERATED_AMENDMENT = (
    "FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT_AMENDMENT.PDF"
)


def test_possessive_of_a_name_ending_in_s():
    parties = "Federated Investment Management Company; Federated Advisory Services Company"
    rows = [row(FEDERATED, parties, "Pennsylvania"), row(FEDERATED_AMENDMENT, parties, "Pennsylvania")]
    texts = [q.question for q in by_type(cross_questions(rows), "count_party_clause")]
    assert "How many of Federated Advisory Services' contracts have an Insurance clause?" in texts
    assert not any("Services's" in text for text in texts)


def test_counts_alternate_zero_and_non_zero():
    questions = cross_questions([vitamin(), netgrocer(), n2k()])
    picked = [q for q in select(questions, per_group=40, seed=6) if q.type == "count_party_clause"]
    # The first picks hold both kinds, as yes/no answers do.
    assert {q.answer == 0 for q in picked[:2]} == {True, False}


def test_parties_with_clause_lists_at_most_eight_parties():
    many = [row(f"{key}.pdf", "", clauses=("Audit Rights",)) for key in list(CONTRACT_NAMES)[:2]]
    # Two contracts with five clean parties each: ten parties, over the cap.
    names = list(PARTY_NAMES)
    many[0]["Parties-Answer"] = "; ".join(names[:5])
    many[1]["Parties-Answer"] = "; ".join(names[5:10])
    questions = by_type(cross_questions(many), "parties_with_clause")
    assert not any("Audit Rights" in q.question for q in questions)


def test_lists_of_contracts_have_their_own_answer_kind():
    # Python cannot match our contract names with the titles the agent cites:
    # these answers are judged by the subagents, so they are marked apart.
    (excite,) = [
        q
        for q in by_type(cross_questions([vitamin(), netgrocer(), n2k()]), "contracts_of_party")
        if "Excite" in q.question
    ]
    assert excite.answer_kind == "contracts"


def test_excluded_questions_are_never_picked_and_say_why():
    from contract_graphrag.evaluation.golden import EXCLUDED

    assert all(reason.strip() for reason in EXCLUDED.values())
    questions = single_questions(netgrocer())
    dropped = questions[0].id
    EXCLUDED[dropped] = "test"
    try:
        assert dropped not in {q.id for q in select(questions, per_group=50, seed=6)}
    finally:
        del EXCLUDED[dropped]
