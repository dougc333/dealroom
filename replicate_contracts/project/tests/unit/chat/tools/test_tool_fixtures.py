"""The hand-written second contract of the tool tests must be a valid graph."""

import json

from paths import FIXTURES

from contract_graphrag.graph_model.schema import ContractGraph


def test_second_contract_fixture_is_valid():
    graph = ContractGraph.model_validate(json.loads((FIXTURES / "second_contract.json").read_text()))
    assert graph.counts()["Contract"] == 1
    assert graph.counts()["Clause"] == 2
    # Shares Excite with the Vitamin Shoppe fixture, so the two meet in the graph.
    assert "Excite, Inc." in [p.name for p in graph.parties]
