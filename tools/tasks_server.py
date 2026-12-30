#!/usr/bin/env python3
"""API & Static Server for the Dealroom 12-Task React Dashboard + Temporal Triage UI.

Serves:
  - GET  /api/health
  - GET  /api/tasks                          (all 12 task.json benchmarks profiled)
  - GET  /api/tasks/<slug>/detail            (manifest + deliverables + criteria summary)
  - GET  /api/tasks/<slug>/manifest          (live/cached Turn-0 manifest markdown)
  - POST /api/tasks/<slug>/estimate          (Hop-0 candidate scan + token/USD estimate)
  - GET  /api/triage/runs                    (all triage workflow runs)
  - POST /api/triage/start                   (start batched, concurrent, dollar-capped workflow)
  - GET  /api/triage/runs/<run_id>           (live workflow state, batches, events)
  - POST /api/triage/runs/<run_id>/signal    (pause | resume | cancel)

Static React UI served from tools/tasks_ui/dist/.

Run:
  python3 tools/tasks_server.py --port 8770
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from dealroom_harness.data import load_eval_answer_key, load_task_for_solver, load_vdr_corpus  # noqa: E402
from dealroom_harness.eval.runner import DEFAULT_RUNS_DIR, DEFAULT_TASKS_ROOT, discover_tasks, evaluate_task, rescore_run  # noqa: E402
from dealroom_harness.llm import DEFAULT_CACHE_DIR, ledger_total_usd  # noqa: E402
from dealroom_harness.pipelines.doc_triage import select_triage_candidates  # noqa: E402
from dealroom_harness.temporal_triage import DEFAULT_RUNNER, TriageWorkflowConfig  # noqa: E402
from dealroom_harness.temporal_worker import (  # noqa: E402
    DEFAULT_WORKER_POOL,
    render_colab_bootstrap_script,
)
from dealroom_harness.trajectory import (  # noqa: E402
    DEFAULT_TRAJECTORIES_DIR,
    export_unified_trajectory,
    list_all_trajectories,
    load_any_trajectory,
)
from tools.room_manifest import get_room_manifest  # noqa: E402

UI_DIST_DIR = TOOLS_DIR / "tasks_ui" / "dist"
MCP_TRAJECTORIES_DIR = REPO_ROOT / "runs" / "mcp"
MCP_SERVER_PATH = TOOLS_DIR / "mcp_server.py"

_EVAL_LOCK = threading.Lock()
_ACTIVE_EVALS: Dict[str, Dict[str, Any]] = {}


def _read_recent_ledger(limit: int = 12) -> List[Dict[str, Any]]:
    path = DEFAULT_CACHE_DIR / "ledger.jsonl"
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    out: List[Dict[str, Any]] = []
    for ln in lines[-limit:]:
        ln = ln.strip()
        if ln:
            try:
                out.append(json.loads(ln))
            except Exception:
                continue
    return out


def _list_eval_runs(slug: Optional[str] = None) -> List[Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    with _EVAL_LOCK:
        for rid, st in _ACTIVE_EVALS.items():
            if not slug or st.get("task_slug") == slug:
                out[rid] = dict(st)
    if DEFAULT_RUNS_DIR.is_dir():
        for rec_path in sorted(DEFAULT_RUNS_DIR.glob("run-*/*/record.json"), reverse=True):
            try:
                rec = json.loads(rec_path.read_text(encoding="utf-8"))
                rid = str(rec.get("run_id") or rec_path.parent.parent.name)
                if rid in out:
                    continue
                if slug and rec.get("task_slug") != slug:
                    continue
                out[rid] = {
                    "run_id": rid,
                    "task_slug": rec.get("task_slug"),
                    "task_id": rec.get("task_id"),
                    "status": "completed",
                    "mode": rec.get("mode"),
                    "eval_slice": rec.get("eval_slice"),
                    "checks_passed": rec.get("checks_passed", 0),
                    "checks_total": rec.get("checks_total", 0),
                    "summary": rec.get("summary") or {},
                    "new_usd": rec.get("new_usd", 0.0),
                    "elapsed_seconds": rec.get("elapsed_seconds", 0.0),
                    "record_path": str(rec_path),
                }
            except Exception:
                continue
    return sorted(out.values(), key=lambda r: str(r.get("run_id") or ""), reverse=True)


def _diagnose_run(folder: Path) -> Dict[str, Any]:
    """Where a Beam Search run lost each fact. Read from saved files after grading; the solver never sees it."""
    try:
        from tools.beamsearch_check import diagnose

        return diagnose(folder)
    except Exception as exc:
        print(f"[tasks_server] could not diagnose {folder}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return {}


def _get_eval_run(run_id: str) -> Optional[Dict[str, Any]]:
    with _EVAL_LOCK:
        if run_id in _ACTIVE_EVALS:
            st = dict(_ACTIVE_EVALS[run_id])
            st["recent_ledger"] = _read_recent_ledger(12)
            if st.get("status") == "completed":
                st["diagnosis"] = _diagnose_run(DEFAULT_RUNS_DIR / Path(run_id).name / str(st.get("task_slug") or ""))
            return st
    if DEFAULT_RUNS_DIR.is_dir():
        for rec_path in DEFAULT_RUNS_DIR.glob(f"{Path(run_id).name}/*/record.json"):
            try:
                rec = json.loads(rec_path.read_text(encoding="utf-8"))
                rec["status"] = "completed"
                rec["recent_ledger"] = _read_recent_ledger(12)
                rec["diagnosis"] = _diagnose_run(rec_path.parent)
                return rec
            except Exception:
                return None
    return None


def _start_eval_run(
    slug: str,
    *,
    eval_slice: Optional[int] = 10,
    use_agent: bool = True,
    skip_judge: bool = False,
    strategy: Optional[str] = None,
) -> Dict[str, Any]:
    tj = _find_task_json(slug)
    if not tj:
        raise FileNotFoundError(f"Task not found: {slug}")
    si = load_task_for_solver(tj)
    canonical_slug = _slug_for(tj)
    rid = dt.datetime.utcnow().strftime("run-%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    t0 = time.time()
    state: Dict[str, Any] = {
        "run_id": rid,
        "task_slug": canonical_slug,
        "task_id": si.task_id,
        "status": "running",
        "mode": "agent" if use_agent else "workflow_only",
        "eval_slice": eval_slice,
        "started_at": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": 0.0,
        "current_stage": "starting",
        "stages": [],
        "checks_passed": 0,
        "checks_total": 0,
        "summary": {},
        "verdicts": [],
        "checks": [],
        "error": "",
    }
    with _EVAL_LOCK:
        _ACTIVE_EVALS[rid] = state

    def _on_progress(ev: Dict[str, Any]) -> None:
        stage_name = str(ev.get("stage") or "")
        st_status = str(ev.get("status") or "running")
        detail = str(ev.get("detail") or "")
        with _EVAL_LOCK:
            cur = _ACTIVE_EVALS.get(rid)
            if not cur:
                return
            cur["elapsed_seconds"] = round(time.time() - t0, 1)
            if stage_name:
                cur["current_stage"] = f"{stage_name}: {detail}" if detail else stage_name
                stages = list(cur.get("stages") or [])
                found = False
                for s in stages:
                    if s.get("stage") == stage_name:
                        s["status"] = st_status
                        s["detail"] = detail
                        if ev.get("duration_ms"):
                            s["duration_ms"] = ev["duration_ms"]
                        found = True
                        break
                if not found:
                    stages.append({
                        "stage": stage_name,
                        "status": st_status,
                        "detail": detail,
                        "duration_ms": ev.get("duration_ms", 0.0),
                    })
                cur["stages"] = stages
            if "checks" in ev:
                cur["checks"] = ev["checks"]
                cur["checks_passed"] = ev.get("checks_passed", 0)
                cur["checks_total"] = ev.get("checks_total", 0)

    def _runner() -> None:
        prev_strat = os.environ.get("DEALROOM_STRATEGY")
        if strategy:
            os.environ["DEALROOM_STRATEGY"] = strategy
        try:
            rec = evaluate_task(
                tj,
                run_id=rid,
                eval_slice=eval_slice if (eval_slice and eval_slice > 0) else None,
                use_agent=use_agent,
                skip_judge=skip_judge,
                on_progress=_on_progress,
            )
            with _EVAL_LOCK:
                prev_stages = list((_ACTIVE_EVALS.get(rid) or {}).get("stages") or [])
                _ACTIVE_EVALS[rid] = {**rec, "status": "completed", "stages": prev_stages, "current_stage": "completed"}
        except Exception as exc:
            with _EVAL_LOCK:
                st = _ACTIVE_EVALS.get(rid, {})
                st["status"] = "failed"
                st["error"] = f"{type(exc).__name__}: {exc}"
                st["elapsed_seconds"] = round(time.time() - t0, 2)
                _ACTIVE_EVALS[rid] = st
        finally:
            if strategy:
                if prev_strat is None:
                    os.environ.pop("DEALROOM_STRATEGY", None)
                else:
                    os.environ["DEALROOM_STRATEGY"] = prev_strat

    threading.Thread(target=_runner, daemon=True).start()
    return {**state, "recent_ledger": _read_recent_ledger(12)}


def _start_rescore_run(
    run_id: str,
    *,
    eval_slice: Optional[int] = None,
    skip_judge: bool = False,
) -> Dict[str, Any]:
    safe_id = Path(run_id).name
    matches = sorted(DEFAULT_RUNS_DIR.glob(f"{safe_id}/*/record.json"))
    if not matches:
        raise FileNotFoundError(f"Saved eval run not found for rescore: {safe_id}")
    rec_path = matches[0]
    existing = json.loads(rec_path.read_text(encoding="utf-8"))
    tj = Path(str(existing.get("task_json_path") or ""))
    total_criteria = len(load_eval_answer_key(tj).criteria) if tj.is_file() else None
    # When user picks 0 / All criteria in UI, pass total_criteria explicitly so rescore_run
    # overrides any previously saved smaller eval_slice (e.g. 10 -> 50).
    effective_slice = (
        int(eval_slice)
        if (eval_slice is not None and int(eval_slice) > 0)
        else total_criteria
    )
    t0 = time.time()
    state: Dict[str, Any] = {
        **existing,
        "run_id": safe_id,
        "status": "running",
        "eval_slice": effective_slice,
        "error": "",
    }
    with _EVAL_LOCK:
        _ACTIVE_EVALS[safe_id] = state

    def _runner() -> None:
        try:
            rec = rescore_run(
                rec_path.parent,
                eval_slice=effective_slice,
                skip_judge=skip_judge,
            )
            with _EVAL_LOCK:
                _ACTIVE_EVALS[safe_id] = {**rec, "status": "completed"}
        except Exception as exc:
            with _EVAL_LOCK:
                st = _ACTIVE_EVALS.get(safe_id, {})
                st["status"] = "failed"
                st["error"] = f"{type(exc).__name__}: {exc}"
                st["elapsed_seconds"] = round(time.time() - t0, 2)
                _ACTIVE_EVALS[safe_id] = st

    threading.Thread(target=_runner, daemon=True).start()
    return {**state, "recent_ledger": _read_recent_ledger(12)}


def _list_mcp_trajectories(base_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    root = base_dir or MCP_TRAJECTORIES_DIR
    if not root.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    for jsonl in sorted(root.glob("*/mcp_trajectory.jsonl"), reverse=True):
        run_dir = jsonl.parent
        run_id = run_dir.name
        meta_path = run_dir / "meta.json"
        meta: Dict[str, Any] = {}
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        steps = 0
        errors = 0
        total_ms = 0.0
        tools_used: List[str] = []
        latest_ts = meta.get("updated_at") or meta.get("started_at") or ""
        try:
            for line in jsonl.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                ev = json.loads(line)
                steps += 1
                if ev.get("is_error"):
                    errors += 1
                total_ms += float(ev.get("duration_ms") or 0.0)
                tname = str(ev.get("tool") or "")
                if tname and tname not in tools_used:
                    tools_used.append(tname)
                if ev.get("ts"):
                    latest_ts = str(ev["ts"])
        except Exception:
            pass
        out.append(
            {
                "run_id": run_id,
                "label": str(meta.get("label") or ""),
                "client_name": str(meta.get("client_name") or ""),
                "started_at": str(meta.get("started_at") or latest_ts),
                "updated_at": latest_ts,
                "step_count": steps,
                "error_count": errors,
                "total_duration_ms": round(total_ms, 2),
                "tools_used": tools_used,
                "run_dir": str(run_dir),
                "trajectory_file": str(jsonl),
            }
        )
    out.sort(key=lambda r: (r["started_at"], r["run_id"]), reverse=True)
    return out


def _load_mcp_trajectory(run_id: str, base_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    root = base_dir or MCP_TRAJECTORIES_DIR
    safe_id = Path(run_id).name
    run_dir = root / safe_id
    jsonl = run_dir / "mcp_trajectory.jsonl"
    if not jsonl.is_file():
        return None
    meta_path = run_dir / "meta.json"
    meta: Dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    events: List[Dict[str, Any]] = []
    for line in jsonl.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except Exception:
            continue
    tools_used: List[str] = []
    for ev in events:
        t = str(ev.get("tool") or "")
        if t and t not in tools_used:
            tools_used.append(t)
    return {
        "run_id": safe_id,
        "label": str(meta.get("label") or ""),
        "client_name": str(meta.get("client_name") or ""),
        "started_at": str(meta.get("started_at") or (events[0]["ts"] if events else "")),
        "updated_at": str(meta.get("updated_at") or (events[-1]["ts"] if events else "")),
        "step_count": len(events),
        "error_count": sum(1 for e in events if e.get("is_error")),
        "total_duration_ms": round(sum(float(e.get("duration_ms") or 0.0) for e in events), 2),
        "tools_used": tools_used,
        "run_dir": str(run_dir),
        "trajectory_file": str(jsonl),
        "events": events,
    }


def _run_mcp_demo_session(slug: str, base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Execute a real JSON-RPC 2.0 MCP session against tools/mcp_server.py and return its saved trajectory."""
    tj = _find_task_json(slug)
    if not tj:
        raise FileNotFoundError(f"Task not found: {slug}")
    si = load_task_for_solver(tj)
    docs_dir = Path(si.documents_dir)
    ts = dt.datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    run_id = f"mcp-{ts}-{uuid.uuid4().hex[:6]}"

    reqs: List[Dict[str, Any]] = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"clientInfo": {"name": "dealroom-tasks-ui", "version": "0.2.0"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "get_room_manifest",
                "arguments": {"documents_dir": str(docs_dir), "max_tokens": 2200},
            },
        },
    ]

    # Add deal-appropriate real follow-up MCP tool calls
    qoe_xlsx = docs_dir / "qoe-data-request-response.xlsx"
    if qoe_xlsx.is_file():
        reqs.extend(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "list_sheets", "arguments": {"workbook": str(qoe_xlsx)}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "formula_audit", "arguments": {"workbook": str(qoe_xlsx)}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "read_range",
                        "arguments": {
                            "workbook": str(qoe_xlsx),
                            "sheet": "EBITDA Bridge & Adjustments",
                            "start_row": 1,
                            "end_row": 21,
                        },
                    },
                },
            ]
        )
    else:
        top_folders = sorted(p.name for p in docs_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
        if top_folders:
            pick = next((f for f in top_folders if "regulatory" in f.lower() or "financial" in f.lower()), top_folders[0])
            reqs.append(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "get_folder_manifest",
                        "arguments": {"folder": pick, "documents_dir": str(docs_dir), "max_tokens": 1500},
                    },
                }
            )
        sample_xlsx = next((p for p in docs_dir.rglob("*.xlsx") if not p.name.startswith(".")), None)
        if sample_xlsx is not None:
            reqs.append(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "list_sheets", "arguments": {"workbook": str(sample_xlsx)}},
                }
            )

    env = dict(os.environ)
    env["DEALROOM_MCP_RUN_ID"] = run_id
    env["DEALROOM_MCP_LABEL"] = si.task_id
    if base_dir is not None:
        env["DEALROOM_MCP_TRAJECTORY_DIR"] = str(base_dir)
    stdin_payload = "\n".join(json.dumps(r) for r in reqs) + "\n"
    proc = subprocess.run(
        [sys.executable, str(MCP_SERVER_PATH)],
        input=stdin_payload,
        text=True,
        capture_output=True,
        env=env,
        timeout=60,
        check=True,
    )
    _ = proc.stdout
    loaded = _load_mcp_trajectory(run_id, base_dir=base_dir)
    if loaded is None:
        raise RuntimeError(f"MCP demo run did not write trajectory for {run_id}")
    return loaded


def _run_reasoning_plus_mcp_demo(
    slug: str,
    *,
    trajectories_dir: Optional[Path] = None,
    mcp_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run a real MemorySession reasoning + MCP wire trace demo ($0 ScriptedLM) and save unified trajectory."""
    import tempfile
    from dealroom_harness.agent.tools import MemorySession, format_tool_call
    from dealroom_harness.llm import ScriptedLM
    from dealroom_harness.types import AgentConfig, ToolCall

    tj = _find_task_json(slug)
    if not tj:
        raise FileNotFoundError(f"Task not found: {slug}")
    si = load_task_for_solver(tj)
    docs_dir = Path(si.documents_dir)

    # First run real MCP wire session so we have genuine JSON-RPC wire events & timings
    mcp_traj = _run_mcp_demo_session(slug, base_dir=mcp_dir)
    mcp_events = list(mcp_traj.get("events") or [])

    qoe_xlsx = docs_dir / "qoe-data-request-response.xlsx"
    if qoe_xlsx.is_file():
        scripted_replies = [
            format_tool_call(
                "Step 1 (Orientation): Load the Turn-0 Data Room Manifest to identify anchor documents, spreadsheets, and alert flags before searching.",
                ToolCall(name="get_room_manifest", args={"documents_dir": str(docs_dir), "max_tokens": 2200}),
            ),
            format_tool_call(
                "Step 2 (Spreadsheet Audit): Manifest flagged a RECONCILIATION NOTE on qoe-data-request-response.xlsx. Running formula_audit to surface exact discrepancy rows.",
                ToolCall(name="formula_audit", args={"workbook": str(qoe_xlsx)}),
            ),
            format_tool_call(
                "Step 3 (Exact Cell Verification): Reading EBITDA Bridge & Adjustments (R1-R21) to verify the $18.4M + $5.4M = $23.8M vs $22.8M CIM discrepancy.",
                ToolCall(
                    name="read_range",
                    args={"workbook": str(qoe_xlsx), "sheet": "EBITDA Bridge & Adjustments", "start_row": 1, "end_row": 21},
                ),
            ),
            format_tool_call(
                "Step 4 (Persist Finding): Recording the verified $1.0M unreconciled EBITDA discrepancy ($8M-$9M EV impact at 8x-9x) into the Findings Register.",
                ToolCall(
                    name="upsert_finding",
                    args={
                        "title": "Unreconciled $1.0M Adjusted EBITDA Discrepancy (CIM vs. QoE)",
                        "category": "Financial/Valuation",
                        "severity": "Critical",
                        "summary": "CIM reports $22.8M Adjusted EBITDA (~$4.4M add-backs) vs. QoE EBITDA Bridge showing $18.4M + $5.4M = $23.8M ($1.0M unreconciled gap noted on R21).",
                        "financial_exposure": "$8.0M-$9.0M Enterprise Value impact at 8.0x-9.0x",
                        "exposure_usd": 8500000,
                        "support_docs": ["confidential-information-memorandum.docx", "qoe-data-request-response.xlsx"],
                        "recommended_action": "Require line-by-line QoE reconciliation before finalizing valuation multiple.",
                        "quotes": [
                            {"file": "qoe-data-request-response.xlsx", "quote": "The bridge adds $5,400 ($000s) in adjustments to arrive at Management Adjusted EBITDA of $23,800 ($000s). The CIM references adjusted EBITDA of $22,800 ($000s)."},
                            {"file": "confidential-information-memorandum.docx", "quote": "the Company reported EBITDA of $18.4 million and Adjusted EBITDA of $22.8 million"},
                        ],
                    },
                ),
            ),
            "Completed confirmatory reasoning + MCP audit: verified the $1.0M Adjusted EBITDA discrepancy between CIM ($22.8M) and QoE ($23.8M) via formula_audit and read_range, and persisted RF-01 into the Findings Register.",
        ]
    else:
        top_folders = sorted(p.name for p in docs_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
        pick = next((f for f in top_folders if "regulatory" in f.lower() or "financial" in f.lower()), top_folders[0] if top_folders else ".")
        scripted_replies = [
            format_tool_call(
                f"Step 1 (Orientation): Load the 2-tier Turn-0 Manifest for {si.task_id} to map all VDR folders and anchor documents.",
                ToolCall(name="get_room_manifest", args={"documents_dir": str(docs_dir), "max_tokens": 2200}),
            ),
            format_tool_call(
                f"Step 2 (Folder Drill-Down): Inspecting `{pick}` via get_folder_manifest to locate primary schedules and filings.",
                ToolCall(name="get_folder_manifest", args={"folder": pick, "documents_dir": str(docs_dir), "max_tokens": 1500}),
            ),
            f"Completed Turn-0 orientation and `{pick}` drill-down for {si.task_id}; ready for cross-document verification.",
        ]

    with tempfile.TemporaryDirectory() as tmp:
        cfg = AgentConfig(
            max_turns=8,
            documents_dir=docs_dir,
            memory_dir=Path(tmp) / "mem",
        )
        lm = ScriptedLM(scripted_replies)
        session = MemorySession(lm=lm, tools=None, config=cfg)
        res = session.send(f"Run confirmatory diligence check on {si.task_id}: {si.instructions}")

    stage_events = [
        {
            "stage": "manifest_turn0",
            "duration_ms": mcp_events[0]["duration_ms"] if mcp_events else 1.0,
            "detail": f"Loaded Turn-0 manifest for {si.task_id}",
        },
        {
            "stage": "confirmatory_agent",
            "duration_ms": round(sum(float(e.get("duration_ms") or 0.0) for e in res.transcript if e.get("event") == "tool_result"), 2),
            "detail": f"MemorySession completed with status={res.status} ({len(res.transcript)} transcript events paired with {len(mcp_events)} MCP wire calls)",
        },
    ]
    return export_unified_trajectory(
        label=si.task_id,
        transcript=res.transcript,
        stage_events=stage_events,
        mcp_events=mcp_events,
        client_name="dealroom_harness + mcp_server",
        base_dir=trajectories_dir,
    )


def _slug_for(task_json: Path) -> str:
    rel = task_json.parent.relative_to(DEFAULT_TASKS_ROOT).as_posix()
    return rel.replace("/", "__")


def _list_all_tasks() -> List[Dict[str, Any]]:
    tasks: List[Dict[str, Any]] = []
    for tj in discover_tasks(DEFAULT_TASKS_ROOT):
        si = load_task_for_solver(tj)
        ak = load_eval_answer_key(tj)
        slug = _slug_for(tj)
        docs_dir = Path(si.documents_dir)
        files = (
            [p for p in docs_dir.rglob("*") if p.is_file() and not p.name.startswith(".")]
            if docs_dir.is_dir()
            else []
        )
        exts = dict(Counter(p.suffix.lower() or "(none)" for p in files))
        manifest_path = REPO_ROOT / "manifests" / slug / "manifest.json"

        issue_count = sum(1 for c in ak.criteria if c.title.startswith("ISSUE_"))
        distractor_count = sum(1 for c in ak.criteria if c.title.startswith("DISTRACTOR_"))
        # Estimate rough doc-level triage cost using fast file-size heuristic (instant, zero disk content reads)
        total_bytes = sum(p.stat().st_size for p in files)
        est_ratio = 1.0 if len(files) <= 50 else 0.30
        est_triggered = max(1, int(len(files) * est_ratio))
        est_usd_fast = round((est_triggered * 1400 / 1_000_000) * 0.15 + (est_triggered * 350 / 1_000_000) * 0.60, 3)

        runs = DEFAULT_RUNNER.list_runs(task_id=si.task_id)
        tasks.append(
            {
                "slug": slug,
                "task_id": si.task_id,
                "category": si.task_id.split("/")[0],
                "title": si.title,
                "work_type": si.work_type,
                "tags": si.tags,
                "instructions": si.instructions,
                "deliverables": list(si.deliverables.values()),
                "documents_dir": si.documents_dir,
                "doc_count": len(files),
                "total_mb": round(total_bytes / (1024 * 1024), 1),
                "extensions": exts,
                "criteria_count": len(ak.criteria),
                "issue_criteria": issue_count,
                "distractor_criteria": distractor_count,
                "has_cached_manifest": manifest_path.is_file(),
                "mode": "single_tier" if len(files) <= 50 else "two_tier_vdr",
                "est_triggered_docs": est_triggered,
                "est_triage_usd": est_usd_fast,
                "latest_run": runs[0] if runs else None,
            }
        )
    # Sort easiest first (small doc count first)
    tasks.sort(key=lambda t: (t["doc_count"], t["task_id"]))
    return tasks


def _find_task_json(slug_or_id: str) -> Optional[Path]:
    for tj in discover_tasks(DEFAULT_TASKS_ROOT):
        if _slug_for(tj) == slug_or_id:
            return tj
        rel = tj.parent.relative_to(DEFAULT_TASKS_ROOT).as_posix()
        if rel == slug_or_id:
            return tj
    return None


def _build_task_detail(slug: str) -> Dict[str, Any]:
    tj = _find_task_json(slug)
    if not tj:
        raise FileNotFoundError(f"Task not found: {slug}")
    si = load_task_for_solver(tj)
    ak = load_eval_answer_key(tj)
    canonical_slug = _slug_for(tj)

    manifest_path = REPO_ROOT / "manifests" / canonical_slug / "manifest.json"
    manifest_summary = None
    if manifest_path.is_file():
        manifest_summary = get_room_manifest(si.documents_dir, max_tokens=2200, refresh=False)

    criteria_preview = [
        {
            "id": c.id,
            "title": c.title,
            "deliverables": c.deliverables,
            "kind": (
                "distractor"
                if c.title.startswith("DISTRACTOR_")
                else ("issue" if c.title.startswith("ISSUE_") else "rubric")
            ),
        }
        for c in ak.criteria[:40]
    ]
    return {
        "slug": canonical_slug,
        "task_id": si.task_id,
        "title": si.title,
        "work_type": si.work_type,
        "tags": si.tags,
        "instructions": si.instructions,
        "deliverables": list(si.deliverables.values()),
        "documents_dir": si.documents_dir,
        "criteria_count": len(ak.criteria),
        "criteria_preview": criteria_preview,
        "manifest": manifest_summary,
        "runs": DEFAULT_RUNNER.list_runs(task_id=si.task_id),
    }


class TasksHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:  # quiet
        pass

    def _send_json(self, code: int, payload: Any) -> None:
        raw = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_OPTIONS(self) -> None:
        self._send_json(HTTPStatus.OK, {})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        try:
            if path == "/api/health":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "ledger_total_usd": round(ledger_total_usd(), 6),
                        "engine": DEFAULT_RUNNER.engine_info(),
                    },
                )
                return

            if path == "/api/tasks":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "tasks": _list_all_tasks(),
                        "engine": DEFAULT_RUNNER.engine_info(),
                        "ledger_total_usd": round(ledger_total_usd(), 6),
                    },
                )
                return

            if path.startswith("/api/tasks/") and path.endswith("/detail"):
                slug = path[len("/api/tasks/") : -len("/detail")].strip("/")
                self._send_json(HTTPStatus.OK, _build_task_detail(slug))
                return

            if path.startswith("/api/tasks/") and path.endswith("/manifest"):
                slug = path[len("/api/tasks/") : -len("/manifest")].strip("/")
                tj = _find_task_json(slug)
                if not tj:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Task not found: {slug}"})
                    return
                si = load_task_for_solver(tj)
                refresh = (qs.get("refresh", ["0"])[0] == "1")
                self._send_json(HTTPStatus.OK, get_room_manifest(si.documents_dir, max_tokens=2400, refresh=refresh))
                return

            if path == "/api/eval/runs":
                slug = qs.get("slug", [None])[0]
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "runs": _list_eval_runs(slug=slug),
                        "recent_ledger": _read_recent_ledger(12),
                    },
                )
                return

            if path.startswith("/api/eval/runs/"):
                rid = path[len("/api/eval/runs/") :].strip("/")
                ev = _get_eval_run(rid)
                if ev is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Eval run not found: {rid}"})
                    return
                self._send_json(HTTPStatus.OK, ev)
                return

            if path == "/api/llm/call":
                from dealroom_harness.llm import DEFAULT_CACHE_DIR, split_thinking

                key = (qs.get("key", [""])[0] or "").strip()
                pt_q = qs.get("pt", [""])[0]
                ct_q = qs.get("ct", [""])[0]
                resp_dir = DEFAULT_CACHE_DIR / "responses"
                found: Optional[Dict[str, Any]] = None
                found_key = key

                if key and len(key) >= 4:
                    p = resp_dir / key[:2] / f"{key}.json"
                    if p.is_file():
                        try:
                            found = json.loads(p.read_text(encoding="utf-8"))
                        except Exception:
                            found = None

                if found is None and pt_q and ct_q and resp_dir.is_dir():
                    try:
                        want_pt = int(pt_q)
                        want_ct = int(ct_q)
                    except ValueError:
                        want_pt, want_ct = -1, -1
                    if want_pt >= 0 and want_ct >= 0:
                        candidates = sorted(
                            resp_dir.glob("*/*.json"),
                            key=lambda x: x.stat().st_mtime,
                            reverse=True,
                        )[:250]
                        for cand in candidates:
                            try:
                                d = json.loads(cand.read_text(encoding="utf-8"))
                            except Exception:
                                continue
                            if (
                                int(d.get("prompt_tokens") or -1) == want_pt
                                and int(d.get("completion_tokens") or -1) == want_ct
                            ):
                                found = d
                                found_key = cand.stem
                                break

                if found is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Cached LLM response not found for this call."})
                    return

                raw_text = str(found.get("text") or "")
                inline_think, visible = split_thinking(raw_text)
                thinking = str(found.get("thinking") or "").strip() or inline_think
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "cache_key": found_key,
                        "model": found.get("model", ""),
                        "tag": found.get("tag", ""),
                        "prompt_tokens": int(found.get("prompt_tokens") or 0),
                        "completion_tokens": int(found.get("completion_tokens") or 0),
                        "reasoning_tokens": int(found.get("reasoning_tokens") or 0)
                        or (max(1, (len(thinking) + 3) // 4) if thinking else 0),
                        "thinking": thinking,
                        "visible": visible,
                    },
                )
                return

            if path == "/api/workers":
                workers = DEFAULT_WORKER_POOL.list_workers()
                queues = sorted({w["task_queue"] for w in workers if w.get("enabled", True)})
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "workers": workers,
                        "queues": queues,
                        "engine": DEFAULT_RUNNER.engine_info(),
                    },
                )
                return

            if path.startswith("/api/workers/") and path.endswith("/bootstrap"):
                wid = path[len("/api/workers/") : -len("/bootstrap")].strip("/")
                w = DEFAULT_WORKER_POOL.get_worker(wid)
                if not w:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Worker not found: {wid}"})
                    return
                host_hdr = self.headers.get("Host") or "127.0.0.1:8770"
                hb_url = f"http://{host_hdr}/api/workers/{wid}/heartbeat"
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "worker_id": wid,
                        "script": render_colab_bootstrap_script(w, ui_heartbeat_url=hb_url),
                        "worker": w,
                    },
                )
                return

            if path == "/api/mcp/trajectories":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "trajectories": list_all_trajectories(),
                        "runs_dir": str(DEFAULT_TRAJECTORIES_DIR),
                        "mcp_runs_dir": str(MCP_TRAJECTORIES_DIR),
                    },
                )
                return

            if path.startswith("/api/mcp/trajectories/"):
                run_id = path[len("/api/mcp/trajectories/") :].strip("/")
                traj = load_any_trajectory(run_id)
                if traj is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Trajectory not found: {run_id}"})
                    return
                self._send_json(HTTPStatus.OK, traj)
                return

            if path == "/api/triage/runs":
                task_id = qs.get("task_id", [None])[0]
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "runs": DEFAULT_RUNNER.list_runs(task_id=task_id),
                        "engine": DEFAULT_RUNNER.engine_info(),
                    },
                )
                return

            if path.startswith("/api/triage/runs/"):
                run_id = path[len("/api/triage/runs/") :].strip("/")
                st = DEFAULT_RUNNER.get_run(run_id)
                if st is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Run not found: {run_id}"})
                    return
                self._send_json(HTTPStatus.OK, st)
                return

            # Static React UI fallback
            self._serve_static(path)
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(exc).__name__}: {exc}"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        try:
            body = self._read_json()

            if path.startswith("/api/tasks/") and path.endswith("/estimate"):
                slug = path[len("/api/tasks/") : -len("/estimate")].strip("/")
                tj = _find_task_json(slug)
                if not tj:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Task not found: {slug}"})
                    return
                si = load_task_for_solver(tj)
                use_filter = bool(body.get("use_trigger_filter", True))
                in_price = float(body.get("input_usd_per_mtok", 0.15))
                out_price = float(body.get("output_usd_per_mtok", 0.60))
                docs, _ = load_vdr_corpus(si.documents_dir)
                plan = select_triage_candidates(
                    docs,
                    use_trigger_filter=use_filter,
                    input_usd_per_mtok=in_price,
                    output_usd_per_mtok=out_price,
                )
                # Keep payload compact for the UI
                plan["candidates"] = plan["candidates"][:40]
                self._send_json(HTTPStatus.OK, plan)
                return

            if path == "/api/eval/start":
                slug = str(body.get("slug") or "")
                raw_slice = body.get("eval_slice")
                eval_slice = int(raw_slice) if raw_slice not in (None, "", 0, "0") else None
                use_agent = bool(body.get("use_agent", True))
                skip_judge = bool(body.get("skip_judge", False))
                strategy = str(body.get("strategy") or "").strip() or None
                st = _start_eval_run(
                    slug,
                    eval_slice=eval_slice,
                    use_agent=use_agent,
                    skip_judge=skip_judge,
                    strategy=strategy,
                )
                self._send_json(HTTPStatus.ACCEPTED, st)
                return

            if path.startswith("/api/eval/runs/") and path.endswith("/rescore"):
                rid = path[len("/api/eval/runs/") : -len("/rescore")].strip("/")
                raw_slice = body.get("eval_slice")
                eval_slice = int(raw_slice) if raw_slice not in (None, "", 0, "0") else None
                skip_judge = bool(body.get("skip_judge", False))
                st = _start_rescore_run(rid, eval_slice=eval_slice, skip_judge=skip_judge)
                self._send_json(HTTPStatus.ACCEPTED, st)
                return

            if path == "/api/workers":
                w = DEFAULT_WORKER_POOL.upsert_worker(body)
                self._send_json(HTTPStatus.OK, {"worker": w, "workers": DEFAULT_WORKER_POOL.list_workers()})
                return

            if path.startswith("/api/workers/") and path.endswith("/toggle"):
                wid = path[len("/api/workers/") : -len("/toggle")].strip("/")
                enabled = body.get("enabled") if "enabled" in body else None
                w = DEFAULT_WORKER_POOL.toggle_worker(wid, enabled=enabled)
                self._send_json(HTTPStatus.OK, {"worker": w, "workers": DEFAULT_WORKER_POOL.list_workers()})
                return

            if path.startswith("/api/workers/") and path.endswith("/heartbeat"):
                wid = path[len("/api/workers/") : -len("/heartbeat")].strip("/")
                w = DEFAULT_WORKER_POOL.record_heartbeat(wid, body)
                self._send_json(HTTPStatus.OK, {"worker": w, "workers": DEFAULT_WORKER_POOL.list_workers()})
                return

            if path == "/api/mcp/demo-run":
                slug = str(body.get("slug") or "")
                traj = _run_mcp_demo_session(slug)
                self._send_json(HTTPStatus.OK, traj)
                return

            if path == "/api/mcp/demo-reasoning-run":
                slug = str(body.get("slug") or "")
                traj = _run_reasoning_plus_mcp_demo(slug)
                self._send_json(HTTPStatus.OK, traj)
                return

            if path == "/api/triage/start":
                slug = str(body.get("slug") or "")
                tj = _find_task_json(slug)
                if not tj:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Task not found: {slug}"})
                    return
                si = load_task_for_solver(tj)
                ts = dt.datetime.utcnow().strftime("%Y%m%d-%H%M%S")
                run_id = f"tri-{ts}-{uuid.uuid4().hex[:6]}"
                cfg = TriageWorkflowConfig(
                    run_id=run_id,
                    task_id=si.task_id,
                    documents_dir=si.documents_dir,
                    batch_size=max(1, min(100, int(body.get("batch_size", 5)))),
                    max_concurrency=max(1, min(16, int(body.get("max_concurrency", 4)))),
                    max_budget_usd=max(0.0, float(body.get("max_budget_usd", 1.50))),
                    use_trigger_filter=bool(body.get("use_trigger_filter", True)),
                    dry_run=bool(body.get("dry_run", True)),
                    input_usd_per_mtok=float(body.get("input_usd_per_mtok", 0.15)),
                    output_usd_per_mtok=float(body.get("output_usd_per_mtok", 0.60)),
                    model=str(body.get("model", "accounts/fireworks/models/qwen3-30b-a3b")),
                    task_queue=str(body.get("task_queue", "dealroom-triage")),
                )
                st = DEFAULT_RUNNER.start_run(cfg, blocking=False)
                self._send_json(HTTPStatus.ACCEPTED, st)
                return

            if path.startswith("/api/triage/runs/") and path.endswith("/signal"):
                run_id = path[len("/api/triage/runs/") : -len("/signal")].strip("/")
                action = str(body.get("action") or "")
                st = DEFAULT_RUNNER.signal(run_id, action)
                self._send_json(HTTPStatus.OK, st)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(exc).__name__}: {exc}"})

    def _serve_static(self, req_path: str) -> None:
        if not UI_DIST_DIR.is_dir():
            self._send_json(
                HTTPStatus.OK,
                {"message": "UI not built yet. Run npm --prefix tools/tasks_ui run build"},
            )
            return
        rel = req_path.lstrip("/") or "index.html"
        target = (UI_DIST_DIR / rel).resolve()
        if not str(target).startswith(str(UI_DIST_DIR.resolve())) or not target.is_file():
            target = UI_DIST_DIR / "index.html"
        ctype, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> int:
    ap = argparse.ArgumentParser(description="Dealroom 12-Task Dashboard & Temporal Triage Server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8770)
    args = ap.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), TasksHandler)
    print(f"Dealroom 12-Task + Temporal Triage UI running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
