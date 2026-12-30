"""The sentence that proves a law or a party edge (phase 5, Task 10 fix).

GOVERNED_BY and PARTY_TO edges carry only a chunk_id. At load time each one
also keeps the sentence of its chunk that names the law or the party, so
filter_contracts can quote it and the agent's source passes the check.
"""

from paths import VITAMIN_FIXTURE as FIXTURE

from contract_graphrag.graph_model.quotes import quote_in_chunk
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.graph.evidence import LAW_WORDS, MAX_CHARS, edge_texts, naming_sentence
from contract_graphrag.ingestion.graph.neo4j_load import REL_QUERIES, graph_to_rows

VITAMIN = "VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT"

LAW_CHUNK = """16. Notices. All notices shall be in writing.
17. Governing Law. This Agreement shall be governed by and construed
in accordance with the laws of the State of California, without regard to its conflicts of law rules. 18. Entire Agreement."""  # noqa: E501 (a real chunk, kept on one line)


def test_the_sentence_that_names_the_law():
    text = naming_sentence(LAW_CHUNK, ["California"])
    # Sentences end at ". " before a capital or a digit; the line break inside
    # the sentence becomes a space.
    assert text == (
        "This Agreement shall be governed by and construed in accordance with "
        "the laws of the State of California, without regard to its conflicts of law rules."
    )
    assert quote_in_chunk(text, LAW_CHUNK)  # word for word, whitespace aside


def test_a_law_prefers_the_sentence_about_the_law():
    # Found on real data: the venue sentence came first and names the state too.
    chunk = (
        "Venue for any litigation shall be in San Francisco, California. "
        "This Agreement shall be governed by the laws of the State of California."
    )
    assert naming_sentence(chunk, ["California"], prefer=LAW_WORDS) == (
        "This Agreement shall be governed by the laws of the State of California."
    )
    # With no such sentence, the first one naming it is kept.
    assert (
        naming_sentence("Venue shall be in San Francisco, California.", ["California"], prefer=LAW_WORDS)
        == "Venue shall be in San Francisco, California."
    )


def test_governed_wins_over_organized_under_the_laws_and_short_law_names_are_tried():
    # Found on real data: "organized under the laws of" names where a company
    # was formed, not the contract's law; and the law clause wrote "PRC".
    chunk = (
        "Sina Ltd, a company organized under the laws of the People's Republic of China, and Leju Ltd. "
        "This Agreement shall be governed by the laws of the PRC."
    )
    graph = ContractGraph.model_validate_json(FIXTURE.read_text())
    data = graph.model_dump(mode="json")
    data["jurisdictions"] = [{"name": "People's Republic of China"}]
    for rel in data["relationships"]:
        if rel["type"] == "GOVERNED_BY":
            rel["target"], law_chunk = "People's Republic of China", rel["chunk_id"]
    texts = edge_texts(ContractGraph.model_validate(data), {law_chunk: chunk})
    assert texts[("GOVERNED_BY", VITAMIN, "People's Republic of China")] == (
        "This Agreement shall be governed by the laws of the PRC."
    )


def test_case_is_ignored_and_an_alias_is_tried_after_the_name():
    chunk = "SPONSORSHIP AGREEMENT between EXCITE, INC. and Vitamin Shoppe Industries Inc."
    sentence = naming_sentence(chunk, ["Excite, Inc.", "Excite"])
    assert sentence is not None
    assert "EXCITE, INC." in sentence
    assert (
        naming_sentence("Excite will deliver the banners.", ["Excite, Inc.", "Excite"])
        == "Excite will deliver the banners."
    )


def test_no_sentence_names_it():
    assert naming_sentence("governed by the laws of the state named above.", ["Delaware"]) is None


def test_a_long_sentence_is_cut_around_the_name():
    chunk = (
        "This Agreement "
        + "and its schedules " * 40
        + "is governed by the laws of Delaware and nothing else " * 3
        + "."
    )
    text = naming_sentence(chunk, ["Delaware"])
    assert text is not None
    assert len(text) <= MAX_CHARS and "Delaware" in text
    assert quote_in_chunk(text, chunk)


def test_only_law_and_party_edges_get_a_text():
    graph = ContractGraph.model_validate_json(FIXTURE.read_text())
    party_chunk, law_chunk = "a4d5c206-2a7f-52c0-9682-76936e062823", "60e0caa2-6f15-5582-9d8d-ce4573ca80ce"
    chunks = {
        party_chunk: "This Sponsorship Agreement is entered into by Excite, Inc. and Vitamin Shoppe Industries Inc.",
        law_chunk: LAW_CHUNK,
    }

    texts = edge_texts(graph, chunks)

    assert set(texts) == {
        ("PARTY_TO", "Excite, Inc.", VITAMIN),
        ("PARTY_TO", "Vitamin Shoppe Industries Inc.", VITAMIN),
        ("GOVERNED_BY", VITAMIN, "California"),
    }
    assert "State of California" in texts[("GOVERNED_BY", VITAMIN, "California")]


def test_the_text_travels_to_the_edge_rows_and_query():
    graph = ContractGraph.model_validate_json(FIXTURE.read_text())
    rows = graph_to_rows(graph, {("GOVERNED_BY", VITAMIN, "California"): "the laws of the State of California"})
    assert rows["GOVERNED_BY"][0]["text"] == "the laws of the State of California"
    assert all(row["text"] is None for row in rows["HAS_CLAUSE"])
    assert "r.text = row.text" in REL_QUERIES["GOVERNED_BY"]
