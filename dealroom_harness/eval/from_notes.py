"""A report from the saved notes of a room, and its grade.

    python3 -m dealroom_harness.eval.from_notes                          # write the report: no model, no cost
    python3 -m dealroom_harness.eval.from_notes --grade --on hyperbolic  # then grade all points

The notes are in runs/notes/<room>/notes.json. Grading stops at --limit dollars and goes on from there when started again."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import List, Optional
from urllib.parse import urlparse

from dealroom_harness import llm
from dealroom_harness.eval import compare_excel as ce, runner
from dealroom_harness.eval.judge import judge_criteria
from dealroom_harness.pipelines.notes_report import write_report
from dealroom_harness.types import TriageCard

NOTES = ce.REPO / "runs" / "notes"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m dealroom_harness.eval.from_notes", description="A report from the saved notes, and its grade.")
    ap.add_argument("--room", default="media-recap")
    ap.add_argument("--grade", action="store_true", help="also grade it (calls the judge model)")
    ap.add_argument("--on", choices=sorted(ce.HOSTS), help="provider for the judge, instead of .env")
    ap.add_argument("--limit", type=float, default=1.0, help="dollars for all grading in this folder (1)")
    a = ap.parse_args(argv)
    slug = ce.ROOMS.get(a.room, a.room).strip("/")
    folder = NOTES / slug.replace("/", "__")
    if not (folder / "notes.json").is_file():
        print(f"There are no saved notes for {a.room}: {folder / 'notes.json'}")
        return 2
    notes = [TriageCard(**n) for n in json.loads((folder / "notes.json").read_text(encoding="utf-8"))]
    text, groups = write_report(notes, slug)
    report = folder / "red-flags-report.md"
    report.write_text(text, encoding="utf-8")
    print(f"{len(notes):,} notes -> {len(groups)} matters from {len({f for g in groups for f in g.files})} files, {len(text):,} characters\n{report}")
    if not a.grade:
        return 0

    if a.on and not ce.use_host(a.on):
        return 2
    free = (urlparse(llm._resolve_base_url()).hostname or "").endswith(ce.FREE)
    stop, cache = ce.Stop(), folder / "judge" / "answers"
    spent = (lambda: 0.0) if free else (lambda: ce.ledger(cache)["usd"])
    before, limit = os.environ.get("DEALROOM_BUDGET_USD"), a.limit
    os.environ.update(DEALROOM_BUDGET_USD="", DEALROOM_EVAL_SLICE="")
    try:
        judge = ce.Guard(llm.LM("judge", reasoning_effort=ce.HOSTS[a.on]["thinking"] if a.on else None, cache_dir=cache, tag="notes/judge"), stop, spent, limit)
        _, key = runner._load_task_pair(runner.DEFAULT_TASKS_ROOT / slug / "task.json")
        verdicts = judge_criteria(key, {d: str(report) for c in key.criteria for d in c.deliverables}, judge_lm=judge)
    finally:
        os.environ.pop("DEALROOM_BUDGET_USD", None) if before is None else os.environ.__setitem__("DEALROOM_BUDGET_USD", before)
    if stop.why:
        print(f"Stopped: {stop.why} Nothing is graded yet; start the same command again and it goes on from here.")
        return 1
    found = [v.id for v in verdicts if v.passed]
    ungraded = sum(v.reason == "Judge reply could not be parsed." for v in verdicts)
    (folder / "grade.json").write_text(json.dumps({"judge": judge.model, "found": found, "points": len(verdicts), "ungraded": ungraded, "verdicts": [vars(v) for v in verdicts]}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(found)} of {len(verdicts)} points found" + (f", {ungraded} not graded" if ungraded else "") + f". Cost: ${ce.ledger(cache)['usd']:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
