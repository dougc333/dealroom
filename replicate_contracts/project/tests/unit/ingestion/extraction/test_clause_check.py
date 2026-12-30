"""Tests for the second pass that checks each extracted clause (phase 3, Task 6b).

The audit of Task 6 found that most clauses CUAD does not have were wrong
labels ("Nothing in this Agreement is intended to confer benefits ... other
than the parties" filed as Third Party Beneficiary). The check asks one
small yes/no question per clause and drops the clauses that do not fit.
The OpenAI client is a fake, as in test_llm.py: no network, no cost.
"""

import json
import os
from types import SimpleNamespace

import httpx2  # the HTTP library the openai SDK itself uses; its errors take its Request
import openai
import pytest

from contract_graphrag.graph_model.schema import ContractGraph, clause_id
from contract_graphrag.ingestion.extraction.clause_check import (
    CHECK_PROMPT_ID,
    check_contract,
    check_file,
    drop_clauses,
    stale_checks,
)
from contract_graphrag.ingestion.extraction.facts import ClauseVerdict
from contract_graphrag.ingestion.extraction.llm import ExtractionError, check_clause
from contract_graphrag.ingestion.extraction.prompt import CATEGORY_DEFINITIONS, CHECK_INSTRUCTIONS

KEY = "TEST_CONTRACT"
TPB = clause_id(KEY, "Third Party Beneficiary")
TFC = clause_id(KEY, "Termination For Convenience")
PASSAGE_1 = "Nothing in this Agreement is intended to confer benefits upon any person other than the parties."
PASSAGE_2 = "Either party may terminate this Agreement upon ninety (90) days written notice."


def _graph() -> ContractGraph:
    """One contract, two parties, two clauses, each binding and benefiting both."""
    clauses = [(TPB, "Third Party Beneficiary", PASSAGE_1, "c1"), (TFC, "Termination For Convenience", PASSAGE_2, "c2")]
    rels = [{"type": "PARTY_TO", "source": p, "target": KEY, "chunk_id": "c0", "role": p} for p in ("A Inc.", "B Inc.")]
    for cid, _, _, chunk in clauses:
        rels.append({"type": "HAS_CLAUSE", "source": KEY, "target": cid, "chunk_id": chunk})
        for rel_type in ("BINDS", "BENEFITS"):
            rels += [{"type": rel_type, "source": cid, "target": p, "chunk_id": chunk} for p in ("A Inc.", "B Inc.")]
    return ContractGraph.model_validate(
        {
            "contracts": [{"doc_id": KEY, "title": "Test"}],
            "parties": [{"name": "A Inc."}, {"name": "B Inc."}],
            "clauses": [{"clause_id": c, "category": cat, "text": t, "chunk_id": ch} for c, cat, t, ch in clauses],
            "relationships": rels,
        }
    )


CHUNKS: list[dict] = [
    {"id": "c0", "index": 0, "section": None, "text": "This Agreement is between A Inc. and B Inc."},
    {"id": "c1", "index": 1, "section": None, "text": "16. GENERAL. " + PASSAGE_1},
    {"id": "c2", "index": 2, "section": None, "text": "9. TERM. " + PASSAGE_2},
]


class ScriptedResponses:
    """Answers fits=True or False by category; records what was sent.
    error is raised on every call, or only for the category fail_on."""

    def __init__(self, rejected: set[str], error=None, fail_on=None):
        self.rejected, self.error, self.fail_on, self.calls = rejected, error, fail_on, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None and (self.fail_on is None or self.fail_on in kwargs["input"]):
            raise self.error
        fits = not any(category in kwargs["input"] for category in self.rejected)
        return SimpleNamespace(output_parsed=ClauseVerdict(fits=fits, reason="scripted"))


def _client(rejected=frozenset(), error=None, fail_on=None):
    return SimpleNamespace(responses=ScriptedResponses(set(rejected), error, fail_on))


def test_check_clause_sends_category_definition_quote_and_passage():
    client = _client()
    clause = _graph().clauses[0]
    verdict = check_clause(clause, CHUNKS[1]["text"], client=client, model="m")
    assert verdict.fits is True
    (call,) = client.responses.calls
    assert call["instructions"] == CHECK_INSTRUCTIONS
    assert call["text_format"] is ClauseVerdict
    assert call["model"] == "m" and call["temperature"] == 0
    for part in ("Third Party Beneficiary", CATEGORY_DEFINITIONS["Third Party Beneficiary"], PASSAGE_1, "16. GENERAL"):
        assert part in call["input"]


def test_check_instructions_name_the_near_misses_found_in_the_audit():
    text = CHECK_INSTRUCTIONS.lower()
    assert "other than the parties" in text  # a disclaimer is not Third Party Beneficiary
    assert "non-exclusive" in text  # is not Exclusivity
    assert "force majeure" in text and "insolvency" in text  # are not Termination For Convenience


def test_check_clause_api_error_names_the_clause():
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    client = _client(error=openai.APIConnectionError(request=request))
    with pytest.raises(ExtractionError, match="Third Party Beneficiary"):
        check_clause(_graph().clauses[0], "text", client=client, model="m")


def test_drop_clauses_removes_the_clause_and_its_edges():
    out = drop_clauses(_graph(), {TPB})
    assert [c.category for c in out.clauses] == ["Termination For Convenience"]
    assert all(TPB not in (r.source, r.target) for r in out.relationships)
    # Everything else stays: parties, PARTY_TO, the other clause's 5 edges.
    counts = out.counts()
    assert (counts["Party"], counts["PARTY_TO"], counts["HAS_CLAUSE"], counts["BINDS"], counts["BENEFITS"]) == (
        2,
        2,
        1,
        2,
        2,
    )


def test_drop_nothing_keeps_the_graph():
    assert drop_clauses(_graph(), set()) == _graph()


def test_check_contract_drops_rejected_and_records_every_verdict():
    client = _client(rejected={"Third Party Beneficiary"})
    graph, verdicts = check_contract(_graph(), CHUNKS, client=client, model="m")
    assert [c.category for c in graph.clauses] == ["Termination For Convenience"]
    assert [(v["category"], v["fits"]) for v in verdicts] == [
        ("Third Party Beneficiary", False),
        ("Termination For Convenience", True),
    ]
    # The record keeps the dropped quote, so nothing is lost from the file.
    assert verdicts[0]["quote"] == PASSAGE_1 and verdicts[0]["chunk_id"] == "c1"
    json.dumps(verdicts)  # written to a file as is


def test_check_contract_reuses_saved_verdicts_without_calling():
    _, saved = check_contract(_graph(), CHUNKS, client=_client(rejected={"Third Party Beneficiary"}), model="m")
    client = _client()  # would say yes to everything
    graph, verdicts = check_contract(_graph(), CHUNKS, client=client, model="m", saved=saved)
    assert client.responses.calls == []
    assert verdicts == saved
    assert [c.category for c in graph.clauses] == ["Termination For Convenience"]


def test_saved_verdict_from_another_prompt_is_asked_again():
    # A changed prompt can change the answer: its old verdicts are not reused.
    _, saved = check_contract(_graph(), CHUNKS, client=_client(), model="m")
    assert all(v["prompt"] == CHECK_PROMPT_ID for v in saved)
    saved = [{**v, "prompt": "older"} for v in saved]
    client = _client()
    check_contract(_graph(), CHUNKS, client=client, model="m", saved=saved)
    assert len(client.responses.calls) == 2


def test_check_instructions_follow_cuad_liability_conventions():
    # Found in the first check: CUAD files these under the liability
    # categories, the literal reading of the questions did not.
    text = CHECK_INSTRUCTIONS.lower()
    assert "consequential" in text  # excluding these damages is Cap On Liability
    assert "indemn" in text  # an indemnity with no limit is Uncapped Liability
    assert "when in doubt" not in text  # made the check drop true clauses


def test_saved_verdict_for_another_quote_is_asked_again():
    _, saved = check_contract(_graph(), CHUNKS, client=_client(), model="m")
    saved[0] = {**saved[0], "quote": "an older quote"}
    client = _client()
    check_contract(_graph(), CHUNKS, client=client, model="m", saved=saved)
    assert len(client.responses.calls) == 1


def test_check_file_reads_the_latest_extraction(tmp_path):
    # Each step reads the output of the step before and writes its own folder:
    # a new extraction is checked, never an old copy of it.
    dirs = {name: tmp_path / name for name in ("facts_dir", "chunks_dir", "checks_dir", "out_dir")}
    for folder in dirs.values():
        folder.mkdir()
    (dirs["chunks_dir"] / "X.json").write_text(json.dumps(CHUNKS))
    raw = dirs["facts_dir"] / "X.json"

    raw.write_text(_graph().model_dump_json())
    check_file("X.json", client=_client(), model="m", **dirs)
    first = ContractGraph.model_validate_json((dirs["out_dir"] / "X.json").read_text())
    assert len(first.clauses) == 2

    # The extraction runs again and finds only one clause.
    raw.write_text(drop_clauses(_graph(), {TPB}).model_dump_json())
    check_file("X.json", client=_client(), model="m", **dirs)
    second = ContractGraph.model_validate_json((dirs["out_dir"] / "X.json").read_text())
    assert [c.category for c in second.clauses] == ["Termination For Convenience"]
    # The extraction's own output is never changed by the check.
    assert ContractGraph.model_validate_json(raw.read_text()) == drop_clauses(_graph(), {TPB})
    assert len(json.loads((dirs["checks_dir"] / "X.json").read_text())) == 1


def test_stale_checks_names_checked_graphs_older_than_or_without_an_extraction(tmp_path):
    # Review finding 3: a failed re-extraction deletes facts/X.json but left
    # facts_checked/X.json, which the load then read as current.
    facts, checked = tmp_path / "facts", tmp_path / "checked"
    facts.mkdir()
    checked.mkdir()
    for name in ("ok.json", "old.json"):
        (facts / name).write_text("{}")
        (checked / name).write_text("{}")
    (checked / "orphan.json").write_text("{}")
    os.utime(checked / "old.json", (1, 1))  # checked long before its extraction
    assert stale_checks(facts_dir=facts, out_dir=checked) == ["old.json", "orphan.json"]


def _dirs(tmp_path):
    dirs = {name: tmp_path / name for name in ("facts_dir", "chunks_dir", "checks_dir", "out_dir")}
    for folder in dirs.values():
        folder.mkdir()
    (dirs["chunks_dir"] / "X.json").write_text(json.dumps(CHUNKS))
    (dirs["facts_dir"] / "X.json").write_text(_graph().model_dump_json())
    return dirs


def test_verdicts_paid_for_are_kept_when_a_later_call_fails(tmp_path):
    # Review finding 6: a failure on clause 2 lost the verdict of clause 1.
    dirs = _dirs(tmp_path)
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    failing = _client(error=openai.APIConnectionError(request=request), fail_on="Termination For Convenience")
    with pytest.raises(ExtractionError):
        check_file("X.json", client=failing, model="m", **dirs)
    saved = json.loads((dirs["checks_dir"] / "X.json").read_text())
    assert [v["category"] for v in saved] == ["Third Party Beneficiary"]
    assert not (dirs["out_dir"] / "X.json").exists()  # no checked graph from a half check

    client = _client()
    check_file("X.json", client=client, model="m", **dirs)
    assert len(client.responses.calls) == 1  # only the clause not answered yet


def test_saved_verdict_from_another_model_is_asked_again():
    _, saved = check_contract(_graph(), CHUNKS, client=_client(), model="m")
    assert all(v["model"] == "m" for v in saved)
    client = _client()
    check_contract(_graph(), CHUNKS, client=client, model="other", saved=saved)
    assert len(client.responses.calls) == 2
