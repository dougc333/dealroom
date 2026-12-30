"""Unified Trajectory Store combining dealroom_harness reasoning transcripts + MCP wire traces.

Saves full combined trajectories under:
  runs/trajectories/<run_id>/trajectory.jsonl
  runs/trajectories/<run_id>/meta.json

Also reads standalone MCP wire traces under:
  runs/mcp/<run_id>/mcp_trajectory.jsonl

Every event in a unified trajectory has:
  {
    "step": 1,
    "ts": "2026-12-21T19:10:00Z",
    "kind": "stage" | "user" | "assistant" | "tool_call" | "tool_result" | "error",
    "source": "pipeline" | "agent" | "mcp",
    "tool": "...",            # for tool_call / tool_result
    "args": {...},            # for tool_call / tool_result
    "status": "ok" | ...,     # for tool_result
    "is_error": false,
    "duration_ms": 12.4,
    "result_bytes": 1024,
    "content": "...",         # reasoning text, stage summary, or tool result text
    "preview": "..."
  }
"""

from __future__ import annotations

import datetime as dt
import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRAJECTORIES_DIR = REPO_ROOT / "runs" / "trajectories"
DEFAULT_MCP_DIR = REPO_ROOT / "runs" / "mcp"
MAX_STORED_CHARS = 24_000


def _now_iso() -> str:
    return dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def _clip(text: str, limit: int = MAX_STORED_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n... [truncated for trajectory log]"


def export_unified_trajectory(
    *,
    label: str,
    transcript: List[Dict[str, Any]],
    stage_events: Optional[List[Dict[str, Any]]] = None,
    mcp_events: Optional[List[Dict[str, Any]]] = None,
    run_id: Optional[str] = None,
    client_name: str = "dealroom_harness",
    base_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Combine pipeline stages + MemorySession transcript + optional MCP wire events into one saved run."""
    root = Path(base_dir) if base_dir is not None else DEFAULT_TRAJECTORIES_DIR
    ts = dt.datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    rid = run_id or f"traj-{ts}-{uuid.uuid4().hex[:6]}"
    run_dir = root / rid
    run_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = run_dir / "trajectory.jsonl"
    meta_path = run_dir / "meta.json"

    started_at = _now_iso()
    unified: List[Dict[str, Any]] = []
    step = 0

    def _push(ev: Dict[str, Any]) -> None:
        nonlocal step
        step += 1
        ev["step"] = step
        ev.setdefault("ts", _now_iso())
        ev["run_id"] = rid
        unified.append(ev)

    # 1. Pipeline stage milestones (Part 1 workflow)
    for st in (stage_events or []):
        txt = str(st.get("detail") or st.get("content") or "")
        _push(
            {
                "kind": "stage",
                "source": "pipeline",
                "tool": str(st.get("stage") or "pipeline"),
                "args": dict(st.get("meta") or {}),
                "status": str(st.get("status") or "ok"),
                "is_error": bool(st.get("is_error", False)),
                "duration_ms": round(float(st.get("duration_ms") or 0.0), 2),
                "result_bytes": len(txt.encode("utf-8")),
                "content": _clip(txt),
                "preview": txt[:300],
                "at": st.get("at"),
                "cost_usd": st.get("cost_usd"),
            }
        )

    # Index optional MCP wire events by sequential occurrence per tool name for enrichment
    mcp_by_tool: Dict[str, List[Dict[str, Any]]] = {}
    for mev in (mcp_events or []):
        tname = str(mev.get("tool") or "")
        if tname:
            mcp_by_tool.setdefault(tname, []).append(mev)

    # 2. Pair MemorySession transcript events (user, assistant, tool_call + tool_result, error / parse_error)
    last_tool_args: Dict[str, Dict[str, Any]] = {}
    for item in transcript:
        etype = str(item.get("event") or item.get("type") or "")
        if etype in ("user", "assistant", "error", "parse_error"):
            txt = str(item.get("content") or item.get("error") or "")
            is_err = etype in ("error", "parse_error")
            norm_kind = "error" if is_err else etype
            thinking_txt = str(item.get("thinking") or "").strip()
            display_txt = txt
            if etype == "assistant":
                from dealroom_harness.llm import split_thinking

                inline_think, visible_txt = split_thinking(txt)
                if inline_think and not thinking_txt:
                    thinking_txt = inline_think
                display_txt = visible_txt
                # Strip raw <TOOL_CALL> tag from assistant thought display so reasoning stays readable
                if "<TOOL_CALL>" in display_txt:
                    display_txt = display_txt.split("<TOOL_CALL>", 1)[0].strip() or "(invoking tool)"
            thinking_tokens = int(item.get("thinking_tokens") or 0)
            if thinking_tokens <= 0 and thinking_txt:
                thinking_tokens = max(1, (len(thinking_txt) + 3) // 4)
            _push(
                {
                    "kind": norm_kind,
                    "source": "agent",
                    "turn": item.get("turn"),
                    "prompt_tokens": item.get("prompt_tokens"),
                    "completion_tokens": item.get("completion_tokens"),
                    "thinking_tokens": thinking_tokens,
                    "thinking": _clip(thinking_txt) if thinking_txt else "",
                    "tool": "",
                    "args": {},
                    "status": "error" if is_err else "ok",
                    "is_error": is_err,
                    "duration_ms": round(float(item.get("duration_ms") or 0.0), 2),
                    "at": item.get("at"),
                    "cost_usd": item.get("cost_usd"),
                    "result_bytes": len(display_txt.encode("utf-8")),
                    "content": _clip(display_txt),
                    "preview": display_txt[:300],
                }
            )
        elif etype == "compaction":
            bt = int(item.get("before_tokens") or 0)
            at = int(item.get("after_tokens") or 0)
            mb = int(item.get("messages_before") or 0)
            ma = int(item.get("messages_after") or 0)
            budget = int(item.get("context_budget") or 0)
            txt = str(item.get("content") or "")
            summary_line = f"MHM-LRU compacted {bt:,} → {at:,} tok ({mb} → {ma} msgs, budget={budget:,})"
            _push(
                {
                    "kind": "compaction",
                    "source": "agent",
                    "at": item.get("at"),
                    "turn": item.get("turn"),
                    "prompt_tokens": at,
                    "completion_tokens": 0,
                    "tool": "mhm_lru_compaction",
                    "args": {
                        "before_tokens": bt,
                        "after_tokens": at,
                        "messages_before": mb,
                        "messages_after": ma,
                        "context_budget": budget,
                    },
                    "status": "ok",
                    "is_error": False,
                    "duration_ms": 0.0,
                    "result_bytes": len(txt.encode("utf-8")),
                    "content": _clip(txt or summary_line),
                    "preview": summary_line,
                }
            )
        elif etype == "tool_call":
            tname = str(item.get("name") or "")
            targs = dict(item.get("args") or {})
            last_tool_args[tname] = targs
        elif etype == "tool_result":
            tname = str(item.get("name") or "")
            status = str(item.get("status") or "ok")
            txt = str(item.get("content") or "")
            args = last_tool_args.pop(tname, {})
            dur_ms = float(item.get("duration_ms") or 0.0)
            req_id = item.get("req_id")
            src = "agent_tool"
            # Enrich from MCP wire trace if available
            if tname in mcp_by_tool and mcp_by_tool[tname]:
                mev = mcp_by_tool[tname].pop(0)
                if dur_ms <= 0.0:
                    dur_ms = float(mev.get("duration_ms") or 0.0)
                req_id = mev.get("req_id", req_id)
                src = "mcp"
            _push(
                {
                    "kind": "tool_result",
                    "source": src,
                    "at": item.get("at"),
                    "turn": item.get("turn"),
                    "req_id": req_id,
                    "tool": tname,
                    "args": args,
                    "status": status,
                    "is_error": status != "ok",
                    "duration_ms": round(dur_ms, 2),
                    "result_bytes": len(txt.encode("utf-8")),
                    "content": _clip(txt),
                    "preview": txt[:350],
                }
            )

    # 3. Any remaining standalone MCP events not already paired
    for rem_list in mcp_by_tool.values():
        for mev in rem_list:
            txt = str(mev.get("result_text") or mev.get("result_preview") or "")
            _push(
                {
                    "kind": "tool_result",
                    "source": "mcp",
                    "req_id": mev.get("req_id"),
                    "tool": str(mev.get("tool") or ""),
                    "args": dict(mev.get("args") or {}),
                    "status": "error" if mev.get("is_error") else "ok",
                    "is_error": bool(mev.get("is_error", False)),
                    "duration_ms": round(float(mev.get("duration_ms") or 0.0), 2),
                    "result_bytes": int(mev.get("result_bytes") or len(txt.encode("utf-8"))),
                    "content": _clip(txt),
                    "preview": txt[:350],
                }
            )

    # When each event began, in seconds from the start of the run. "at" is when it ended.
    ended = [(ev, float(ev["at"]) - float(ev["duration_ms"]) / 1000.0) for ev in unified if ev.get("at")]
    zero = min((t for _, t in ended), default=0.0)
    for ev, t in ended:
        ev["start_s"] = round(t - zero, 2)
    for ev in unified:
        ev.pop("at", None)
    stage_costs = [float(e["cost_usd"]) for e in unified if e["kind"] == "stage" and e.get("cost_usd") is not None]
    costs = stage_costs or [float(e["cost_usd"]) for e in unified if e.get("cost_usd") is not None]

    with jsonl_path.open("w", encoding="utf-8") as fh:
        for ev in unified:
            fh.write(json.dumps(ev, ensure_ascii=False, default=str) + "\n")

    tools_used: List[str] = []
    for ev in unified:
        if ev["kind"] == "tool_result" and ev["tool"] and ev["tool"] not in tools_used:
            tools_used.append(ev["tool"])

    meta = {
        "run_id": rid,
        "trajectory_type": "full_reasoning",
        "label": label,
        "client_name": client_name,
        "started_at": started_at,
        "updated_at": _now_iso(),
        "step_count": len(unified),
        "reasoning_steps": sum(1 for e in unified if e["kind"] in ("assistant", "stage")),
        "thinking_tokens": sum(int(e.get("thinking_tokens") or 0) for e in unified),
        "tool_calls": sum(1 for e in unified if e["kind"] == "tool_result"),
        "error_count": sum(1 for e in unified if e.get("is_error")),
        "total_duration_ms": round(sum(float(e.get("duration_ms") or 0.0) for e in unified if e["kind"] != "assistant"), 2),
        "cost_usd": round(sum(costs), 6) if costs else None,
        "tools_used": tools_used,
        "run_dir": str(run_dir),
        "trajectory_file": str(jsonl_path),
    }
    tmp = meta_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(meta_path)

    return {**meta, "events": unified}


def _normalize_mcp_event(ev: Dict[str, Any]) -> Dict[str, Any]:
    txt = str(ev.get("result_text") or ev.get("result_preview") or "")
    return {
        "step": int(ev.get("step") or 0),
        "ts": str(ev.get("ts") or ""),
        "run_id": str(ev.get("run_id") or ""),
        "req_id": ev.get("req_id"),
        "kind": "tool_result",
        "source": "mcp",
        "tool": str(ev.get("tool") or ""),
        "args": dict(ev.get("args") or {}),
        "status": "error" if ev.get("is_error") else "ok",
        "is_error": bool(ev.get("is_error", False)),
        "duration_ms": round(float(ev.get("duration_ms") or 0.0), 2),
        "result_bytes": int(ev.get("result_bytes") or len(txt.encode("utf-8"))),
        "content": txt,
        "preview": str(ev.get("result_preview") or txt[:350]),
    }


def list_all_trajectories(
    *,
    trajectories_dir: Optional[Path] = None,
    mcp_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Return a single sorted list of all saved full-reasoning AND MCP-wire trajectories."""
    t_root = Path(trajectories_dir) if trajectories_dir is not None else DEFAULT_TRAJECTORIES_DIR
    m_root = Path(mcp_dir) if mcp_dir is not None else DEFAULT_MCP_DIR
    out: List[Dict[str, Any]] = []

    if t_root.is_dir():
        for jsonl in sorted(t_root.glob("*/trajectory.jsonl"), reverse=True):
            run_dir = jsonl.parent
            meta_path = run_dir / "meta.json"
            if meta_path.is_file():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    meta.setdefault("trajectory_type", "full_reasoning")
                    meta.setdefault("run_id", run_dir.name)
                    meta.setdefault("trajectory_file", str(jsonl))
                    out.append(meta)
                    continue
                except Exception:
                    pass
            loaded = load_any_trajectory(run_dir.name, trajectories_dir=t_root, mcp_dir=m_root)
            if loaded:
                out.append({k: v for k, v in loaded.items() if k != "events"})

    if m_root.is_dir():
        for jsonl in sorted(m_root.glob("*/mcp_trajectory.jsonl"), reverse=True):
            run_dir = jsonl.parent
            loaded = load_any_trajectory(run_dir.name, trajectories_dir=t_root, mcp_dir=m_root)
            if loaded:
                out.append({k: v for k, v in loaded.items() if k != "events"})

    out.sort(key=lambda r: (str(r.get("started_at") or ""), str(r.get("run_id") or "")), reverse=True)
    return out


def load_any_trajectory(
    run_id: str,
    *,
    trajectories_dir: Optional[Path] = None,
    mcp_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Load either a full-reasoning trajectory or an MCP-wire trajectory in unified format."""
    t_root = Path(trajectories_dir) if trajectories_dir is not None else DEFAULT_TRAJECTORIES_DIR
    m_root = Path(mcp_dir) if mcp_dir is not None else DEFAULT_MCP_DIR
    safe_id = Path(run_id).name

    # 1. Check full combined trajectories first
    t_jsonl = t_root / safe_id / "trajectory.jsonl"
    if t_jsonl.is_file():
        meta_path = t_root / safe_id / "meta.json"
        meta: Dict[str, Any] = {}
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        events: List[Dict[str, Any]] = []
        for ln in t_jsonl.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.strip()
            if ln:
                try:
                    events.append(json.loads(ln))
                except Exception:
                    continue
        tools_used = []
        for ev in events:
            if ev.get("kind") == "tool_result" and ev.get("tool") and ev["tool"] not in tools_used:
                tools_used.append(ev["tool"])
        return {
            "run_id": safe_id,
            "trajectory_type": "full_reasoning",
            "label": str(meta.get("label") or ""),
            "client_name": str(meta.get("client_name") or "dealroom_harness"),
            "started_at": str(meta.get("started_at") or (events[0]["ts"] if events else "")),
            "updated_at": str(meta.get("updated_at") or (events[-1]["ts"] if events else "")),
            "step_count": len(events),
            "reasoning_steps": sum(1 for e in events if e.get("kind") in ("assistant", "stage")),
            "tool_calls": sum(1 for e in events if e.get("kind") == "tool_result"),
            "error_count": sum(1 for e in events if e.get("is_error")),
            "total_duration_ms": round(sum(float(e.get("duration_ms") or 0.0) for e in events if e.get("kind") != "assistant"), 2),
            "cost_usd": meta.get("cost_usd"),
            "tools_used": tools_used,
            "run_dir": str(t_jsonl.parent),
            "trajectory_file": str(t_jsonl),
            "events": events,
        }

    # 2. Fall back to standalone MCP wire trace
    m_jsonl = m_root / safe_id / "mcp_trajectory.jsonl"
    if m_jsonl.is_file():
        meta_path = m_root / safe_id / "meta.json"
        meta = {}
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        events = []
        for ln in m_jsonl.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.strip()
            if ln:
                try:
                    events.append(_normalize_mcp_event(json.loads(ln)))
                except Exception:
                    continue
        tools_used = []
        for ev in events:
            if ev.get("tool") and ev["tool"] not in tools_used:
                tools_used.append(ev["tool"])
        return {
            "run_id": safe_id,
            "trajectory_type": "mcp_wire",
            "label": str(meta.get("label") or ""),
            "client_name": str(meta.get("client_name") or ""),
            "started_at": str(meta.get("started_at") or (events[0]["ts"] if events else "")),
            "updated_at": str(meta.get("updated_at") or (events[-1]["ts"] if events else "")),
            "step_count": len(events),
            "reasoning_steps": 0,
            "tool_calls": len(events),
            "error_count": sum(1 for e in events if e.get("is_error")),
            "total_duration_ms": round(sum(float(e.get("duration_ms") or 0.0) for e in events), 2),
            "tools_used": tools_used,
            "run_dir": str(m_jsonl.parent),
            "trajectory_file": str(m_jsonl),
            "events": events,
        }
    return None
