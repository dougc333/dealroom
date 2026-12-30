"""get_contract_details says which fields the graph lacks, and that a missing
field is not an answer: phase 6 run 1, where the agent answered "not stated"
for three dates the contract text has."""

from contract_graphrag.chat.tools.graph_tools import missing_fields_hint


def test_no_hint_when_every_field_is_there():
    fields = {
        "agreement_date": "1998-09-23",
        "effective_date": "1998-09-23",
        "expiration_date": "1999-09-23",
        "jurisdiction": "California",
    }
    assert missing_fields_hint(fields) is None


def test_the_hint_names_the_missing_fields_and_sends_to_the_text():
    hint = missing_fields_hint(
        {"agreement_date": None, "effective_date": "2010-04-29", "expiration_date": None, "jurisdiction": "PRC"}
    )
    assert hint is not None
    assert "agreement_date" in hint and "expiration_date" in hint
    assert "effective_date" not in hint and "jurisdiction" not in hint
    # Not extracted is not "not in the contract": read the text.
    assert "not that the contract" in hint
    assert "search_chunks" in hint and "doc_id" in hint
