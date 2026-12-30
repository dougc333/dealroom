#!/usr/bin/env python3
"""Record beamsearch_digest and beamsearch_review for the Beam Search demo tab. Needed once only.

The demo already holds a recorded beamsearch_qa run: 6 findings on Project Ridgeline. This feeds those same 6
findings (tools/tasks_ui/src/demo/findings.json) through the two later stages and saves what happens for the UI.

    python3 tools/beamsearch_demo.py            # does nothing if it is already saved
    python3 tools/beamsearch_demo.py --force    # record again

It does not grade anything and does not touch runs/.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dealroom_harness import adapters  # noqa: E402
from dealroom_harness.data import load_task_for_solver, load_vdr_corpus  # noqa: E402
from dealroom_harness.llm import LM  # noqa: E402
from dealroom_harness.types import FindingRecord  # noqa: E402

UI = ROOT / "tools" / "tasks_ui"
DEMO = UI / "src" / "demo"
SAVED = UI / "public" / "demo-beamsearch.json"
SERVED = UI / "dist" / "demo-beamsearch.json"
TASK = ROOT / "dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/task.json"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="record again")
    args = ap.parse_args()
    if SAVED.is_file() and not args.force:
        SERVED.write_text(SAVED.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"Already saved in {SAVED.relative_to(ROOT)}. Nothing to run.")
        return 0

    from tools.room_manifest import get_room_manifest

    task = load_task_for_solver(TASK)
    docs, _ = load_vdr_corpus(task.documents_dir)
    findings = [FindingRecord(**row) for row in json.loads((DEMO / "findings.json").read_text(encoding="utf-8"))]
    system = json.loads((DEMO / "prompts.json").read_text(encoding="utf-8"))["beam"][0][0]["content"]
    fact_sheet = system.split("## Deal Baseline Card\n", 1)[1]
    lm = LM(tag="demo/beamsearch", run_id="demo")

    print(f"beamsearch_digest: reading {len(findings)} findings together...", flush=True)
    digest = adapters.run_beamsearch_digest(findings, {d.doc_id: d for d in docs}, lm)
    if digest.error:
        print(f"  failed: {digest.error}. Nothing was saved.")
        return 1
    print(f"  {len(findings)} -> {len(digest.findings)} findings ({digest.seconds}s)", flush=True)

    print("beamsearch_review: the agent is checking the files (up to 15 turns)...", flush=True)
    review = adapters.run_beamsearch_review(
        digest,
        task.documents_dir,
        lm,
        instructions=task.instructions,
        manifest_markdown=str(get_room_manifest(task.documents_dir).get("compact_markdown", "")),
        baseline_context=fact_sheet,
    )
    if review.error:
        print(f"  failed: {review.error}. Nothing was saved.")
        return 1
    print(f"  {len(review.changes)} change(s) -> {len(review.findings)} findings ({review.seconds}s)", flush=True)

    payload = json.dumps(
        {
            "recorded_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "digest": digest.to_dict(),
            "review": review.to_dict(),
        },
        ensure_ascii=False,
        indent=1,
        default=str,
    )
    SAVED.write_text(payload, encoding="utf-8")
    if SERVED.parent.is_dir():
        SERVED.write_text(payload, encoding="utf-8")
    print(f"Saved in {SAVED.relative_to(ROOT)}. Reload the UI to see it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
