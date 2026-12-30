"""Self-contained Markdown report & trajectory compiler for `multiagent`."""

from __future__ import annotations

from collections import defaultdict
import datetime as dt
import json
from pathlib import Path
from typing import Any, Dict, List, Sequence

from multiagent.types import AgentRunReport, DealFinding, DealSpineCharter, DealTeamResult

CATEGORY_ORDER = [
    "Financial/Valuation",
    "Contractual/Commercial",
    "Litigation",
    "Corporate/Governance",
    "Tax",
    "IP/Technology",
    "Employment/Labor",
    "Environmental/Regulatory",
    "Insurance",
    "Other",
]


def render_red_flags_report_markdown(
    charter: DealSpineCharter,
    red_flags: Sequence[DealFinding],
    cleared_items: Sequence[DealFinding],
    agent_reports: Sequence[AgentRunReport],
    executive_narrative: str = "",
) -> str:
    """Compile an institutional-grade M&A Due Diligence Red Flags Report (`red-flags-report.md`)."""
    today = dt.date.today().strftime("%B %d, %Y")
    crit_n = sum(1 for f in red_flags if f.severity == "Critical")
    high_n = sum(1 for f in red_flags if f.severity == "High")
    med_n = sum(1 for f in red_flags if f.severity == "Medium")
    low_n = sum(1 for f in red_flags if f.severity == "Low")

    lines: List[str] = [
        "# M&A Due Diligence Red Flags Report",
        "",
        f"- **TO:** {charter.buyer or 'Investment Committee / Deal Team'}",
        "- **FROM:** Multi-Agent M&A Due Diligence Deal Team",
        f"- **DATE:** {today}",
        f"- **RE:** Confirmatory Red Flag Due Diligence Review — {charter.target or charter.deal_name or 'Target VDR'}",
        "",
        "## 1. Executive Summary & Deal Baseline",
        "",
        f"- **Transaction / Target:** {charter.deal_name or 'N/A'} ({charter.target or 'N/A'})",
        f"- **Structure & Valuation:** {charter.structure or 'N/A'} | {charter.purchase_price_and_ev or 'N/A'}",
        f"- **Net Debt / Indebtedness Definition:** {charter.net_debt_definition or 'Per governing agreement'}",
        f"- **Net Working Capital Treatment:** {charter.working_capital_definition or 'Per governing schedules'}",
        f"- **Transaction Expenses Treatment:** {charter.transaction_expenses_definition or 'Per governing agreement'}",
        f"- **Escrow / Caps / Survival:** {charter.escrow_cap_and_survival or 'Per governing agreement'}",
        "",
    ]

    if executive_narrative.strip():
        lines.append(executive_narrative.strip())
        lines.append("")

    lines.append(
        f"Total confirmed red flags identified across workstreams: **{len(red_flags)}** "
        f"(Critical: **{crit_n}**, High: **{high_n}**, Medium: **{med_n}**, Low: **{low_n}**). "
        f"Cleared / non-issue items documented: **{len(cleared_items)}**."
    )
    lines.append("")

    # Multi-Agent Workstream Coverage Table
    if agent_reports:
        lines.extend(
            [
                "### Multi-Agent Deal Team Coverage",
                "",
                "| Agent / Workstream | Subfolders Audited | VDR Files | Docs Opened | Excels Inspected | Findings |",
                "|---|---|---:|---:|---:|---:|",
            ]
        )
        for rep in agent_reports:
            lines.append(
                f"| {rep.role_title} (`{rep.agent_id}`) | {len(rep.assigned_subfolders)} | "
                f"{rep.doc_count} | {len(rep.docs_opened)} | {len(rep.excels_inspected)} | "
                f"{rep.findings_submitted} |"
            )
        lines.append("")

    # Summary Table of Red Flags
    lines.extend(
        [
            "### Red Flag Summary Register",
            "",
            "| Issue ID | Category | Severity | Finding Title | Estimated Financial Exposure | Supporting VDR Documents |",
            "|---|---|---|---|---|---|",
        ]
    )
    for f in red_flags:
        docs_cell = ", ".join(f"`{d}`" for d in f.support_docs[:8])
        title_clean = f.title.replace("|", "/")
        exp_clean = (f.financial_exposure or "Unquantified / structural").replace("|", "/").replace("\n", " ")
        lines.append(
            f"| {f.issue_id} | {f.category} | {f.severity} | {title_clean} | {exp_clean} | {docs_cell} |"
        )
    lines.append("")

    # Detailed Red Flag Analysis by Category
    lines.extend(["## 2. Detailed Red Flag Analysis by Workstream Category", ""])
    by_cat: Dict[str, List[DealFinding]] = defaultdict(list)
    for f in red_flags:
        cat = f.category if f.category in CATEGORY_ORDER else "Other"
        by_cat[cat].append(f)

    for cat in CATEGORY_ORDER:
        items = by_cat.get(cat, [])
        if not items:
            continue
        lines.append(f"### {cat}")
        lines.append("")
        for f in items:
            lines.append(f"#### [{f.issue_id}] {f.title}")
            lines.append(f"- **Severity:** {f.severity}")
            if f.source_agents:
                lines.append(f"- **Contributing Workstream Agent(s):** {', '.join(f.source_agents)}")
            lines.append(f"- **Source Document(s):** {', '.join(f'`{d}`' for d in f.support_docs)}")
            lines.append(
                f"- **Estimated Financial Exposure:** {f.financial_exposure or 'See analysis below'}"
            )
            if f.disclosure_status:
                lines.append(f"- **Disclosure Schedule Status:** {f.disclosure_status}")
            if f.agreement_impact:
                lines.append(f"- **Governing Agreement / Net Debt / Escrow Impact:** {f.agreement_impact}")
            lines.append(f"- **Analysis & Supporting Evidence:** {f.summary}")
            for q in f.verified_quotes:
                q_txt = str(q.get("quote") or "").replace("\n", " ").strip()
                q_doc = str(q.get("doc_id") or "").strip()
                q_loc = str(q.get("location") or "").strip()
                loc_suffix = f" ({q_loc})" if q_loc else ""
                if q_txt and q_doc:
                    lines.append(f'  > "{q_txt}" — `{q_doc}`{loc_suffix}')
            if f.recommended_action:
                lines.append(f"- **Recommended Deal Protections & Remedies:** {f.recommended_action}")
            if f.open_questions:
                lines.append(f"- **Open Confirmatory Questions:** {f.open_questions}")
            lines.append("")

    # Cleared / Non-Issue Distractors
    if cleared_items:
        lines.extend(
            [
                "## 3. Cleared Items & Non-Material Distractors Reviewed",
                "",
                "| Item ID | Category | Item Reviewed | Clearance Rationale | Source Document(s) |",
                "|---|---|---|---|---|",
            ]
        )
        for c in cleared_items:
            docs_cell = ", ".join(f"`{d}`" for d in c.support_docs[:5])
            rat = (c.summary or "").replace("|", "/").replace("\n", " ")
            lines.append(
                f"| {c.issue_id} | {c.category} | {c.title.replace('|', '/')} | {rat} | {docs_cell} |"
            )
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def write_outputs(
    output_dir: Path,
    report_filename: str,
    markdown_text: str,
    result: DealTeamResult,
) -> None:
    """Write the Markdown deliverable and full `multiagent_trace.json`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / report_filename
    trace_path = output_dir / "multiagent_trace.json"
    report_path.write_text(markdown_text, encoding="utf-8")
    trace_path.write_text(json.dumps(result.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
