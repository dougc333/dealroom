"""Isolated post-hoc rubric judge for `multiagent` (`--eval-slice`).

Security / Zero-Leakage Boundary:
- This module is NEVER imported by `corpus.py`, `agents.py`, `llm.py`, or `report.py`.
- It is only invoked by `cli.py` AFTER `red-flags-report.md` has already been
  written to disk, solely to score the finished report against `task.json["criteria"]`.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
from typing import Any, Dict, List

from multiagent.llm import ChatModel, extract_json_dict

_JUDGE_PROMPT = """You are an objective M&A rubric grader. Given ONE rubric criterion and the completed deliverable text, decide whether the deliverable satisfies the criterion.

Return ONLY valid JSON:
{
  "passed": true | false,
  "evidence": "Short quote or explanation from the deliverable supporting your verdict"
}"""


def evaluate_report_on_slice(
    task_json_path: Path,
    report_markdown_path: Path,
    *,
    eval_slice: int = 25,
    judge_model: ChatModel,
    concurrency: int = 6,
) -> Dict[str, Any]:
    """Grade the finished `red-flags-report.md` against the first `eval_slice` criteria."""
    raw_task = json.loads(task_json_path.read_text(encoding="utf-8"))
    criteria = list(raw_task.get("criteria") or [])[: max(1, eval_slice)]
    report_text = report_markdown_path.read_text(encoding="utf-8")

    def _grade_one(crit: Dict[str, Any]) -> Dict[str, Any]:
        cid = str(crit.get("id") or "")
        title = str(crit.get("title") or "")
        rule = str(crit.get("match_criteria") or "")
        msgs = [
            {"role": "system", "content": _JUDGE_PROMPT},
            {
                "role": "user",
                "content": (
                    f"CRITERION [{cid}] {title}:\n{rule}\n\n"
                    f"DELIVERABLE (`{report_markdown_path.name}`):\n{report_text[:65000]}"
                ),
            },
        ]
        raw = judge_model(msgs)
        obj = extract_json_dict(raw) or {}
        return {
            "id": cid,
            "title": title,
            "passed": bool(obj.get("passed") is True),
            "evidence": str(obj.get("evidence") or "")[:300],
        }

    workers = max(1, min(concurrency, len(criteria)))
    verdicts_by_id: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_grade_one, c): str(c.get("id") or i) for i, c in enumerate(criteria)}
        for fut in as_completed(futs):
            v = fut.result()
            verdicts_by_id[v["id"]] = v

    ordered = [verdicts_by_id.get(str(c.get("id") or ""), {}) for c in criteria]
    passed_n = sum(1 for v in ordered if v.get("passed"))
    return {
        "evaluated": len(ordered),
        "passed": passed_n,
        "pass_rate": round(passed_n / float(max(1, len(ordered))), 4),
        "verdicts": ordered,
    }
