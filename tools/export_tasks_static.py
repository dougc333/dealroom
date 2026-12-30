#!/usr/bin/env python3
"""Export static JSON snapshots for tools/tasks_ui so it runs cleanly on Vercel without tasks_server.py."""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import tasks_server as ts  # noqa: E402

OUT = ROOT / "tools" / "tasks_ui" / "public" / "static"

# Always include the compaction / filename-hallucination runs even if older than the top-N window
MUST_INCLUDE_EVAL = {"run-20261222-020446-2dd2"}
MUST_INCLUDE_TRAJ = {"traj-20261222-023358-122556"}


def dump_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # 1. /api/tasks + /api/tasks/<slug>/detail
    tasks = ts._list_all_tasks()
    dump_json(
        OUT / "tasks.json",
        {
            "tasks": tasks,
            "engine": ts.DEFAULT_RUNNER.engine_info(),
            "ledger_total_usd": round(ts.ledger_total_usd(), 6),
        },
    )
    for t in tasks:
        slug = t["slug"]
        detail = ts._build_task_detail(slug)
        valid_triage_runs = []
        for tr in detail.get("runs") or []:
            rid = tr.get("run_id")
            if rid:
                st = ts.DEFAULT_RUNNER.get_run(rid)
                if st is not None:
                    dump_json(OUT / "triage_run" / f"{rid}.json", st)
                    valid_triage_runs.append(tr)
        detail["runs"] = valid_triage_runs
        dump_json(OUT / "task_detail" / f"{slug}.json", detail)

    # 2. /api/eval/runs + top eval runs (plus MUST_INCLUDE_EVAL)
    all_eval_runs = ts._list_eval_runs(slug=None)
    # Keep top 12 most recent + any must-include runs, capped for small bundle size
    keep_eval_ids = [r["run_id"] for r in all_eval_runs[:12]]
    for rid in MUST_INCLUDE_EVAL:
        if rid not in keep_eval_ids:
            keep_eval_ids.append(rid)
    exported_evals = []
    for r in all_eval_runs:
        rid = r["run_id"]
        if rid in keep_eval_ids:
            ev = ts._get_eval_run(rid)
            if ev is not None:
                dump_json(OUT / "eval_run" / f"{rid}.json", ev)
                exported_evals.append(r)
    dump_json(
        OUT / "eval_runs.json",
        {
            "runs": exported_evals,
            "recent_ledger": ts._read_recent_ledger(12),
        },
    )

    # 3. /api/mcp/trajectories + top trajectories (plus MUST_INCLUDE_TRAJ & compaction runs)
    all_trajs = ts.list_all_trajectories()
    keep_traj_ids = []
    for tr in all_trajs:
        rid = tr["run_id"]
        if rid in MUST_INCLUDE_TRAJ:
            keep_traj_ids.append(rid)
    for tr in all_trajs:
        rid = tr["run_id"]
        if rid not in keep_traj_ids and len(keep_traj_ids) < 15:
            keep_traj_ids.append(rid)

    exported_trajs = []
    for tr in all_trajs:
        rid = tr["run_id"]
        if rid in keep_traj_ids:
            data = ts.load_any_trajectory(rid)
            if data is not None:
                dump_json(OUT / "trajectory" / f"{rid}.json", data)
                exported_trajs.append(tr)
    # Put the compaction hallucination trajectory first if present so it's easy to find
    exported_trajs.sort(key=lambda x: (0 if x["run_id"] in MUST_INCLUDE_TRAJ else 1))
    dump_json(
        OUT / "trajectories.json",
        {
            "trajectories": exported_trajs,
            "runs_dir": "runs/trajectories (static snapshot)",
            "mcp_runs_dir": "runs/mcp (static snapshot)",
        },
    )

    # 4. /api/workers
    workers = ts.DEFAULT_WORKER_POOL.list_workers()
    queues = sorted({w["task_queue"] for w in workers if w.get("enabled", True)})
    dump_json(
        OUT / "workers.json",
        {
            "workers": workers,
            "queues": queues,
            "engine": ts.DEFAULT_RUNNER.engine_info(),
        },
    )

    # 5. Copy the compaction before/after deck into public/
    deck = ROOT / "hallucination" / "compaction_before_after_deck.html"
    if deck.is_file():
        shutil.copy2(deck, ROOT / "tools" / "tasks_ui" / "public" / "compaction-deck.html")

    files = list(OUT.rglob("*.json"))
    total_mb = sum(f.stat().st_size for f in files) / (1024 * 1024)
    print(
        f"Exported {len(files)} static files ({total_mb:.2f} MB): "
        f"{len(tasks)} tasks, {len(exported_evals)} eval runs, {len(exported_trajs)} trajectories"
    )
    print("Included MUST_INCLUDE_EVAL:", [r["run_id"] for r in exported_evals if r["run_id"] in MUST_INCLUDE_EVAL])
    print("Included MUST_INCLUDE_TRAJ:", [t["run_id"] for t in exported_trajs if t["run_id"] in MUST_INCLUDE_TRAJ])


if __name__ == "__main__":
    main()
