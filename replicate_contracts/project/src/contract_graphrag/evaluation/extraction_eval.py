"""Extraction quality against CUAD (spec 8.3, measurement 1).

Run: uv run python -m contract_graphrag.evaluation.extraction_eval

What: for every checked contract graph (data/interim/facts_checked), normalized as the load
writes it to Neo4j, compare its facts with the CUAD annotations
(master_clauses.csv) field by field, and report precision and recall per
field, the duplicate entity rate, and the share of extracted facts the quote
check discarded. Clauses are also scored before the clause check (Task 6b),
from the extraction's own graphs, to show what the check changed. Writes
data/interim/evaluation.json and the committed report
docs/evaluation/phase-3-extraction.md.

Why: the phase 3 "done when" asks for these numbers; they say where the
extraction is weak before the agent is built on top of it. No server is
needed: the graphs are read from files and normalized the same way the load
does (decision D5: the report is a file; LangSmith comes with the agent).
"""

import csv
import json
from datetime import date
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

from contract_graphrag.config import get_settings
from contract_graphrag.evaluation.cuad_truth import FIELDS, facts_for, truth_for
from contract_graphrag.graph_model.normalize import normalize_graphs, party_key
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.extraction.clause_check import CHECKED_DIR, stale_checks
from contract_graphrag.ingestion.extraction.extract import FACTS_DIR, REPORTS_DIR
from contract_graphrag.ingestion.ingest import CUAD_DIR

CSV_PATH = CUAD_DIR / "master_clauses.csv"
JSON_OUT = Path("data/interim/evaluation.json")
REPORT_OUT = Path("docs/evaluation/phase-3-extraction.md")
SIMILAR = 0.85  # decision D4: names at least this similar are duplicate candidates

Facts = dict[str, set[str]]


def score(pairs: list[tuple[Facts, Facts]]) -> dict[str, dict]:
    """Precision and recall per field, micro-averaged over contracts.

    pairs: (extracted, truth) per contract. tp: in both; fp: extracted only
    (also when CUAD has nothing for that field); fn: CUAD only. A ratio with
    nothing to divide is None, not 0: "nothing to measure" is not "all wrong".
    """
    result = {}
    for field in {f for extracted, truth in pairs for f in extracted | truth}:
        tp = sum(len(e.get(field, set()) & t.get(field, set())) for e, t in pairs)
        fp = sum(len(e.get(field, set()) - t.get(field, set())) for e, t in pairs)
        fn = sum(len(t.get(field, set()) - e.get(field, set())) for e, t in pairs)
        result[field] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
        }
    return result


def duplicate_candidates(names: list[str]) -> list[tuple[str, str]]:
    """Pairs of party names that may be the same company (decision D4).

    Names with the same key are already one node, so they are not compared.
    A pair is a candidate when its keys are at least SIMILAR alike, or one
    key holds the other as whole words ("excite" in "excite holdings").
    """
    by_key = {party_key(n): n for n in sorted(set(names))}
    pairs: list[tuple[str, str]] = []
    for (k1, n1), (k2, n2) in combinations(sorted(by_key.items()), 2):
        contained = f" {k1} " in f" {k2} " or f" {k2} " in f" {k1} "
        if contained or SequenceMatcher(None, k1, k2).ratio() >= SIMILAR:
            first, second = sorted((n1, n2))
            pairs.append((first, second))
    return sorted(pairs)


def _discard_share(report_dir: Path) -> tuple[int, int]:
    """(facts dropped by the checks, facts looked at), summed over contracts."""
    dropped = kept = 0
    for path in report_dir.glob("*.json"):
        report = json.loads(path.read_text(encoding="utf-8"))
        kept += report["kept"]
        dropped += len(report["discarded_quotes"]) + len(report["unknown_parties"]) + len(report["value_mismatches"])
    return dropped, kept + dropped


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def cuad_rows() -> dict[str, dict]:
    """The CUAD row of each contract, by contract key in lower case (file
    names differ in case and extension between the CSV and the chunks)."""
    with CSV_PATH.open(encoding="utf-8") as handle:
        return {row["Filename"].rsplit(".", 1)[0].lower(): row for row in csv.DictReader(handle)}


def _read_graphs(folder: Path) -> dict[str, ContractGraph]:
    return {
        p.stem: ContractGraph.model_validate_json(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))
    }


def _markdown(scores, per_contract, parties, dupes, dropped, total, model, unchecked) -> str:
    """The committed report, written for a reader of the repository."""
    lines = [
        "# Phase 3: extraction evaluation against CUAD",
        "",
        f"Spec 8.3, measurement 1. {len(per_contract)} contracts, extraction model `{model}`, "
        f"generated {date.today().isoformat()} by `uv run python -m contract_graphrag.evaluation.extraction_eval`.",
        "",
        "Each graph is normalized as the load writes it to Neo4j, then compared field by field with the CUAD "
        "annotations in `master_clauses.csv`. Precision: of the facts extracted, the share CUAD also has. "
        "Recall: of the facts CUAD has, the share extracted. Counts are summed over all contracts first.",
        "",
        "| Field | Precision | Recall | Matched | Extra | Missed |",
        "|---|---|---|---|---|---|",
    ]
    for field in FIELDS:
        s = scores[field]
        lines.append(f"| {field} | {_pct(s['precision'])} | {_pct(s['recall'])} | {s['tp']} | {s['fp']} | {s['fn']} |")
    lines += [
        "",
        "## Clause check",
        "",
        "Every extracted clause is checked by a second LLM call (`clause_check`, Task 6b): does the passage "
        "answer its category's CUAD question with yes? Clauses that do not fit are dropped. Clauses as "
        "extracted, before the check:",
        "",
        "| Clauses | Precision | Recall | Matched | Extra | Missed |",
        "|---|---|---|---|---|---|",
        f"| before the check | {_pct(unchecked['precision'])} | {_pct(unchecked['recall'])} | "
        f"{unchecked['tp']} | {unchecked['fp']} | {unchecked['fn']} |",
        f"| after the check | {_pct(scores['clauses']['precision'])} | {_pct(scores['clauses']['recall'])} | "
        f"{scores['clauses']['tp']} | {scores['clauses']['fp']} | {scores['clauses']['fn']} |",
        "",
        "Why the check, how it was tuned and where it still errs: `docs/evaluation/clause-check.md`.",
        "",
        "Not measured: whom a clause binds or benefits (`BINDS`, `BENEFITS`). CUAD says which clause categories a "
        "contract has, not their direction; only the hand-written Vitamin Shoppe graph (spec 4.6) checks those.",
        "",
        "## Extraction health",
        "",
        f"- Facts dropped by the checks (quote not in its chunk, unknown party, value not in its quote): "
        f"{dropped} of {total} ({_pct(dropped / total if total else None)}).",
        f"- Duplicate entity rate: {len({n for pair in dupes for n in pair})} of {len(parties)} parties "
        f"({_pct(len({n for pair in dupes for n in pair}) / len(parties) if parties else None)}) "
        f"are in a candidate pair (names at least {SIMILAR:.0%} alike, or one inside the other):",
    ]
    lines += [f"  - {a} / {b}" for a, b in dupes] or ["  - none"]
    lines += ["", "## Per contract", "", "Extra: extracted, not in CUAD. Missed: in CUAD, not extracted.", ""]
    for key, (extracted, truth) in per_contract.items():
        diffs = []
        for field in FIELDS:
            extra, missed = sorted(extracted[field] - truth[field]), sorted(truth[field] - extracted[field])
            if extra or missed:
                diffs.append(f"  - {field}: extra {extra or '-'}; missed {missed or '-'}")
        lines.append(f"- `{key}`" + ("" if diffs else ": all fields match"))
        lines += diffs
    return "\n".join(lines) + "\n"


def main() -> None:
    # 1. Graphs as the load sees them (names normalized across contracts).
    stale = stale_checks()
    if stale:
        raise SystemExit(
            "These checked graphs do not match the extraction, run clause_check again: " + "; ".join(stale)
        )
    graphs = _read_graphs(CHECKED_DIR)
    if not graphs:
        raise SystemExit(f"No checked contract graphs in {CHECKED_DIR}: run the extraction and clause_check first")
    graphs = normalize_graphs(graphs)

    # 2. The CUAD row of each contract (file names differ in case and extension).
    rows = cuad_rows()
    missing = [key for key in graphs if key.lower() not in rows]
    if missing:
        raise SystemExit("No CUAD row for: " + "; ".join(missing))

    # 3. Scores, duplicates and the quote-check share.
    per_contract = {key: (facts_for(g), truth_for(rows[key.lower()])) for key, g in graphs.items()}
    scores = score(list(per_contract.values()))
    parties = sorted({p.name for g in graphs.values() for p in g.parties})
    dupes = duplicate_candidates(parties)
    dropped, total = _discard_share(REPORTS_DIR)
    # Clauses as extracted (before the check): only clauses, so no need to normalize.
    unchecked = score(
        [(facts_for(g), truth_for(rows[key.lower()])) for key, g in _read_graphs(FACTS_DIR).items() if key in graphs]
    )["clauses"]

    # 4. Outputs: numbers for later comparison, and the report for the repository.
    model = get_settings().llm_model
    JSON_OUT.write_text(
        json.dumps(
            {
                "model": model,
                "scores": scores,
                "duplicate_pairs": dupes,
                "parties": len(parties),
                "dropped": dropped,
                "checked": total,
                "clauses_before_check": unchecked,
            },
            indent=2,
        )
    )
    REPORT_OUT.parent.mkdir(parents=True, exist_ok=True)
    REPORT_OUT.write_text(
        _markdown(scores, per_contract, parties, dupes, dropped, total, model, unchecked), encoding="utf-8"
    )

    for field in FIELDS:
        s = scores[field]
        print(f"{field:16} precision {_pct(s['precision']):>4}  recall {_pct(s['recall']):>4}")
    print(f"duplicate candidates {len(dupes)}; dropped {dropped}/{total}; written {REPORT_OUT}")


if __name__ == "__main__":
    main()
