#!/usr/bin/env python3
"""Export static JSON snapshots for tools/xlsx_workbench_ui so all 5 Excel strategies work on Vercel."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import xlsx_workbench_server as ws  # noqa: E402

OUT = ROOT / "tools" / "xlsx_workbench_ui" / "public" / "static"


def canonical_key(tool: str, arguments: dict) -> str:
    return f"{tool}::{json.dumps(arguments or {}, sort_keys=True, ensure_ascii=False)}"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    state = ws.WorkbenchState()

    info = {
        "title": state.task.get("title", "Dealroom Unified Workbench"),
        "docx_stats": state.docx_stats,
        "eval_report": state.eval_report,
        "docx_probes": ws.ISSUE_PROBES,
        "strategies": ws.STRATEGIES,
        "xlsx_tasks": ws.XLSX_TASKS,
        "workbooks": state.workbooks,
        "mcp_tools": state.mcp_tools_list["mcp_response"].get("result", {}).get("tools", []),
        "mcp_command": f"python3 {ws.MCP_SERVER_PATH}",
    }
    (OUT / "info.json").write_text(json.dumps(info, ensure_ascii=False, default=str), encoding="utf-8")

    mcp_calls: dict[str, dict] = {}
    for task in ws.XLSX_TASKS:
        for preset in task.get("presets", []):
            tool = preset["tool"]
            args = preset.get("arguments") or {}
            k = canonical_key(tool, args)
            if k not in mcp_calls:
                mcp_calls[k] = ws.invoke_mcp("tools/call", {"name": tool, "arguments": args})

    # Also pre-compute list_sheets and formula_audit for each workbook
    for wb in (ws.QOE_XLSX, ws.CUST_XLSX):
        for tool in ("list_sheets", "formula_audit"):
            args = {"workbook": wb}
            k = canonical_key(tool, args)
            if k not in mcp_calls:
                mcp_calls[k] = ws.invoke_mcp("tools/call", {"name": tool, "arguments": args})

    (OUT / "mcp_calls.json").write_text(
        json.dumps(mcp_calls, ensure_ascii=False, default=str), encoding="utf-8"
    )

    docx_searches: dict[str, dict] = {}
    for probe in ws.ISSUE_PROBES:
        q = probe["query"].strip()
        if q and q not in docx_searches:
            docx_searches[q] = state.search_docx(q, k=8)

    (OUT / "docx_searches.json").write_text(
        json.dumps(docx_searches, ensure_ascii=False, default=str), encoding="utf-8"
    )

    total_kb = sum(f.stat().st_size for f in OUT.glob("*.json")) / 1024
    print(
        f"Exported info.json + {len(mcp_calls)} MCP presets + {len(docx_searches)} docx probes "
        f"to {OUT} ({total_kb:.1f} KB)"
    )


if __name__ == "__main__":
    main()
