"""Tests for extracting one whole contract (Task 6), with a fake LLM.

The fake client answers like the real one (client.responses.parse ->
response.output_parsed and response.usage) with facts written by hand, so
these tests need no network, no key and cost nothing. They check the order
of the calls (the header first, then every chunk), that the answers reach
the graph, and that the token meter adds up every call.
"""

import json
from types import SimpleNamespace

import pytest

from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.extraction import extract
from contract_graphrag.ingestion.extraction.extract import MeteredClient, extract_contract, extract_to_file
from contract_graphrag.ingestion.extraction.facts import (
    ChunkFacts,
    ClauseFact,
    ContractHeader,
    JurisdictionFact,
    PartyFact,
)
from contract_graphrag.ingestion.extraction.llm import ExtractionError

KEY = "vitaminshoppe-test"
CHUNKS: list[dict] = [
    {
        "id": "c0",
        "index": 0,
        "section": None,
        "text": 'Sponsorship Agreement between Excite, Inc. ("Excite") and Vitamin Shoppe Industries Inc. ("Client").',
    },
    {
        "id": "c1",
        "index": 1,
        "section": "16. GENERAL",
        "text": "Neither party may assign this Agreement. "
        "This Agreement is governed by the laws of the State of California.",
    },
]
HEADER = ContractHeader(
    title="Sponsorship Agreement",
    contract_type="Sponsorship",
    agreement_date=None,
    effective_date=None,
    parties=[
        PartyFact(name="Excite, Inc.", role="Excite", aliases=["Excite"], quote='Excite, Inc. ("Excite")'),
        PartyFact(
            name="Vitamin Shoppe Industries Inc.",
            role="Client",
            aliases=["Client"],
            quote='Vitamin Shoppe Industries Inc. ("Client")',
        ),
    ],
    quote="Sponsorship Agreement between Excite, Inc.",
)
CHUNK_1_FACTS = ChunkFacts(
    clauses=[
        ClauseFact(
            category="Anti-Assignment",
            quote="Neither party may assign this Agreement.",
            binds=["Excite", "Client"],
            benefits=["Excite", "Client"],
        )
    ],
    jurisdiction=JurisdictionFact(name="California", quote="the laws of the State of California"),
    term=None,
)
NO_FACTS = ChunkFacts(clauses=[], jurisdiction=None, term=None)


class FakeResponses:
    """Stands in for client.responses: the header for the header shape,
    otherwise the facts of the chunk whose text is in the input."""

    def __init__(self):
        self.calls = []  # (shape, input) of each call, in order

    def parse(self, **kwargs):
        shape, text = kwargs["text_format"], kwargs["input"]
        self.calls.append((shape, text))
        if shape is ContractHeader:  # noqa: SIM108 (clearer than a nested ternary)
            answer = HEADER
        else:
            answer = CHUNK_1_FACTS if CHUNKS[1]["text"] in text else NO_FACTS
        usage = SimpleNamespace(input_tokens=100, output_tokens=10)
        return SimpleNamespace(output_parsed=answer, usage=usage)


def write_chunks(tmp_path):
    path = tmp_path / f"{KEY}.json"
    path.write_text(json.dumps(CHUNKS), encoding="utf-8")
    return path


def test_header_first_then_every_chunk(tmp_path):
    responses = FakeResponses()
    extract_contract(write_chunks(tmp_path), SimpleNamespace(responses=responses), model="test-model")

    shapes = [shape for shape, _ in responses.calls]
    assert shapes == [ContractHeader, ChunkFacts, ChunkFacts]  # 1 header + 2 chunks
    assert CHUNKS[0]["text"] in responses.calls[0][1]  # the header reads the first chunk


def test_answers_reach_the_graph(tmp_path):
    graph, report = extract_contract(
        write_chunks(tmp_path), SimpleNamespace(responses=FakeResponses()), model="test-model"
    )

    assert graph.contracts[0].doc_id == KEY  # the file name is the contract key
    assert {p.name for p in graph.parties} == {"Excite, Inc.", "Vitamin Shoppe Industries Inc."}
    assert [c.category for c in graph.clauses] == ["Anti-Assignment"]
    assert [j.name for j in graph.jurisdictions] == ["California"]
    assert report.discarded_quotes == [] and report.value_mismatches == []


def test_metered_client_adds_up_every_call(tmp_path):
    client = MeteredClient(SimpleNamespace(responses=FakeResponses()))
    extract_contract(write_chunks(tmp_path), client, model="test-model")

    assert (client.usage.calls, client.usage.input_tokens, client.usage.output_tokens) == (3, 300, 30)


def test_failed_contract_removes_its_old_output(tmp_path):
    # A graph left from an earlier run would look current after a failed
    # run (review finding 10), so the old file goes before the error is raised.
    out_dir = tmp_path / "facts"
    out_dir.mkdir()
    old = out_dir / f"{KEY}.json"
    old.write_text("{}", encoding="utf-8")
    refusing = SimpleNamespace(parse=lambda **kwargs: SimpleNamespace(output_parsed=None, usage=None))

    with pytest.raises(ExtractionError):
        extract_to_file(write_chunks(tmp_path), SimpleNamespace(responses=refusing), model="m", out_dir=out_dir)
    assert not old.exists()


def test_successful_contract_writes_its_graph(tmp_path):
    out_dir = tmp_path / "facts"
    out_dir.mkdir()
    extract_to_file(write_chunks(tmp_path), SimpleNamespace(responses=FakeResponses()), model="m", out_dir=out_dir)
    saved = ContractGraph.model_validate_json((out_dir / f"{KEY}.json").read_text(encoding="utf-8"))
    assert [c.category for c in saved.clauses] == ["Anti-Assignment"]


def test_invalid_graph_fails_only_that_contract(tmp_path, monkeypatch):
    # Any graph the schema rejects must become an ExtractionError naming the
    # contract, so the batch run reports it and goes on (findings 1 and 6).
    def invalid_build(*args):
        ContractGraph.model_validate({"contracts": "not a list"})

    monkeypatch.setattr(extract, "build_contract_graph", invalid_build)
    with pytest.raises(ExtractionError, match=KEY):
        extract_contract(write_chunks(tmp_path), SimpleNamespace(responses=FakeResponses()), model="m")


def test_report_is_written_to_the_report_dir(tmp_path):
    # Phase 3 needs the quote-check numbers of every contract (share of facts
    # discarded); the report goes to its own folder, because the load reads
    # every .json in the facts folder as a graph.
    out_dir, report_dir = tmp_path / "facts", tmp_path / "reports"
    out_dir.mkdir()
    extract_to_file(
        write_chunks(tmp_path),
        SimpleNamespace(responses=FakeResponses()),
        model="m",
        out_dir=out_dir,
        report_dir=report_dir,
    )
    saved = json.loads((report_dir / f"{KEY}.json").read_text(encoding="utf-8"))
    assert saved["kept"] > 0 and saved["discarded_quotes"] == []
    assert sorted(p.name for p in out_dir.iterdir()) == [f"{KEY}.json"]  # only the graph


def test_skip_existing_keeps_only_contracts_without_a_graph(tmp_path):
    # --skip-existing: a contract that already has a graph costs no LLM call.
    out_dir = tmp_path / "facts"
    out_dir.mkdir()
    (out_dir / "done.json").write_text("{}", encoding="utf-8")
    paths = [tmp_path / "done.json", tmp_path / "todo.json"]
    assert extract.pending(paths, out_dir) == [tmp_path / "todo.json"]


def test_header_reads_the_whole_preamble(tmp_path):
    # Task 5b: a heading-only chunk 0 must not hide the parties in chunk 1.
    chunks = [
        {"id": "h0", "index": 0, "section": None, "text": "# EXHIBIT 10.1"},
        *[{**c, "index": c["index"] + 1} for c in CHUNKS],
    ]
    path = tmp_path / f"{KEY}.json"
    path.write_text(json.dumps(chunks), encoding="utf-8")
    responses = FakeResponses()
    extract_contract(path, SimpleNamespace(responses=responses), model="m")

    header_input = responses.calls[0][1]
    assert "# EXHIBIT 10.1" in header_input and CHUNKS[0]["text"] in header_input
