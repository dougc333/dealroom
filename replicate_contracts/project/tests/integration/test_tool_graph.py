"""The test graph of the tool tests is what they assume (see conftest.py)."""

import pytest

pytestmark = pytest.mark.integration


def test_excite_is_one_node_in_both_contracts(driver, tool_graph):
    records = driver.execute_query(
        "MATCH (p:Party {name: $name})-[:PARTY_TO]->(c:Contract) RETURN c.doc_id AS doc_id",
        name=tool_graph.name("Excite, Inc."),
    ).records
    assert sorted(r["doc_id"] for r in records) == sorted([tool_graph.vitamin_id, tool_graph.second_id])


def test_each_contract_has_its_own_law(driver, tool_graph):
    records = driver.execute_query(
        "MATCH (c:Contract)-[:GOVERNED_BY]->(j) WHERE c.doc_id IN $ids RETURN c.doc_id AS d, j.name AS law",
        ids=[tool_graph.vitamin_id, tool_graph.second_id],
    ).records
    assert {r["d"]: r["law"] for r in records} == {
        tool_graph.vitamin_id: tool_graph.name("California"),
        tool_graph.second_id: tool_graph.name("New York"),
    }
