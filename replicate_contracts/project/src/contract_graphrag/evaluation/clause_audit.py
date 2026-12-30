"""Blind audit of extracted clauses (phase 3, Task 6b).

Run:
    uv run python -m contract_graphrag.evaluation.clause_audit sample
    (give data/interim/audit/blind.json to independent judges; save their
    answers as {"A00": "yes" | "no" | "unclear", ...})
    uv run python -m contract_graphrag.evaluation.clause_audit score VERDICTS.json

What: `sample` picks, for a few clause categories, clauses the extraction
found and CUAD does not have ("extra") and clauses both have ("control"),
shuffles them and writes them twice: with their labels (items.json) and
without (blind.json). `score` crosses the judges' verdicts with the labels.

Why: an "extra" is either an extraction error or a clause CUAD's annotators
missed; the scores alone cannot tell which. Judges who see only the passage
and the CUAD question can. The controls show whether the judges themselves
can be trusted: they should accept them. The audit of the first evaluation
is in docs/evaluation/clause-audit.json and docs/evaluation/clause-check.md.
"""

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from contract_graphrag.evaluation.cuad_truth import truth_for
from contract_graphrag.evaluation.extraction_eval import cuad_rows
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.extraction.extract import CHUNKS_DIR, FACTS_DIR, load_chunks
from contract_graphrag.ingestion.extraction.prompt import CATEGORY_DEFINITIONS

AUDIT_DIR = Path("data/interim/audit")
# The six categories with the most extras in the first evaluation (Task 6).
AUDIT_CATEGORIES = [
    "Termination For Convenience",
    "Exclusivity",
    "Post-Termination Services",
    "Third Party Beneficiary",
    "Price Restrictions",
    "Non-Disparagement",
]


def audit_items(
    graphs: dict[str, ContractGraph],
    truths: dict[str, set[str]],
    passages: dict[str, str],
    categories: list[str],
    *,
    max_extras: int = 5,
    max_controls: int = 2,
    seed: int = 0,
) -> list[dict]:
    """Shuffled audit items with ids A00, A01...; label is "extra" (not in
    CUAD) or "control" (in CUAD). passages: chunk id -> chunk text."""
    rng = random.Random(seed)
    picked = []
    for category in categories:
        found = {"extra": [], "control": []}
        for key, graph in sorted(graphs.items()):
            for clause in graph.clauses:
                if clause.category == category:
                    label = "control" if category in truths[key] else "extra"
                    found[label].append((key, clause))
        for label, limit in (("extra", max_extras), ("control", max_controls)):
            for key, clause in rng.sample(found[label], min(limit, len(found[label]))):
                picked.append(
                    {
                        "contract": key,
                        "category": category,
                        "label": label,
                        "cuad_question": CATEGORY_DEFINITIONS[category],
                        "quote": clause.text,
                        "passage": passages[clause.chunk_id],
                    }
                )
    rng.shuffle(picked)
    return [{"id": f"A{n:02}", **item} for n, item in enumerate(picked)]


def blind(items: list[dict]) -> list[dict]:
    """What the judges see: no label, no contract name."""
    return [{k: item[k] for k in ("id", "category", "cuad_question", "quote", "passage")} for item in items]


def tally(items: list[dict], verdicts: dict[str, str]) -> dict[str, dict[str, dict[str, int]]]:
    """category -> label -> verdict -> count."""
    result: dict[str, dict[str, Counter]] = {}
    for item in items:
        result.setdefault(item["category"], {}).setdefault(item["label"], Counter())[verdicts[item["id"]]] += 1
    return {cat: {label: dict(c) for label, c in labels.items()} for cat, labels in result.items()}


def _sample() -> None:
    graphs = {
        p.stem: ContractGraph.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(FACTS_DIR.glob("*.json"))
    }
    rows = cuad_rows()
    truths = {key: truth_for(rows[key.lower()])["clauses"] for key in graphs}
    passages = {c["id"]: c["text"] for key in graphs for c in load_chunks(CHUNKS_DIR / f"{key}.json")}
    items = audit_items(graphs, truths, passages, AUDIT_CATEGORIES)
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    (AUDIT_DIR / "items.json").write_text(json.dumps(items, indent=2), encoding="utf-8")
    (AUDIT_DIR / "blind.json").write_text(json.dumps(blind(items), indent=2), encoding="utf-8")
    labels = Counter(i["label"] for i in items)
    print(f"{len(items)} items ({labels['extra']} extra, {labels['control']} control) written to {AUDIT_DIR}")


def _score(verdicts_path: Path) -> None:
    items = json.loads((AUDIT_DIR / "items.json").read_text(encoding="utf-8"))
    verdicts = json.loads(verdicts_path.read_text(encoding="utf-8"))
    for category, labels in tally(items, verdicts).items():
        print(f"{category:30} " + "  ".join(f"{label}: {counts}" for label, counts in sorted(labels.items())))


def main() -> None:
    args = argparse.ArgumentParser(description="Blind audit of extracted clauses.")
    sub = args.add_subparsers(dest="command", required=True)
    sub.add_parser("sample", help="write the audit items, with and without labels")
    score = sub.add_parser("score", help="cross the judges' verdicts with the labels")
    score.add_argument("verdicts", type=Path, help='JSON object {"A00": "yes" | "no" | "unclear", ...}')
    opts = args.parse_args()
    if opts.command == "sample":
        _sample()
    else:
        _score(opts.verdicts)


if __name__ == "__main__":
    main()
