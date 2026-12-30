"""Tests for name normalization across contracts (phase 3, Task 1).

The same company or law written differently in two contracts must become one
node in Neo4j, or cross-contract questions count it twice. Only case,
punctuation and a trailing legal suffix are ignored, never a real word.
"""

from paths import VITAMIN_FIXTURE as FIXTURE

from contract_graphrag.graph_model.normalize import jurisdiction_name, normalize_graphs, party_key
from contract_graphrag.graph_model.schema import ContractGraph


def _graph(key: str, party: str, alias: str, law: str) -> ContractGraph:
    """A tiny one-contract graph: one party (with an in-contract alias) and one law."""
    return ContractGraph.model_validate(
        {
            "contracts": [{"doc_id": key, "title": key}],
            "parties": [{"name": party, "aliases": [alias]}],
            "jurisdictions": [{"name": law}],
            "relationships": [
                {"type": "PARTY_TO", "source": party, "target": key, "chunk_id": "c1", "role": alias},
                {"type": "GOVERNED_BY", "source": key, "target": law, "chunk_id": "c2"},
            ],
        }
    )


def test_party_key_ignores_case_punctuation_and_suffix():
    assert party_key("Excite, Inc.") == "excite"
    assert party_key("EXCITE INC") == "excite"
    assert party_key("Excite Inc") == "excite"


def test_party_key_ignores_apostrophes():
    # Found in the full load: one company became two nodes.
    assert party_key("Stremick's Heritage Foods, LLC") == party_key("Stremicks Heritage Foods, LLC")
    assert party_key("Stremick’s Heritage Foods, LLC") == "stremicks heritage foods"  # noqa: RUF001 (the curly apostrophe, on purpose)


def test_party_key_keeps_every_word():
    # Only the legal suffix goes; "Securities" and "Investors" make them different.
    assert party_key("Federated Securities Corp.") != party_key("Federated Investors, Inc.")
    assert party_key("Vitamin Shoppe Industries Inc.") == "vitamin shoppe industries"


def test_jurisdiction_name():
    assert jurisdiction_name("the laws of the State of New York") == "New York"
    assert jurisdiction_name("NY") == "New York"
    assert jurisdiction_name("New York") == "New York"
    assert jurisdiction_name("England and Wales") == "England and Wales"


def test_jurisdiction_name_for_china_and_trailing_law():
    # Task 5c: three spellings of China became three nodes in the first full load.
    for text in ("PRC Laws", "Prc", "PRC", "the laws of the People's Republic of China", "People's Republic of China"):
        assert jurisdiction_name(text) == "People's Republic of China", text
    assert jurisdiction_name("Delaware law") == "Delaware"
    assert jurisdiction_name("the laws of the State of Texas") == "Texas"


def test_one_party_across_two_contracts():
    graphs = {
        "A": _graph("A", "Excite, Inc.", "Excite", "California"),
        "B": _graph("B", "EXCITE INC", "Sponsor", "State of California"),
        "C": _graph("C", "Excite, Inc.", "Excite", "CA"),
    }
    out = normalize_graphs(graphs)

    assert list(out) == ["A", "B", "C"]  # same contracts, same order
    for graph in out.values():
        (party,) = graph.parties
        assert party.name == "Excite, Inc."  # the spelling seen most often
        assert party.aliases == ["EXCITE INC"]  # the other spelling
        assert graph.jurisdictions[0].name == "California"
        # The edges follow the new names, so the graph is still valid.
        assert {r.source for r in graph.relationships if r.type == "PARTY_TO"} == {"Excite, Inc."}
        assert {r.target for r in graph.relationships if r.type == "GOVERNED_BY"} == {"California"}


def test_in_contract_aliases_are_not_shared():
    # "Sponsor" names Excite only inside contract B (spec 4.5 #8).
    out = normalize_graphs({"B": _graph("B", "EXCITE INC", "Sponsor", "California")})
    assert "Sponsor" not in out["B"].parties[0].aliases
    # The role on the edge is untouched: it still says how Excite signed B.
    assert out["B"].relationships[0].role == "Sponsor"


def test_vitamin_fixture_is_unchanged_in_counts():
    graph = ContractGraph.model_validate_json(FIXTURE.read_text())
    out = normalize_graphs({"VITAMIN": graph})["VITAMIN"]
    assert out.counts() == graph.counts()
    assert [p.name for p in out.parties] == ["Excite, Inc.", "Vitamin Shoppe Industries Inc."]


def test_party_key_of_a_name_with_no_latin_letters_is_not_empty():
    # Review finding 4: two Chinese company names both became "" and merged.
    first, second = party_key("北京新浪互联信息服务有限公司"), party_key("上海某某科技有限公司")
    assert first and second and first != second
    assert party_key("北京新浪互联信息服务有限公司") == first  # still one key per name


def test_jurisdiction_name_keeps_short_acronyms_and_drops_a_leading_the():
    # Review finding 5.
    assert jurisdiction_name("UK") == "UK"
    assert jurisdiction_name("USA") == "USA"
    assert jurisdiction_name("the laws of the UK") == "UK"
    assert jurisdiction_name("NEW YORK") == "New York"  # shouting, not an acronym
