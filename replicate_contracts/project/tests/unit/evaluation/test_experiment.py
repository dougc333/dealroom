"""The parts of the LangSmith experiment runner that need no network: the
dataset examples, one question's run (errors included), and the subagents'
verdicts turned into feedback."""

import json
from pathlib import Path

import httpx2
import openai
import pytest

from contract_graphrag.chat.agent.agent import AgentAnswer, AgentLimitError, Source, ToolResult
from contract_graphrag.evaluation.experiment import (
    examples,
    experiment_prefix,
    failed_answer,
    feedback_items,
    judge_batches,
    merge_verdicts,
    run_question,
    subagent_items,
)

GOLDEN = [
    {
        "id": "governing_law:n2k",
        "group": "single",
        "type": "governing_law",
        "question": "What law governs the N2K agreement?",
        "answer": "New York",
        "answer_kind": "law",
        "contracts": ["n2k"],
    },
    {
        "id": "contracts_of_party:excite",
        "group": "cross",
        "type": "contracts_of_party",
        "question": "Which contracts is Excite a party to?",
        "answer": ["a", "b"],
        "answer_kind": "contracts",
        "contracts": ["x", "y"],
    },
]
PASSAGE = json.dumps(
    {
        "chunks": [
            {
                "chunk_id": "c1",
                "doc_id": "d1",
                "text": "This Agreement will be governed by the laws of the State of New York.",
            }
        ]
    }
)


def test_examples_put_the_question_in_and_the_golden_answer_out():
    (first, _) = examples(GOLDEN)
    assert first["inputs"] == {"question": "What law governs the N2K agreement?"}
    assert first["outputs"] == {"answer": "New York", "answer_kind": "law", "contracts": ["n2k"]}
    assert first["metadata"] == {"id": "governing_law:n2k", "group": "single", "type": "governing_law"}


def test_a_run_keeps_the_answer_the_checked_sources_and_the_path():
    def ask(question):
        return AgentAnswer(
            answer="New York law.",
            sources=[
                Source(chunk_id="c1", quote="governed by the laws of the State of New York"),
                Source(chunk_id="c1", quote="governed by California law"),
            ],
            tool_calls=["search_chunks"],
            tool_results=[ToolResult(tool="search_chunks", content=PASSAGE)],
        )

    out = run_question(ask, "What law governs the N2K agreement?")
    assert out["answer"] == "New York law."
    assert out["sources"] == [
        {"doc_id": "d1", "chunk_id": "c1", "quote": "governed by the laws of the State of New York"}
    ]
    assert out["dropped"] == 1  # the invented quote never reaches the judges
    assert out["tool_calls"] == ["search_chunks"] and out["error"] is None


def test_a_limit_or_a_service_error_is_an_answer_of_none_not_a_crash():
    def ask(question):
        raise AgentLimitError("no answer within 60 seconds")

    out = run_question(ask, "Anything?")
    assert out["answer"] is None and "60 seconds" in out["error"]


@pytest.mark.parametrize("status, error", [(429, openai.RateLimitError), (500, openai.InternalServerError)])
def test_an_openai_rate_limit_or_server_error_is_an_answer_of_none(status, error):
    # Review finding 1: these escaped, LangSmith kept outputs=None and the
    # script crashed after the paid run.
    response = httpx2.Response(status, request=httpx2.Request("POST", "https://api.openai.com/v1/responses"))

    def ask(question):
        raise error("busy", response=response, body=None)

    out = run_question(ask, "Anything?")
    assert out["answer"] is None and error.__name__ in out["error"]


def test_a_run_with_no_outputs_becomes_a_failed_answer_the_judges_skip():
    outputs = failed_answer("ValueError: boom")
    assert outputs == {"answer": None, "sources": [], "dropped": 0, "tool_calls": [], "error": "ValueError: boom"}
    row = {
        "run_id": "r1",
        "outputs": outputs,
        "python": {"score": 0, "comment": ""},
        "example": {"id": "e1", "question": "q", "answer": "a", "contracts": []},
    }
    assert subagent_items([row]) == []


def test_experiment_prefix_names_system_model_and_commit():
    assert experiment_prefix("rag", "gpt-5.4-mini", "a4ea399") == "rag-gpt-5.4-mini-a4ea399"


def test_subagents_get_what_python_could_not_score_and_every_answer_with_sources():
    rows = [
        {
            "run_id": "r1",
            "example": GOLDEN[0],
            "python": {"score": 1, "comment": "names New York"},
            "outputs": {"answer": "New York.", "sources": [{"chunk_id": "c1", "quote": "q"}]},
        },
        {
            "run_id": "r2",
            "example": GOLDEN[1],
            "python": {"score": None, "comment": "subagents"},
            "outputs": {"answer": "Two.", "sources": []},
        },
        {
            "run_id": "r3",
            "example": GOLDEN[0],
            "python": {"score": 0, "comment": "wrong"},
            "outputs": {"answer": None, "sources": []},
        },
    ]
    items = subagent_items(rows)
    assert [(i["run_id"], i["judge"]) for i in items] == [("r1", "sources"), ("r2", "answer")]
    assert items[1]["golden_answer"] == ["a", "b"] and items[1]["golden_contracts"] == ["x", "y"]


def test_feedback_from_the_verdicts():
    verdicts = [
        {
            "example_id": "e1",
            "run_id": "r1",
            "correct": None,
            "reason": "",
            "sources": [
                {"chunk_id": "c1", "supported": True, "reason": "states the law"},
                {"chunk_id": "c2", "supported": False, "reason": "other contract"},
            ],
        },
        {"example_id": "e2", "run_id": "r2", "correct": True, "reason": "both contracts", "sources": []},
    ]
    # session_id names each run's experiment: LangSmith deprecates feedback
    # without it (the warning seen in phase 6, ends after Feb 15, 2027).
    sessions = {"r1": "exp-a", "r2": "exp-b"}
    assert feedback_items(verdicts, sessions) == [
        {
            "run_id": "r1",
            "session_id": "exp-a",
            "key": "source_support",
            "score": 0.5,
            "comment": "c1: states the law | c2: other contract",
        },
        {"run_id": "r2", "session_id": "exp-b", "key": "correct", "score": 1, "comment": "both contracts"},
    ]


def test_a_limited_run_follows_the_golden_order_and_alternates_groups():
    # The golden file already takes the question types in turn; sorting by id
    # instead gave three "agreement_date" questions out of five (dry run).
    from types import SimpleNamespace

    from contract_graphrag.evaluation.experiment import pick

    order = ["s:law", "s:date", "s:parties", "c:count", "c:list"]
    group = {"s": "single", "c": "cross"}
    shuffled = [SimpleNamespace(metadata={"id": i, "group": group[i[0]]}) for i in reversed(order)]
    assert [e.metadata["id"] for e in pick(shuffled, order, 3)] == ["s:law", "c:count", "s:date"]
    assert [e.metadata["id"] for e in pick(shuffled, order, None)] == order


def _row(run_id, group, python_score, answer="x", sources=1, error=None, id_="q"):
    return {
        "run_id": run_id,
        "example": {"id": id_, "group": group, "question": "Q?", "answer": "A"},
        "outputs": {
            "answer": answer,
            "sources": [{"chunk_id": f"c{i}"} for i in range(sources)],
            "dropped": 0,
            "tool_calls": [],
            "error": error,
        },
        "python": {"score": python_score, "comment": "py"},
    }


def test_final_scores_take_python_first_then_the_judges():
    from contract_graphrag.evaluation.experiment import final_scores

    rows = [
        _row("r1", "single", 1),
        _row("r2", "single", None),
        _row("r3", "cross", 0, sources=0),
        _row("r4", "cross", 0, answer=None, sources=0, error="AgentLimitError: 60 s"),
    ]
    verdicts = [
        {"run_id": "r1", "correct": None, "reason": "", "sources": [{"supported": True}]},
        {"run_id": "r2", "correct": False, "reason": "lists one", "sources": [{"supported": False}]},
    ]
    scored = {s["run_id"]: s for s in final_scores(rows, verdicts)}
    assert scored["r1"]["correct"] is True and scored["r1"]["support"] == 1.0
    assert scored["r2"]["correct"] is False and scored["r2"]["reason"] == "lists one"
    assert scored["r2"]["support"] == 0.0
    assert scored["r3"]["support"] is None  # no sources: no support score
    assert scored["r4"]["correct"] is False and scored["r4"]["error"]


def test_summary_per_group():
    from contract_graphrag.evaluation.experiment import summary

    scored = [
        {"group": "single", "correct": True, "support": 1.0, "error": None},
        {"group": "single", "correct": False, "support": 0.5, "error": None},
        {"group": "cross", "correct": None, "support": None, "error": None},
        {"group": "cross", "correct": False, "support": None, "error": "timeout"},
    ]
    table = summary(scored)
    assert table["single"] == {"questions": 2, "correct": 1, "unjudged": 0, "errors": 0, "support": 0.75}
    assert table["cross"] == {"questions": 2, "correct": 0, "unjudged": 1, "errors": 1, "support": None}
    assert table["all"]["questions"] == 4 and table["all"]["correct"] == 1


def test_report_has_the_table_and_every_wrong_answer_with_its_cause():
    from contract_graphrag.evaluation.experiment import report_markdown

    scored = [
        {
            "id": "q1",
            "group": "single",
            "question": "What law?",
            "golden": "New York",
            "answer": "California.",
            "correct": False,
            "reason": "does not name New York",
            "support": None,
            "error": None,
            "tool_calls": ["search_chunks"],
        },
        {
            "id": "q2",
            "group": "cross",
            "question": "How many?",
            "golden": 2,
            "answer": "2.",
            "correct": True,
            "reason": "counts 2",
            "support": 1.0,
            "error": None,
            "tool_calls": ["filter_contracts"],
        },
    ]
    stats = {"tokens": 1000, "cost": 0.01, "p50": 2.5, "dropped": 1, "experiment": "rag-x"}
    causes = {"rag": {"q1": {"cause": "retrieval", "note": "the law passage was not found"}}}
    text = report_markdown("Run 1", {"rag": (scored, stats)}, causes)
    assert "| Plain RAG | 0 of 1 | 1 of 1 | 1 of 2 |" in text
    assert "retrieval" in text and "the law passage was not found" in text
    assert "What law?" in text and "How many?" not in text  # only wrong answers are listed


# --- Review finding 6: the judge step from code -------------------------------


def _items(*run_ids):
    return [{"example_id": f"e-{r}", "run_id": r} for r in run_ids]


def test_judge_batches_mix_both_systems_and_lose_nothing():
    items = _items("rag1", "rag2", "rag3") + _items("gr1", "gr2", "gr3")
    batches = judge_batches(items, 4)
    assert len(batches) == 4
    assert sorted(i["run_id"] for b in batches for i in b) == sorted(i["run_id"] for i in items)
    assert batches == judge_batches(items, 4)  # the same split every time (fixed seed)
    assert [i["run_id"] for i in batches[0]] != ["rag1", "rag2"]  # shuffled, not in file order


def test_merge_verdicts_needs_one_verdict_per_item():
    items = _items("r1", "r2")
    good = [[{"run_id": "r1", "correct": True}], [{"run_id": "r2", "correct": None}]]
    assert [v["run_id"] for v in merge_verdicts(items, good)] == ["r1", "r2"]
    with pytest.raises(ValueError, match="r2"):
        merge_verdicts(items, [[{"run_id": "r1", "correct": True}]])  # a judge skipped one
    with pytest.raises(ValueError, match="run_id"):
        merge_verdicts(items, [[{"example_id": "e-r1"}], [{"run_id": "r2"}]])  # no run_id


def test_judge_instructions_ask_for_the_run_id():
    text = Path("docs/evaluation/judge-instructions.md").read_text()
    assert '"run_id"' in text
