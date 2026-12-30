"""Phase 6: run one system on the golden set as a LangSmith experiment.

    uv run --env-file .env python scripts/evaluate.py --system graphrag [--limit 5]
    uv run --env-file .env python scripts/evaluate.py --system rag [--limit 5]
    uv run python scripts/evaluate.py --judge-batches <run> --experiments <graphrag> <rag>
    uv run python scripts/evaluate.py --merge-verdicts <run>
    uv run --env-file .env python scripts/evaluate.py --feedback <verdicts.json> --experiments <rag> <graphrag>
    uv run --env-file .env python scripts/evaluate.py --report run1 --verdicts <file> \
        --causes <file> --experiments <rag experiment> <graphrag experiment>

A run uploads the golden set as a dataset (once), asks every question to the
chosen agent (paid: about US$ 0.017 a question with gpt-5.4-mini), scores what
Python can (evaluation/scoring.py) and saves two files in data/interim/phase6/:
the rows of the experiment, and the items for the subagent judges.
--feedback adds the subagents' verdicts to the experiment's runs.

The LangSmith key and project come from the environment (--env-file .env).
"""

import argparse
import json
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from langsmith import Client
from neo4j import GraphDatabase

from contract_graphrag.chat.agent.agent import ask, build_agent, chat_model
from contract_graphrag.chat.agent.prompt import BASELINE_PROMPT, SYSTEM_PROMPT
from contract_graphrag.chat.agent.tools import ToolClients, build_baseline_tools, build_tools
from contract_graphrag.chat.config import get_chat_settings
from contract_graphrag.clients import embeddings_client
from contract_graphrag.config import get_settings
from contract_graphrag.evaluation.experiment import (
    DATASET_NAME,
    examples,
    experiment_prefix,
    failed_answer,
    feedback_items,
    final_scores,
    judge_batches,
    merge_verdicts,
    pick,
    report_markdown,
    run_question,
    subagent_items,
)
from contract_graphrag.evaluation.golden import OUT_PATH as GOLDEN_PATH
from contract_graphrag.evaluation.scoring import answer_evaluator
from contract_graphrag.http_client import open_http_client
from contract_graphrag.neo4j_db.config import get_neo4j_settings
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.vector_store import OpenArchVectorStore

OUT_DIR = Path("data/interim/phase6")
REPORT_PATH = Path("docs/evaluation/phase-6-results.md")
RUN_TITLES = {"run1": "Run 1: before any fix", "run2": "Run 2: after the fixes"}


def upload_dataset(client: Client, golden: list[dict]) -> None:
    """Create the dataset, or add the questions it lacks: running twice
    never duplicates an example."""
    if not client.has_dataset(dataset_name=DATASET_NAME):
        client.create_dataset(DATASET_NAME, description="Phase 6 golden set, built from the CUAD annotations")
    have = {(e.metadata or {}).get("id") for e in client.list_examples(dataset_name=DATASET_NAME)}
    missing = [e for e in examples(golden) if e["metadata"]["id"] not in have]
    if missing:
        client.create_examples(dataset_name=DATASET_NAME, examples=missing)
    print(f"dataset {DATASET_NAME}: {len(have) + len(missing)} examples ({len(missing)} added)")


def commit() -> str:
    return subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607 (git from PATH, a local script)
        capture_output=True,
        text=True,
    ).stdout.strip()


def run(system: str, limit: int | None) -> None:
    settings = get_settings()
    limits = get_chat_settings()
    neo4j = get_neo4j_settings()
    client = Client()
    golden = [json.loads(line) for line in GOLDEN_PATH.read_text().splitlines()]
    upload_dataset(client, golden)
    every = list(client.list_examples(dataset_name=DATASET_NAME))
    data = pick(every, [q["id"] for q in golden], limit)

    with (
        open_http_client() as http,
        GraphDatabase.driver(
            neo4j.neo4j_uri, auth=(neo4j.neo4j_user, neo4j.neo4j_password.get_secret_value())
        ) as driver,
    ):
        clients = ToolClients(
            driver=driver,
            store=OpenArchVectorStore(OpenArchClient.from_settings(get_openarch_settings(), http)),
            openai_client=embeddings_client(settings, limits.agent_timeout_s, http),
            settings=settings,
        )
        model = chat_model(settings, limits.agent_timeout_s, http)
        if system == "rag":
            agent = build_agent(build_baseline_tools(clients), settings, model=model, system_prompt=BASELINE_PROMPT)
        else:
            agent = build_agent(build_tools(clients), settings, model=model, system_prompt=SYSTEM_PROMPT)

        def target(inputs: dict) -> dict:
            # A new thread per question: no question sees another's tool results.
            return run_question(lambda q: ask(agent, q, str(uuid.uuid4()), limits), inputs["question"])

        print(f"{system}: {len(data)} questions, about US$ {0.017 * len(data):.2f}")
        results = client.evaluate(
            target,
            data=data,
            evaluators=[answer_evaluator],
            experiment_prefix=experiment_prefix(system, settings.llm_model, commit()),
            metadata={"system": system, "model": settings.llm_model, "commit": commit()},
            max_concurrency=2,
        )
        rows: list[dict[str, Any]] = []
        for row in results:
            example, evaluation = row["example"], row["evaluation_results"]["results"][0]
            # Every example of the dataset has both (upload_dataset writes them).
            metadata, inputs, outputs = example.metadata or {}, example.inputs or {}, example.outputs or {}
            rows.append(
                {
                    "run_id": str(row["run"].id),
                    "example": {
                        "id": metadata["id"],
                        "group": metadata["group"],
                        "question": inputs["question"],
                        **outputs,
                    },
                    # A run that raised has no outputs: kept as a failed answer, so
                    # the judges' items and the report still work (review finding 1).
                    "outputs": row["run"].outputs or failed_answer(f"no outputs: {row['run'].error}"),
                    "python": {"score": evaluation.score, "comment": evaluation.comment},
                }
            )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    name = results.experiment_name
    (OUT_DIR / f"{name}.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    items = subagent_items(rows)
    (OUT_DIR / f"{name}-for-judges.json").write_text(json.dumps(items, indent=2, ensure_ascii=False))
    scored = [r["python"]["score"] for r in rows if r["python"]["score"] is not None]
    print(
        f"experiment {name}: {len(rows)} answers, Python scored {len(scored)} "
        f"({sum(scored)} correct); {len(items)} items for the subagents"
    )


def add_feedback(path: Path, experiments: list[str]) -> None:
    client = Client()
    # Each run's experiment id, from the rows saved by the run: LangSmith
    # deprecates feedback that does not name it (ends after Feb 15, 2027).
    sessions = {}
    for name in experiments:
        session = str(client.read_project(project_name=name).id)
        rows = json.loads((OUT_DIR / f"{name}.json").read_text())
        sessions.update({row["run_id"]: session for row in rows})
    items = feedback_items(json.loads(path.read_text()), sessions)
    for item in items:
        client.create_feedback(
            run_id=item["run_id"],
            session_id=item["session_id"],
            key=item["key"],
            score=item["score"],
            comment=item["comment"],
        )
    print(f"{len(items)} feedback items added")


def write_report(run: str, verdicts_path: Path, causes_path: Path, experiments: list[str]) -> None:
    """Write one run's section of the report, between its markers: the other
    run's section is kept as it is."""
    client = Client()
    verdicts = json.loads(verdicts_path.read_text())
    causes = json.loads(causes_path.read_text())
    systems = {}
    for name in experiments:
        rows = json.loads((OUT_DIR / f"{name}.json").read_text())
        project = client.read_project(project_name=name, include_stats=True)
        stats = {
            "tokens": project.total_tokens,
            "cost": float(project.total_cost or 0),
            "p50": project.latency_p50.total_seconds(),
            "experiment": name,
            "dropped": sum(r["outputs"]["dropped"] for r in rows),
        }
        systems[name.split("-")[0]] = (final_scores(rows, verdicts), stats)
    section = report_markdown(RUN_TITLES[run], systems, causes)
    start, end = f"<!-- {run}:start -->", f"<!-- {run}:end -->"
    text = REPORT_PATH.read_text()
    before, rest = text.split(start)
    _, after = rest.split(end)
    REPORT_PATH.write_text(f"{before}{start}\n{section}{end}{after}")
    print(f"{REPORT_PATH}: {run} written")


JUDGES = 4  # subagents per run, each with one batch


def write_judge_batches(run: str, experiments: list[str]) -> None:
    """data/interim/phase6/<run>-judge-items-<n>.json: one file per judge,
    both systems shuffled together (judge-instructions.md is their prompt)."""
    items = [i for name in experiments for i in json.loads((OUT_DIR / f"{name}-for-judges.json").read_text())]
    for n, batch in enumerate(judge_batches(items, JUDGES), 1):
        (OUT_DIR / f"{run}-judge-items-{n}.json").write_text(json.dumps(batch, indent=2, ensure_ascii=False))
    print(f"{len(items)} items in {JUDGES} batches: {run}-judge-items-1..{JUDGES}.json")


def write_merged_verdicts(run: str) -> None:
    """data/interim/phase6/<run>-verdicts.json from the judges' files, checked
    to hold one verdict per item."""
    items, batches = [], []
    for n in range(1, JUDGES + 1):
        items += json.loads((OUT_DIR / f"{run}-judge-items-{n}.json").read_text())
        batches.append(json.loads((OUT_DIR / f"{run}-verdicts-{n}.json").read_text()))
    verdicts = merge_verdicts(items, batches)
    (OUT_DIR / f"{run}-verdicts.json").write_text(json.dumps(verdicts, indent=2, ensure_ascii=False))
    print(f"{len(verdicts)} verdicts: {run}-verdicts.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--system", choices=["rag", "graphrag"])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--feedback", type=Path)
    parser.add_argument("--judge-batches", metavar="RUN")
    parser.add_argument("--merge-verdicts", metavar="RUN")
    parser.add_argument("--report", choices=list(RUN_TITLES))
    parser.add_argument("--verdicts", type=Path)
    parser.add_argument("--causes", type=Path)
    parser.add_argument("--experiments", nargs=2)
    args = parser.parse_args()
    if args.report:
        write_report(args.report, args.verdicts, args.causes, args.experiments)
    elif args.judge_batches:
        if not args.experiments:
            parser.error("--judge-batches needs --experiments <graphrag> <rag>")
        write_judge_batches(args.judge_batches, args.experiments)
    elif args.merge_verdicts:
        write_merged_verdicts(args.merge_verdicts)
    elif args.feedback:
        if not args.experiments:
            parser.error("--feedback needs --experiments <rag> <graphrag>")
        add_feedback(args.feedback, args.experiments)
    elif args.system:
        run(args.system, args.limit)
    else:
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
