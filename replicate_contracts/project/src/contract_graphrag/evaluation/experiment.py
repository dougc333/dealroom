"""The pieces of a phase 6 experiment that need no network.

What: the golden set as LangSmith examples; one question run through an
agent, with its sources checked and any failure kept as an answer of None;
the items handed to the subagent judges; their verdicts as LangSmith
feedback. scripts/evaluate.py wires them to the real clients.

Why: the evaluation must score a failure as a wrong answer, not stop on
it (plan, Review Focus 6), and the subagents must see only checked sources,
the ones the user would see.
"""

import random
from collections.abc import Callable

from openai import APIStatusError, APITimeoutError

from contract_graphrag.chat.agent.agent import AgentAnswer, AgentLimitError
from contract_graphrag.chat.agent.sources import check_sources
from contract_graphrag.exceptions import SERVICE_ERRORS

DATASET_NAME = "contract-graphrag-golden"


def examples(golden: list[dict]) -> list[dict]:
    """Golden-set lines as LangSmith examples: the question goes in, the
    golden answer is the reference, the id and group are metadata."""
    return [
        {
            "inputs": {"question": q["question"]},
            "outputs": {"answer": q["answer"], "answer_kind": q["answer_kind"], "contracts": q["contracts"]},
            "metadata": {"id": q["id"], "group": q["group"], "type": q["type"]},
        }
        for q in golden
    ]


def pick(every: list, order: list[str], limit: int | None) -> list:
    """The examples in golden-set order (`order`: the ids as in the file),
    or `limit` of them taken from both groups in turn. The file already
    takes the question types in turn, so a short run mixes them too."""
    position = {id_: i for i, id_ in enumerate(order)}
    ordered = sorted(every, key=lambda e: position[e.metadata["id"]])
    if not limit:
        return ordered
    single = [e for e in ordered if e.metadata["group"] == "single"]
    cross = [e for e in ordered if e.metadata["group"] == "cross"]
    # The groups may differ in size: zip stops at the shorter one, on purpose.
    return [e for pair in zip(single, cross, strict=False) for e in pair][:limit]


def failed_answer(error: str) -> dict:
    """The outputs of a question that got no answer: scored wrong, no sources."""
    return {"answer": None, "sources": [], "dropped": 0, "tool_calls": [], "error": error}


def run_question(ask: Callable[[str], AgentAnswer], question: str) -> dict:
    """One question through one agent. A limit, a timeout, a service down or
    an OpenAI error status (429 rate limit, 5xx) is an answer of None with
    the error: scored wrong, never retried."""
    try:
        result = ask(question)
    except (AgentLimitError, APITimeoutError, APIStatusError, *SERVICE_ERRORS) as error:
        return failed_answer(f"{type(error).__name__}: {error}")
    kept, dropped = check_sources(result.sources, result.tool_results)
    return {
        "answer": result.answer,
        "sources": [s.model_dump() for s in kept],
        "dropped": len(dropped),
        "tool_calls": result.tool_calls,
        "error": None,
    }


def experiment_prefix(system: str, model: str, commit: str) -> str:
    """'rag-gpt-5.4-mini-a4ea399': which system, model and code ran."""
    return f"{system}-{model}-{commit}"


def subagent_items(rows: list[dict]) -> list[dict]:
    """What the subagent judges get (docs/evaluation/judge-instructions.md):
    each answer Python could not score, and each answer with sources.
    A failed run (answer None) is already wrong and has no sources."""
    items = []
    for row in rows:
        outputs, example = row["outputs"], row["example"]
        if outputs["answer"] is None:
            continue
        needs_answer = row["python"]["score"] is None
        needs_sources = bool(outputs["sources"])
        if not (needs_answer or needs_sources):
            continue
        items.append(
            {
                "example_id": example["id"],
                "run_id": row["run_id"],
                "question": example["question"],
                "golden_answer": example["answer"],
                "golden_contracts": example["contracts"],
                "answer": outputs["answer"],
                "sources": outputs["sources"],
                "judge": "both" if needs_answer and needs_sources else "answer" if needs_answer else "sources",
            }
        )
    return items


JUDGE_SEED = 6  # the same split every time, so a judge step can be redone


def judge_batches(items: list[dict], count: int) -> list[list[dict]]:
    """The judges' items in `count` batches, one per subagent. Both systems'
    items are shuffled together, so a judge cannot tell which system wrote
    an answer from its place in the file."""
    mixed = list(items)
    random.Random(JUDGE_SEED).shuffle(mixed)
    return [mixed[n::count] for n in range(count)]


def merge_verdicts(items: list[dict], batches: list[list[dict]]) -> list[dict]:
    """The judges' verdicts in one list, in the order of the items. Raises
    ValueError if a verdict has no run_id or an item has no verdict: a
    skipped item would silently keep Python's None."""
    verdicts = [v for batch in batches for v in batch]
    if any("run_id" not in v for v in verdicts):
        raise ValueError("a verdict has no run_id: the judges must copy it from the item")
    by_run = {v["run_id"]: v for v in verdicts}
    missing = [i["run_id"] for i in items if i["run_id"] not in by_run]
    extra = sorted(set(by_run) - {i["run_id"] for i in items})
    if missing or extra:
        raise ValueError(f"verdicts do not match the items: missing {missing}, extra {extra}")
    return [by_run[i["run_id"]] for i in items]


def feedback_items(verdicts: list[dict], sessions: dict[str, str]) -> list[dict]:
    """The subagents' verdicts as LangSmith feedback on each run: `correct`
    where they judged the answer, `source_support` (the share of supported
    sources, measurement 3) where they judged the sources. `sessions` maps a
    run id to its experiment's id: feedback without it is deprecated."""
    items = []
    for verdict in verdicts:
        target = {"run_id": verdict["run_id"], "session_id": sessions[verdict["run_id"]]}
        if verdict.get("correct") is not None:
            items.append({**target, "key": "correct", "score": int(verdict["correct"]), "comment": verdict["reason"]})
        sources = verdict.get("sources") or []
        if sources:
            share = sum(s["supported"] for s in sources) / len(sources)
            comment = " | ".join(f"{s['chunk_id']}: {s['reason']}" for s in sources)
            items.append({**target, "key": "source_support", "score": share, "comment": comment})
    return items


def final_scores(rows: list[dict], verdicts: list[dict]) -> list[dict]:
    """One line per answer with its final verdict: Python's when it could
    score, the subagents' otherwise; and the share of its sources the
    subagents found supported (None without sources)."""
    by_run = {v["run_id"]: v for v in verdicts}
    scored = []
    for row in rows:
        verdict = by_run.get(row["run_id"], {})
        python = row["python"]["score"]
        if python is not None:
            correct, reason = bool(python), row["python"]["comment"]
        else:
            correct, reason = verdict.get("correct"), verdict.get("reason", "not judged")
        sources = verdict.get("sources") or []
        scored.append(
            {
                "run_id": row["run_id"],
                "id": row["example"]["id"],
                "group": row["example"]["group"],
                "question": row["example"]["question"],
                "golden": row["example"]["answer"],
                "answer": row["outputs"]["answer"],
                "error": row["outputs"]["error"],
                "tool_calls": row["outputs"]["tool_calls"],
                "correct": correct,
                "reason": reason,
                "support": sum(s["supported"] for s in sources) / len(sources) if sources else None,
            }
        )
    return scored


def summary(scored: list[dict]) -> dict[str, dict]:
    """Per group and in all: questions, correct, not judged, errors, and
    the mean share of supported sources over the answers that have any."""
    table = {}
    for group in ("single", "cross", "all"):
        lines = [s for s in scored if group == "all" or s["group"] == group]
        supports = [s["support"] for s in lines if s["support"] is not None]
        table[group] = {
            "questions": len(lines),
            "correct": sum(s["correct"] is True for s in lines),
            "unjudged": sum(s["correct"] is None for s in lines),
            "errors": sum(bool(s["error"]) for s in lines),
            "support": sum(supports) / len(supports) if supports else None,
        }
    return table


SYSTEM_NAMES = {"rag": "Plain RAG", "graphrag": "GraphRAG"}


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def _flat(value) -> str:
    """One line for a table cell or a list item."""
    text = "; ".join(value) if isinstance(value, list) else str(value)
    return " ".join(text.split()).replace("|", "/")


def report_markdown(title: str, systems: dict[str, tuple[list[dict], dict]], causes: dict) -> str:
    """The results of one run: the table per group and system, then every
    wrong answer with its cause. `systems` maps "rag"/"graphrag" to its
    scored lines (final_scores) and stats (tokens, cost, p50, dropped,
    experiment); `causes` maps system -> question id -> {cause, note}."""
    lines = [
        f"## {title}",
        "",
        "| System | Single-passage | Cross-document | All | Sources supported | Sources dropped "
        "| Errors | Tokens | Cost | Median latency |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for system, (scored, stats) in systems.items():
        table = summary(scored)
        cells = [f"{table[g]['correct']} of {table[g]['questions']}" for g in ("single", "cross", "all")]
        lines.append(
            f"| {SYSTEM_NAMES[system]} | {' | '.join(cells)} | {_pct(table['all']['support'])} "
            f"| {stats['dropped']} | {table['all']['errors']} | {stats['tokens']:,} "
            f"| US$ {stats['cost']:.2f} | {stats['p50']:.1f} s |"
        )
    lines += [
        "",
        "Experiments in LangSmith (dataset `contract-graphrag-golden`): "
        + ", ".join(f"`{stats['experiment']}`" for _, stats in systems.values())
        + ".",
    ]
    for system, (scored, _) in systems.items():
        wrong = [s for s in scored if s["correct"] is not True]
        lines += ["", f"### {SYSTEM_NAMES[system]}: {len(wrong)} wrong answers", ""]
        for s in wrong:
            cause = causes.get(system, {}).get(s["id"], {"cause": "not classified", "note": ""})
            lines += [
                f"- **{_flat(s['question'])}** ({s['group']})",
                f"  - Expected: {_flat(s['golden'])}",
                f"  - Answer: {_flat(s['answer'] if s['answer'] is not None else s['error'])}",
                f"  - Scored: {_flat(s['reason'])}",
                f"  - Cause: **{cause['cause']}**. {_flat(cause['note'])}",
            ]
    return "\n".join(lines) + "\n"
