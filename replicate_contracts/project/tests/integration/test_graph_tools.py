"""The graph tools on the two-contract test graph (see conftest.py), where
every right answer is known in advance."""

import uuid

import pytest
from conftest import prefixed

from contract_graphrag.chat.tools import graph_tools
from contract_graphrag.chat.tools.graph_tools import filter_contracts, get_contract_details, get_graph_context
from contract_graphrag.chat.tools.inputs import ToolInputError
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.graph.neo4j_load import load_contract

pytestmark = pytest.mark.integration


# --- get_contract_details ---------------------------------------------------


def test_contract_details_of_vitamin_shoppe(driver, tool_graph):
    details = get_contract_details(tool_graph.vitamin_id, driver=driver)
    n = tool_graph.name

    assert details.doc_id == tool_graph.vitamin_id
    assert details.title == "Sponsorship Agreement"
    assert str(details.agreement_date) == "1998-09-23"
    assert details.expiration_date is None
    assert details.jurisdiction == n("California")
    assert {(p.name, p.role) for p in details.parties} == {
        (n("Excite, Inc."), "Excite"),
        (n("Vitamin Shoppe Industries Inc."), "Client"),
    }
    assert sorted(c.category for c in details.clauses) == [
        "Anti-Assignment",
        "Cap On Liability",
        "License Grant",
        "Uncapped Liability",
    ]
    anti = next(c for c in details.clauses if c.category == "Anti-Assignment")
    assert anti.text.startswith("Neither party may assign")
    assert anti.chunk_id == n("60e0caa2-6f15-5582-9d8d-ce4573ca80ce")
    assert (
        sorted(anti.binds) == sorted(anti.benefits) == sorted([n("Excite, Inc."), n("Vitamin Shoppe Industries Inc.")])
    )
    assert details.amends == [] and details.amended_by == []


def test_contract_details_one_sided_clause(driver, tool_graph):
    details = get_contract_details(tool_graph.second_id, driver=driver)
    non_compete = next(c for c in details.clauses if c.category == "Non-Compete")
    assert non_compete.binds == [tool_graph.name("Acme Search Corp.")]
    assert non_compete.benefits == [tool_graph.name("Excite, Inc.")]


def test_contract_details_answer_is_json_ready(driver, tool_graph):
    data = get_contract_details(tool_graph.vitamin_id, driver=driver).model_dump(mode="json")
    assert data["agreement_date"] == "1998-09-23"  # dates as ISO text for the LLM


def test_contract_details_unknown_contract(driver, tool_graph):
    with pytest.raises(ToolInputError, match="No contract"):
        get_contract_details(str(uuid.uuid4()), driver=driver)


def test_contract_details_bad_doc_id_never_reaches_neo4j(driver):
    with pytest.raises(ToolInputError, match="doc_id"):
        get_contract_details("x' OR 1=1", driver=driver)


# --- filter_contracts -------------------------------------------------------
# Every call names a test party or law: without one, the real 30 contracts
# in the same Neo4j would be counted too.


def test_filter_by_party_written_loosely(driver, tool_graph):
    result = filter_contracts(party=tool_graph.name("excite"), driver=driver)
    assert result.count == 2
    assert {c.doc_id for c in result.contracts} == {tool_graph.vitamin_id, tool_graph.second_id}


def test_filter_side_binds_vs_benefits(driver, tool_graph):
    excite = tool_graph.name("Excite")
    binds = filter_contracts(party=excite, clause_category="Anti-Assignment", side="BINDS", driver=driver)
    benefits = filter_contracts(party=excite, clause_category="Anti-Assignment", side="BENEFITS", driver=driver)
    # Vitamin Shoppe binds both parties; the second contract binds only Acme.
    assert binds.count == 1 and binds.contracts[0].doc_id == tool_graph.vitamin_id
    assert benefits.count == 2


def test_filter_item_cites_the_matching_clause(driver, tool_graph):
    result = filter_contracts(
        party=tool_graph.name("Acme Search"), clause_category="non compete", side="binds", driver=driver
    )
    [item] = result.contracts
    assert item.chunk_ids == [tool_graph.name("c2000000-0000-4000-8000-000000000003")]
    assert item.counterparties == [tool_graph.name("Excite, Inc.")]
    assert item.jurisdiction == tool_graph.name("New York")
    # The clause's own text comes along, so the answer can quote it word for word.
    assert [(q.chunk_id, q.text) for q in item.quotes] == [
        (
            tool_graph.name("c2000000-0000-4000-8000-000000000003"),
            "During the term, Provider shall not offer search services to any other web portal.",
        )
    ]


def test_filter_by_jurisdiction(driver, tool_graph):
    result = filter_contracts(jurisdiction=tool_graph.name("New York"), driver=driver)
    assert [c.doc_id for c in result.contracts] == [tool_graph.second_id]
    # The source of the match: the chunk the GOVERNED_BY fact was read from.
    assert result.contracts[0].chunk_ids == [tool_graph.name("c2000000-0000-4000-8000-000000000003")]
    # And the sentence of that chunk naming the law, to quote (phase 5, Task 10).
    law = tool_graph.name("New York")
    assert [(q.chunk_id, q.text) for q in result.contracts[0].quotes] == [
        (
            tool_graph.name("c2000000-0000-4000-8000-000000000003"),
            f"This Agreement shall be governed by the laws of {law}.",
        )
    ]


def test_filter_by_party_cites_the_party_to_fact(driver, tool_graph):
    result = filter_contracts(party=tool_graph.name("Acme Search"), driver=driver)
    assert result.contracts[0].chunk_ids == [tool_graph.name("c2000000-0000-4000-8000-000000000001")]
    # Without a clause filter, the quote is the sentence naming the party.
    party = tool_graph.name("Acme Search Corp.")
    assert [(q.chunk_id, q.text) for q in result.contracts[0].quotes] == [
        (tool_graph.name("c2000000-0000-4000-8000-000000000001"), f"This Agreement is made by {party}.")
    ]


def test_filter_by_date_alone_still_cites_a_source(driver, tool_graph):
    # No fact edge proves a date; the contract's parties chunk (its header) is cited.
    result = filter_contracts(party=tool_graph.name("Acme Search"), expires_before="2002-01-01", driver=driver)
    assert result.contracts[0].chunk_ids


def test_filter_dates_skip_unknown_expiration(driver, tool_graph):
    excite = tool_graph.name("Excite")
    # Only the second contract has an expiration date (2001-02-28).
    assert filter_contracts(party=excite, expires_before="2002-01-01", driver=driver).count == 1
    assert filter_contracts(party=excite, expires_after="2001-12-31", driver=driver).count == 0


def test_filter_limit_cuts_the_list_not_the_count(driver, tool_graph):
    result = filter_contracts(party=tool_graph.name("Excite"), limit=1, driver=driver)
    assert result.count == 2
    assert len(result.contracts) == 1


def test_filter_bad_category_lists_the_valid_ones(driver, tool_graph):
    with pytest.raises(ToolInputError, match="Valid values"):
        filter_contracts(party=tool_graph.name("Excite"), clause_category="nda", driver=driver)


# --- get_graph_context ------------------------------------------------------

LICENSE_CHUNK = "0eab1602-0b39-5b5a-9f06-56c04e314ffd"  # Vitamin Shoppe's License Grant


def test_context_hop_one_is_the_facts_of_the_chunk(driver, tool_graph):
    chunk = tool_graph.name(LICENSE_CHUNK)
    context = get_graph_context([chunk], hops=1, driver=driver)
    # HAS_CLAUSE, then BINDS and BENEFITS for both parties: all from this chunk.
    assert len(context.statements) == 5
    assert all(s.endswith(f"[{chunk}]") for s in context.statements)
    assert any("-BINDS->" in s and tool_graph.name("Excite, Inc.") in s for s in context.statements)
    assert not any("GOVERNED_BY" in s for s in context.statements)
    assert context.chunks_without_facts == []


def test_context_hop_two_adds_the_neighbours(driver, tool_graph):
    context = get_graph_context([tool_graph.name(LICENSE_CHUNK)], hops=2, driver=driver)
    text = "\n".join(context.statements)
    assert f"-GOVERNED_BY-> {tool_graph.name('California')}" in text  # the law, from another chunk
    # Excite also signed the second contract: two hops away from this chunk.
    assert text.count(f"{tool_graph.name('Excite, Inc.')} -PARTY_TO") == 2


def test_context_names_chunks_without_facts(driver, tool_graph):
    empty = tool_graph.name("chunk-with-no-fact")
    context = get_graph_context([tool_graph.name(LICENSE_CHUNK), empty], driver=driver)
    assert context.statements  # the other chunk still answers
    assert context.chunks_without_facts == [empty]
    assert context.hint is not None
    assert "get_contract_details" in context.hint


def test_context_is_cut_and_says_so(driver, tool_graph, monkeypatch):
    monkeypatch.setattr(graph_tools, "MAX_STATEMENTS", 3)
    context = get_graph_context([tool_graph.name(LICENSE_CHUNK)], hops=2, driver=driver)
    assert len(context.statements) == 3
    assert context.truncated


LAW_CHUNK = "60e0caa2-6f15-5582-9d8d-ce4573ca80ce"  # Vitamin Shoppe: governing law + anti-assignment


def test_context_does_not_spread_through_the_law(driver, tool_graph):
    # A third contract under the same law. Through the law node, hop 2 would
    # pull in every contract governed by it (81 under New York in full CUAD)
    # and push the asked contract's own parties out of the 40 statements.
    other = ContractGraph(
        contracts=[{"doc_id": "OTHER_CALIFORNIA_CONTRACT", "title": "Other"}],
        jurisdictions=[{"name": "California"}],
        relationships=[
            {"type": "GOVERNED_BY", "source": "OTHER_CALIFORNIA_CONTRACT", "target": "California", "chunk_id": "c3"}
        ],
    )
    load_contract(driver, prefixed(other, tool_graph.prefix))

    context = get_graph_context([tool_graph.name(LAW_CHUNK)], hops=2, driver=driver)
    text = "\n".join(context.statements)
    assert "OTHER_CALIFORNIA_CONTRACT" not in text
    assert "-PARTY_TO" in text  # the contract's own parties are there


def test_an_empty_filter_on_a_known_party_says_why_and_names_its_contracts(driver, tool_graph):
    # Task 11: "the Vitamin Shoppe agreement" filtered with a guessed clause
    # type gave count 0, and the agent concluded the contract did not exist.
    result = filter_contracts(party=tool_graph.name("Acme Search"), clause_category="Exclusivity", driver=driver)
    assert result.count == 0
    assert result.hint is not None
    assert "Acme Search Corp." in result.hint and tool_graph.second_id in result.hint
    assert "search_chunks" in result.hint


def test_no_hint_when_something_matches(driver, tool_graph):
    assert filter_contracts(party=tool_graph.name("Acme Search"), driver=driver).hint is None
