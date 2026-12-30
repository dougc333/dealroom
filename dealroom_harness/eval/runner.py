"""CLI evaluation runner for dealroom_harness benchmarks (zero-leakage).

Usage:
  python3 -m dealroom_harness.eval.runner --task corporate-ma/review-data-room-red-flag-review
  python3 -m dealroom_harness.eval.runner --all --slice 10
  python3 -m dealroom_harness.eval.runner --baseline-empty
  python3 -m dealroom_harness.eval.runner --rescore runs/<run_id>/<task_slug>
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import zipfile
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from xml.sax.saxutils import escape

from dealroom_harness.eval.checks import run_deliverable_checks
from dealroom_harness.eval.judge import judge_criteria, summarize_verdicts
from dealroom_harness.eval.record import load_run_record, save_run_record
from dealroom_harness.types import (
    CheckResult,
    CriterionSpec,
    CriterionVerdict,
    EvalAnswerKey,
    LMCallable,
    SolverTaskInput,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_TASKS_ROOT = REPO_ROOT / "dealroom_data" / "harvey-labs" / "tasks"
DEFAULT_RUNS_DIR = REPO_ROOT / "runs"
DEFAULT_TASK = "corporate-ma/review-data-room-red-flag-review"


def discover_tasks(root: Path) -> List[Path]:
    """Return sorted paths to all task.json files under root."""
    r = Path(root)
    if not r.is_dir():
        return []
    return sorted(p for p in r.rglob("task.json") if p.is_file())


def _task_slug(task_json_path: Path, tasks_root: Path) -> str:
    try:
        rel = task_json_path.parent.relative_to(tasks_root).as_posix()
        return rel.replace("/", "__")
    except ValueError:
        return task_json_path.parent.name


def _ledger_total() -> float:
    try:
        from dealroom_harness.llm import ledger_total_usd

        return float(ledger_total_usd())
    except Exception:
        return 0.0


def _load_task_pair(task_json_path: Path) -> tuple[SolverTaskInput, EvalAnswerKey]:
    """Split task.json into SolverTaskInput and EvalAnswerKey (uses data.py when present)."""
    try:
        from dealroom_harness.data import load_eval_answer_key, load_task_for_solver

        return load_task_for_solver(task_json_path), load_eval_answer_key(task_json_path)
    except Exception:
        raw = json.loads(task_json_path.read_text(encoding="utf-8"))
        task_id = f"{task_json_path.parent.parent.name}/{task_json_path.parent.name}"
        deliverables = dict(raw.get("deliverables") or {})
        docs_dir = str((task_json_path.parent / "documents").resolve())
        solver_input = SolverTaskInput(
            task_id=task_id,
            title=str(raw.get("title", "")),
            work_type=str(raw.get("work_type", "")),
            tags=list(raw.get("tags") or []),
            instructions=str(raw.get("instructions", "")),
            deliverables=deliverables,
            documents_dir=docs_dir,
        )
        criteria = [
            CriterionSpec(
                id=str(c.get("id", "")),
                title=str(c.get("title", "")),
                deliverables=list(c.get("deliverables") or list(deliverables.values())),
                match_criteria=str(c.get("match_criteria", "")),
            )
            for c in (raw.get("criteria") or [])
        ]
        answer_key = EvalAnswerKey(
            task_id=task_id,
            title=str(raw.get("title", "")),
            deliverables=deliverables,
            criteria=criteria,
        )
        return solver_input, answer_key


def _write_minimal_docx(path: Path, paragraphs: Sequence[str]) -> None:
    """Create a minimal valid OOXML .docx using pure stdlib zipfile."""
    body_xml = "".join(
        f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body_xml}<w:sectPr/></w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document_xml)


def _write_minimal_xlsx(path: Path, sheet_name: str, rows: Sequence[Sequence[str]]) -> None:
    """Create a minimal valid OOXML .xlsx using pure stdlib zipfile (inlineStr cells)."""
    row_xml_parts: List[str] = []
    for r_idx, row in enumerate(rows, start=1):
        cells: List[str] = []
        for c_idx, val in enumerate(row, start=1):
            col = ""
            n = c_idx
            while n:
                n, rem = divmod(n - 1, 26)
                col = chr(65 + rem) + col
            cells.append(
                f'<c r="{col}{r_idx}" t="inlineStr"><is><t>{escape(str(val))}</t></is></c>'
            )
        row_xml_parts.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData></worksheet>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{escape(sheet_name)}" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", workbook_xml)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def _write_baseline_empty_deliverables(
    task_input: SolverTaskInput,
    deliverables_dir: Path,
) -> Dict[str, str]:
    written: Dict[str, str] = {}
    for logical, rel in task_input.deliverables.items():
        out = deliverables_dir / rel
        ext = out.suffix.lower()
        if ext == ".docx":
            _write_minimal_docx(out, ["Empty baseline stub memo. No findings identified."])
        elif ext == ".xlsx":
            _write_minimal_xlsx(out, "Stub", [["Note"], ["Empty baseline stub tracker."]])
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text("# Empty Baseline Stub\n\nNo findings identified.\n", encoding="utf-8")
        written[logical] = str(out)
    return written


def evaluate_task(
    task_json_path: Path,
    run_id: Optional[str] = None,
    *,
    tasks_root: Path = DEFAULT_TASKS_ROOT,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    eval_slice: Optional[int] = None,
    use_agent: bool = True,
    max_agent_turns: int = 15,
    baseline_empty: bool = False,
    lm: Optional[LMCallable] = None,
    aux_lm: Optional[LMCallable] = None,
    judge_lm: Optional[LMCallable] = None,
    skip_judge: bool = False,
    on_progress: Optional[Any] = None,
) -> Dict[str, Any]:
    """Run solver (or baseline stub), deterministic checks, and rubric judge; save record.json."""
    started = time.time()
    cost_before = _ledger_total()

    solver_input, answer_key = _load_task_pair(task_json_path)
    rid = run_id or dt.datetime.utcnow().strftime("run-%Y%m%d-%H%M%S")
    slug = _task_slug(task_json_path, tasks_root)
    task_run_dir = Path(runs_dir) / rid / slug
    deliverables_dir = task_run_dir / "deliverables"
    deliverables_dir.mkdir(parents=True, exist_ok=True)

    transcript: List[Dict[str, Any]] = []
    solver_meta: Dict[str, Any] = {}
    if baseline_empty:
        written_files = _write_baseline_empty_deliverables(solver_input, deliverables_dir)
    else:
        from dealroom_harness.adapters import run_solve_task

        if lm is None:
            from dealroom_harness.llm import LM

            lm = LM(tag=f"solver/{slug}", run_id=rid)
        if aux_lm is None:
            aux_lm = lm
        solve_res = run_solve_task(
            solver_input,
            deliverables_dir,
            lm=lm,
            aux_lm=aux_lm,
            use_confirmatory_agent=use_agent,
            max_agent_turns=max_agent_turns,
            on_progress=on_progress,
        )
        written_files = dict(solve_res.get("written_files") or {})
        transcript = list(solve_res.get("transcript") or [])
        solver_meta = {
            "triage_count": solve_res.get("triage_count", 0),
            "findings_count": solve_res.get("findings_count", 0),
            "lost_to_errors": solve_res.get("lost_to_errors", 0),
        }
        if on_progress is not None and use_agent and solve_res.get("strategy") not in ("beam_search", "beam_cover"):
            try:
                on_progress({"stage": "part2_agent", "status": "done", "detail": f"Deliverables compiled ({len(written_files)} files)"})
            except Exception:
                pass

    checks: List[CheckResult] = run_deliverable_checks(
        solver_input,
        written_files,
        transcript=transcript,
    )
    if on_progress is not None:
        try:
            on_progress({
                "stage": "checks",
                "status": "done",
                "detail": f"Deterministic checks: {sum(1 for c in checks if c.passed)}/{len(checks)} passed",
                "checks": [asdict(c) for c in checks],
                "checks_passed": sum(1 for c in checks if c.passed),
                "checks_total": len(checks),
            })
        except Exception:
            pass

    verdicts: List[CriterionVerdict] = []
    summary: Dict[str, Any] = summarize_verdicts([])
    if not skip_judge:
        if on_progress is not None:
            try:
                on_progress({"stage": "judge", "status": "running", "detail": f"Judging rubric criteria (slice={eval_slice or 'all'})..."})
            except Exception:
                pass
        if judge_lm is None:
            from dealroom_harness.llm import LM

            judge_lm = LM("judge", tag=f"eval/{slug}/judge", run_id=rid)
        verdicts = judge_criteria(
            answer_key,
            written_files,
            judge_lm=judge_lm,
            eval_slice=eval_slice,
        )
        summary = summarize_verdicts(verdicts)
        if on_progress is not None:
            try:
                on_progress({
                    "stage": "judge",
                    "status": "done",
                    "detail": f"Rubric score: {summary.get('passed', 0)}/{summary.get('total', 0)}",
                })
            except Exception:
                pass

    elapsed = round(time.time() - started, 2)
    new_usd = round(max(0.0, _ledger_total() - cost_before), 6)

    record: Dict[str, Any] = {
        "run_id": rid,
        "task_slug": slug,
        "task_id": solver_input.task_id,
        "task_json_path": str(task_json_path.resolve()),
        "documents_dir": solver_input.documents_dir,
        "mode": "baseline_empty" if baseline_empty else ("agent" if use_agent else "workflow_only"),
        "eval_slice": eval_slice,
        "written_files": written_files,
        "solver_meta": solver_meta,
        "transcript": transcript,
        "checks": [asdict(c) for c in checks],
        "checks_passed": sum(1 for c in checks if c.passed),
        "checks_total": len(checks),
        "verdicts": [asdict(v) for v in verdicts],
        "summary": summary,
        "new_usd": new_usd,
        "elapsed_seconds": elapsed,
    }
    record_path = save_run_record(task_run_dir, record)
    record["record_path"] = str(record_path)
    return record


def rescore_run(
    run_dir: Path,
    *,
    judge_lm: Optional[LMCallable] = None,
    eval_slice: Optional[int] = None,
    skip_judge: bool = False,
) -> Dict[str, Any]:
    """Re-run deterministic checks and rubric judge on a saved run directory without re-solving."""
    started = time.time()
    cost_before = _ledger_total()
    p = Path(run_dir)
    record = load_run_record(p)
    target_dir = p if p.is_dir() else p.parent

    task_json_path = Path(record["task_json_path"])
    solver_input, answer_key = _load_task_pair(task_json_path)
    written_files = dict(record.get("written_files") or {})
    transcript = list(record.get("transcript") or [])

    checks = run_deliverable_checks(solver_input, written_files, transcript=transcript)
    verdicts: List[CriterionVerdict] = []
    summary = summarize_verdicts([])
    if not skip_judge:
        if judge_lm is None:
            from dealroom_harness.llm import LM

            judge_lm = LM(
                "judge",
                tag=f"rescore/{record.get('task_slug', 'task')}/judge",
                run_id=str(record.get("run_id") or ""),
            )
        effective_slice = eval_slice if eval_slice is not None else record.get("eval_slice")
        verdicts = judge_criteria(
            answer_key,
            written_files,
            judge_lm=judge_lm,
            eval_slice=effective_slice,
        )
        summary = summarize_verdicts(verdicts)

    elapsed = round(time.time() - started, 2)
    new_usd = round(max(0.0, _ledger_total() - cost_before), 6)

    record["checks"] = [asdict(c) for c in checks]
    record["checks_passed"] = sum(1 for c in checks if c.passed)
    record["checks_total"] = len(checks)
    record["verdicts"] = [asdict(v) for v in verdicts]
    record["summary"] = summary
    record["rescore_new_usd"] = new_usd
    record["rescore_elapsed_seconds"] = elapsed
    record_path = save_run_record(target_dir, record)
    record["record_path"] = str(record_path)
    return record


def _fmt_bucket(b: Dict[str, Any]) -> str:
    if not b or not b.get("total"):
        return "-"
    return f"{b['passed']}/{b['total']}"


def _print_table(records: Sequence[Dict[str, Any]]) -> None:
    headers = ("Task", "Checks", "Score", "Issues", "Distractors", "New USD", "Time(s)")
    rows = []
    for r in records:
        s = r.get("summary", {})
        score_str = f"{s['passed']}/{s['total']} ({s['pass_rate'] * 100:.0f}%)" if s.get("total") else "-"
        usd_val = r.get("rescore_new_usd", r.get("new_usd", 0.0))
        time_val = r.get("rescore_elapsed_seconds", r.get("elapsed_seconds", 0.0))
        rows.append(
            (
                str(r.get("task_id") or r.get("task_slug")),
                f"{r.get('checks_passed', 0)}/{r.get('checks_total', 0)}",
                score_str,
                _fmt_bucket(s.get("issue_recall", {})),
                _fmt_bucket(s.get("distractor_precision", {})),
                f"${float(usd_val):.4f}",
                f"{float(time_val):.2f}",
            )
        )
    widths = [max(len(h), *(len(row[i]) for row in rows)) for i, h in enumerate(headers)]
    sep = " | ".join("-" * w for w in widths)
    print(" | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)))
    print(sep)
    for row in rows:
        print(" | ".join(row[i].ljust(widths[i]) for i in range(len(headers))))

    for r in records:
        failed_checks = [c for c in r.get("checks", []) if not c.get("passed")]
        failed_verdicts = [v for v in r.get("verdicts", []) if not v.get("passed")]
        if failed_checks or failed_verdicts:
            print(f"\n--- Failures: {r.get('task_id') or r.get('task_slug')} ---")
        for c in failed_checks:
            print(f"  [CHECK FAIL] {c['name']}: {c.get('detail', '')}")
        for v in failed_verdicts:
            print(f"  [CRITERION FAIL] {v['id']} ({v.get('title', '')}): {v.get('reason', '')}")


def _resolve_task_paths(task_arg: Optional[str], run_all: bool, tasks_root: Path) -> List[Path]:
    if run_all:
        return discover_tasks(tasks_root)
    rel = (task_arg or DEFAULT_TASK).strip()
    cand = Path(rel)
    if cand.is_file() and cand.name == "task.json":
        return [cand]
    if cand.is_dir() and (cand / "task.json").is_file():
        return [cand / "task.json"]
    joined = tasks_root / rel / "task.json"
    if joined.is_file():
        return [joined]
    joined_direct = tasks_root / rel
    if joined_direct.is_file():
        return [joined_direct]
    raise FileNotFoundError(f"Task not found: {rel!r} (under {tasks_root})")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-leakage evaluation runner for dealroom_harness.")
    parser.add_argument("--task", default=DEFAULT_TASK, help="Relative task path under tasks root.")
    parser.add_argument("--all", action="store_true", help="Evaluate all discovered task.json benchmarks.")
    parser.add_argument("--slice", type=int, default=None, help="Grade only the first N criteria.")
    parser.add_argument("--no-agent", action="store_true", help="Run pure Part 1 workflow pipeline.")
    parser.add_argument("--rescore", default=None, help="Rescore a saved run directory (or parent run_id dir).")
    parser.add_argument("--baseline-empty", action="store_true", help="Write minimal stub deliverables for baseline.")
    parser.add_argument("--skip-judge", action="store_true", help="Run deterministic checks only (no judge LLM calls).")
    parser.add_argument("--tasks-root", type=Path, default=DEFAULT_TASKS_ROOT)
    parser.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR)
    args = parser.parse_args(argv)

    records: List[Dict[str, Any]] = []
    if args.rescore:
        rescore_path = Path(args.rescore)
        if (rescore_path / "record.json").is_file() or rescore_path.name == "record.json":
            records.append(
                rescore_run(rescore_path, eval_slice=args.slice, skip_judge=args.skip_judge)
            )
        else:
            for rec in sorted(rescore_path.rglob("record.json")):
                records.append(
                    rescore_run(rec.parent, eval_slice=args.slice, skip_judge=args.skip_judge)
                )
    else:
        run_id = dt.datetime.utcnow().strftime("run-%Y%m%d-%H%M%S")
        paths = _resolve_task_paths(args.task, args.all, args.tasks_root)
        for task_path in paths:
            records.append(
                evaluate_task(
                    task_path,
                    run_id=run_id,
                    tasks_root=args.tasks_root,
                    runs_dir=args.runs_dir,
                    eval_slice=args.slice,
                    use_agent=not args.no_agent,
                    baseline_empty=args.baseline_empty,
                    skip_judge=args.skip_judge,
                )
            )

    _print_table(records)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
