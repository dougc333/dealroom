"""Command-line entry point for the standalone `multiagent` Deal Team."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Tuple

from multiagent.agents import assign_subfolders_to_specialists, run_deal_team
from multiagent.corpus import VDRRepository
from multiagent.llm import ChatModel
from multiagent.single_shot import run_single_shot_audit, select_core_audit_targets
from multiagent.types import DealTeamConfig

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_zero_leakage_task_meta(task_dir: Path) -> Tuple[Path, str, str]:
    """Read ONLY `instructions` and `deliverables` from `task.json` (never `criteria`)."""
    docs_dir = task_dir / "documents"
    tj = task_dir / "task.json"
    instructions = ""
    report_name = "red-flags-report.md"
    if tj.is_file():
        raw = json.loads(tj.read_text(encoding="utf-8"))
        instructions = str(raw.get("instructions") or "")
        delivs = raw.get("deliverables") or {}
        if isinstance(delivs, dict):
            md_cand = next((v for v in delivs.values() if str(v).endswith(".md")), None)
            if md_cand:
                report_name = Path(str(md_cand)).name
    return docs_dir, instructions, report_name


def main() -> None:
    ap = argparse.ArgumentParser(description="Standalone Multi-Agent M&A Due Diligence Deal Team")
    ap.add_argument(
        "--task-dir",
        type=Path,
        default=REPO_ROOT / "dealroom_data" / "harvey-labs" / "tasks" / "diligence" / "media-recap",
        help="Task folder containing documents/ (and optional task.json)",
    )
    ap.add_argument("--documents-dir", type=Path, default=None, help="Direct path to VDR documents/ folder")
    ap.add_argument("--output-dir", type=Path, default=None, help="Directory for report and trace output")
    ap.add_argument("--base-url", type=str, default=None, help="Override OpenAI-compatible base URL")
    ap.add_argument("--model", type=str, default=None, help="Override model name")
    ap.add_argument("--concurrency", type=int, default=6, help="Parallel specialist workers")
    ap.add_argument("--turns", type=int, default=7, help="Max tool turns per specialist agent")
    ap.add_argument(
        "--mode",
        choices=("deal-team", "single-shot"),
        default="deal-team",
        help="Execution mode: multi-turn `deal-team` or strictly capped <=28-call `single-shot`",
    )
    ap.add_argument("--dry-run-map", action="store_true", help="Run $0 Deal Map & specialist assignment preview only")
    ap.add_argument("--eval-slice", type=int, default=0, help="Optional post-run rubric grading slice (e.g. 25)")
    args = ap.parse_args()

    if args.documents_dir is not None:
        docs_dir = args.documents_dir.expanduser().resolve()
        instructions = ""
        report_name = "red-flags-report.md"
        task_json = docs_dir.parent / "task.json"
    else:
        tdir = args.task_dir.expanduser().resolve()
        docs_dir, instructions, report_name = _load_zero_leakage_task_meta(tdir)
        task_json = tdir / "task.json"

    cfg = DealTeamConfig(
        specialist_max_turns=max(2, args.turns),
        concurrency=max(1, args.concurrency),
    )

    if args.dry_run_map:
        repo = VDRRepository(docs_dir, config=cfg)
        stats = repo.build_deal_map()
        print(json.dumps(stats, indent=2))
        if args.mode == "single-shot":
            targets = select_core_audit_targets(repo)
            print(f"\nSingle-Shot Core Targets ({len(targets)}):")
            for i, (bucket, doc) in enumerate(targets, 1):
                print(f"  {i:>2}. [{bucket:<24}] {doc.doc_id}")
            return
        assignments = assign_subfolders_to_specialists(repo.subfolder_digests, max_workstreams=cfg.max_workstreams)
        print("\nMulti-Agent Deal Team Assignments:")
        for seat, subs in assignments:
            n_files = sum(s.doc_count for s in subs)
            print(f"  - {seat.role_title:<44} subfolders={len(subs):>2}  files={n_files:>4}")
        return

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    prefix = "single-shot" if args.mode == "single-shot" else "multiagent"
    out_dir = args.output_dir or (REPO_ROOT / "runs" / f"{prefix}-{stamp}" / docs_dir.parent.name)

    if args.mode == "single-shot":
        ss_lm = ChatModel(
            role="solver",
            base_url=args.base_url,
            model=args.model,
            max_tokens=1500,
            enable_thinking=False,
        )
        print(f"Endpoint: {ss_lm.base_url} | Mode: single-shot (<=28 calls) | Model: {ss_lm.model}")
        res = run_single_shot_audit(
            docs_dir,
            out_dir,
            model=ss_lm,
            config=cfg,
            task_instructions=instructions,
            report_filename=report_name,
            on_progress=print,
        )
    else:
        lead_lm = ChatModel(role="solver", base_url=args.base_url, model=args.model, max_tokens=2200)
        spec_lm = ChatModel(role="aux", base_url=args.base_url, model=args.model, max_tokens=2200)

        print(f"Endpoint: {lead_lm.base_url} | Lead/Partner Model: {lead_lm.model} | Specialist Model: {spec_lm.model}")
        res = run_deal_team(
            docs_dir,
            out_dir,
            lead_model=lead_lm,
            specialist_model=spec_lm,
            partner_model=lead_lm,
            config=cfg,
            task_instructions=instructions,
            report_filename=report_name,
            on_progress=print,
        )

    if args.eval_slice > 0 and task_json.is_file():
        import time as _time
        from multiagent.judge import evaluate_report_on_slice

        print(f"\n[Post-Run Judge] Scoring {res.report_markdown_path} on first {args.eval_slice} criteria...")
        t_j0 = _time.monotonic()
        judge_lm = ChatModel(role="judge", base_url=args.base_url, model=args.model, max_tokens=900)
        score = evaluate_report_on_slice(
            task_json,
            Path(res.report_markdown_path),
            eval_slice=args.eval_slice,
            judge_model=judge_lm,
            concurrency=cfg.concurrency,
        )
        score["judge_elapsed_seconds"] = round(_time.monotonic() - t_j0, 2)
        score_path = Path(out_dir) / "multiagent_eval.json"
        score_path.write_text(json.dumps(score, indent=2), encoding="utf-8")
        print(
            f"[Post-Run Judge] Passed {score['passed']}/{score['evaluated']} "
            f"({score['pass_rate'] * 100:.1f}%) in {score['judge_elapsed_seconds']:.1f}s -> {score_path}"
        )


if __name__ == "__main__":
    main()
