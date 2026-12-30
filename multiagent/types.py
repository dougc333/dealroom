"""Data structures for the standalone `multiagent` M&A Deal Team package."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional

ChatMessage = Dict[str, str]
ModelCallable = Callable[[List[ChatMessage]], str]


@dataclass
class DealTeamConfig:
    """Configuration for the Multi-Agent Deal Team."""

    max_workstreams: int = 7
    specialist_max_turns: int = 7
    lead_max_turns: int = 4
    concurrency: int = 6
    max_findings_per_specialist: int = 8
    max_total_findings: int = 35
    digest_chars_per_subfolder: int = 4500
    doc_window_lines: int = 110
    dedup_jaccard: float = 0.48


@dataclass
class VDRDoc:
    """Normalized representation of a single Virtual Data Room file."""

    doc_id: str
    rel_path: str
    top_folder: str
    subfolder: str
    title: str
    ext: str
    text: str
    lines: List[str] = field(default_factory=list)
    sheets: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class DisclosureEntry:
    """Deterministic entry parsed from the Disclosure Schedules."""

    schedule_id: str
    doc_id: str
    heading: str
    entities: List[str] = field(default_factory=list)
    dollar_figures: List[str] = field(default_factory=list)
    excerpt: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SubfolderDigest:
    """$0 structural compression of a single VDR subfolder."""

    subfolder: str
    top_folder: str
    doc_count: int
    xlsx_count: int
    eml_count: int
    orig_chars: int
    digest_text: str
    high_signal_docs: List[str] = field(default_factory=list)


@dataclass
class DealSpineCharter:
    """Authoritative deal context broadcast by DealLeadAgent to all specialists."""

    deal_name: str = ""
    buyer: str = ""
    target: str = ""
    structure: str = ""
    purchase_price_and_ev: str = ""
    net_debt_definition: str = ""
    working_capital_definition: str = ""
    transaction_expenses_definition: str = ""
    escrow_cap_and_survival: str = ""
    closing_conditions_summary: str = ""
    priority_watch_items: List[str] = field(default_factory=list)
    spine_docs_inspected: List[str] = field(default_factory=list)

    def to_brief(self) -> str:
        lines = [
            f"Deal: {self.deal_name or 'M&A Due Diligence Review'}",
            f"Buyer: {self.buyer or 'N/A'} | Target: {self.target or 'N/A'}",
            f"Structure: {self.structure or 'N/A'} | Valuation/Price: {self.purchase_price_and_ev or 'N/A'}",
            f"Net Debt / Indebtedness: {self.net_debt_definition or 'Check Merger Agreement / LOI'}",
            f"Net Working Capital: {self.working_capital_definition or 'Check NWC schedules'}",
            f"Transaction Expenses: {self.transaction_expenses_definition or 'Check Merger Agreement / LOI'}",
            f"Escrow / Caps / Survival: {self.escrow_cap_and_survival or 'Check Merger Agreement / LOI'}",
            f"Closing Conditions: {self.closing_conditions_summary or 'Standard consents & approvals'}",
        ]
        if self.priority_watch_items:
            lines.append("Cross-Workstream Watch Items: " + " ; ".join(self.priority_watch_items[:12]))
        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class WorkstreamSpec:
    """Definition of one specialist associate seat on the Deal Team."""

    key: str
    agent_name: str
    role_title: str
    default_category: str
    folder_regex: str
    mandate: str


@dataclass
class AgentStepLog:
    """Single recorded step in an agent's execution trajectory."""

    turn: int
    action: str
    args: Dict[str, Any]
    observation_preview: str


@dataclass
class DealFinding:
    """A verified, provenance-grounded due diligence finding or cleared item."""

    issue_id: str
    matter_key: str
    title: str
    category: str
    severity: str  # "Critical" | "High" | "Medium" | "Low"
    status: str  # "confirmed_red_flag" | "cleared_non_issue"
    summary: str
    financial_exposure: str
    exposure_usd: Optional[float] = None
    disclosure_status: str = ""
    agreement_impact: str = ""
    support_docs: List[str] = field(default_factory=list)
    verified_quotes: List[Dict[str, str]] = field(default_factory=list)
    recommended_action: str = ""
    open_questions: str = ""
    source_agents: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AgentRunReport:
    """Execution record for a single agent in the Multi-Agent Deal Team."""

    agent_id: str
    role_title: str
    assigned_subfolders: List[str]
    doc_count: int
    turns_used: int
    docs_opened: List[str]
    excels_inspected: List[str]
    findings_submitted: int
    stopped_reason: str
    steps: List[AgentStepLog] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "role_title": self.role_title,
            "assigned_subfolders": list(self.assigned_subfolders),
            "doc_count": self.doc_count,
            "turns_used": self.turns_used,
            "docs_opened": list(self.docs_opened),
            "excels_inspected": list(self.excels_inspected),
            "findings_submitted": self.findings_submitted,
            "stopped_reason": self.stopped_reason,
            "steps": [asdict(s) for s in self.steps],
        }


@dataclass
class DealTeamResult:
    """Complete output of the Multi-Agent Deal Team run."""

    charter: DealSpineCharter
    findings: List[DealFinding]
    cleared_items: List[DealFinding]
    agent_reports: List[AgentRunReport]
    report_markdown_path: str
    trace_json_path: str
    stats: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "charter": self.charter.to_dict(),
            "red_flags_count": len(self.findings),
            "cleared_items_count": len(self.cleared_items),
            "agents_count": len(self.agent_reports),
            "report_markdown_path": self.report_markdown_path,
            "trace_json_path": self.trace_json_path,
            "stats": dict(self.stats),
            "agent_reports": [r.to_dict() for r in self.agent_reports],
            "findings": [f.to_dict() for f in self.findings],
            "cleared_items": [c.to_dict() for c in self.cleared_items],
        }
