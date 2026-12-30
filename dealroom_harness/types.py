"""Shared data types across adapters, Part 1 pipelines, Part 2 agent, and Part 3 evaluator.

Security / Benchmark Integrity Rule:
  SolverTaskInput intentionally omits `criteria`. Only `EvalAnswerKey` (used exclusively
  inside `dealroom_harness.eval`) carries grading criteria.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Protocol, TypedDict

Message = Dict[str, str]  # {"role": "system" | "user" | "assistant", "content": str}
LMCallable = Callable[[List[Message]], str]


# ---------- Task & Corpus Records ----------


@dataclass(frozen=True)
class SolverTaskInput:
    """Strictly zero-leakage task specification given to solver pipelines & agents."""

    task_id: str
    title: str
    work_type: str
    tags: List[str]
    instructions: str
    deliverables: Dict[str, str]  # logical name -> relative output filename
    documents_dir: str


@dataclass(frozen=True)
class CriterionSpec:
    id: str
    title: str
    deliverables: List[str]
    match_criteria: str


@dataclass(frozen=True)
class EvalAnswerKey:
    """Sealed grading rubric — ONLY imported/used inside dealroom_harness.eval."""

    task_id: str
    title: str
    deliverables: Dict[str, str]
    criteria: List[CriterionSpec]


@dataclass
class DocRecord:
    doc_id: str  # relative path inside documents_dir, e.g. "executed-loi.docx"
    rel_path: str
    title: str
    ext: str
    doc_type: str
    is_anchor: bool
    text: str
    lines: List[str]
    sheets: Optional[List[Dict[str, Any]]] = None
    meta: Dict[str, Any] = field(default_factory=dict)


@dataclass
class EmailRecord:
    id: str  # e.g. "eml-0001" or relative path
    rel_path: str
    date: str
    sender: str
    to: List[str]
    cc: List[str]
    subject: str
    body: str


class SearchResult(TypedDict):
    doc_id: str
    title: str
    start_line: int
    snippet: str
    score: float


class DocWindow(TypedDict):
    doc_id: str
    start_line: int
    end_line: int
    total_lines: int
    text: str


# ---------- Part 1 Pipeline Outputs ----------


@dataclass
class DealBaselineCard:
    deal_name: str = ""
    buyer: str = ""
    buyer_recipients: str = ""
    buyer_counsel: str = ""
    target: str = ""
    subsidiaries: List[str] = field(default_factory=list)
    structure: str = ""
    enterprise_value: str = ""
    valuation_multiple: str = ""
    net_debt_definition: str = ""
    transaction_expense_definition: str = ""
    holdback_and_survival: str = ""
    headline_claims: List[str] = field(default_factory=list)
    scheduled_approvals_or_disclosures: List[str] = field(default_factory=list)
    anchor_docs_used: List[str] = field(default_factory=list)
    raw_summary: str = ""


@dataclass
class TriageCard:
    doc_id: str
    classification: str  # "candidate_red_flag" | "cross_check_needed" | "cleared_non_issue" | "routine" | "unknown"
    risk_category: str
    title: str
    entities: List[str] = field(default_factory=list)
    numbers: List[str] = field(default_factory=list)
    location: str = ""
    verbatim_quote: str = ""
    quote_verified: bool = False
    reason: str = ""


@dataclass
class FindingRecord:
    issue_id: str  # e.g. "RF-01"
    title: str
    status: str  # "confirmed_red_flag" | "cleared_non_issue" | "unsubstantiated"
    category: str  # Financial/Valuation, Environmental/Regulatory, Contractual/Commercial, Employment/Labor, Insurance, Litigation, etc.
    severity: str  # "Critical" | "High" | "Medium" | "Low"
    summary: str
    financial_exposure: str = ""
    exposure_usd: Optional[float] = None
    support_docs: List[str] = field(default_factory=list)
    verified_quotes: List[Dict[str, str]] = field(default_factory=list)  # [{"doc_id": ..., "location": ..., "quote": ...}]
    recommended_action: str = ""
    open_questions: str = ""
    error: str = ""  # set when the check could not finish (timeout, unusable reply), so it is not a real "unproven"


# ---------- Part 2 Agent Harness Types (mirrors cs329z_hw1/types.py) ----------


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: Dict[str, Any]  # JSON Schema object
    fn: Callable[..., Any]
    read_only: bool = True


@dataclass
class ToolCall:
    name: str
    args: Dict[str, Any]


@dataclass
class ToolResult:
    status: str  # "ok" | "unknown_tool" | "invalid_args" | "tool_error" | "denied"
    content: str


@dataclass
class ParsedResponse:
    text: str
    tool_call: Optional[ToolCall]
    error: Optional[str]


@dataclass
class ApprovalDecision:
    approved: bool
    reason: str = ""


class UserIO(Protocol):
    def ask(self, question: str) -> str: ...
    def approve(self, call: ToolCall) -> ApprovalDecision: ...
    def pending_message(self) -> Optional[str]: ...


@dataclass
class AgentConfig:
    max_turns: int = 25
    token_budget: int = 400_000
    context_budget: int = 16_000
    mode: str = "auto"  # "auto" | "confirm"
    deny_rules: List[str] = field(
        default_factory=lambda: [r"task\.json", r"\brm\b", r"\bmv\b", r"\bchmod\b"]
    )
    workspace: Optional[Path] = None
    documents_dir: Optional[Path] = None
    memory_dir: Optional[Path] = None
    terminal_timeout: float = 10.0
    user: Optional[UserIO] = None
    aux_lm: Optional[LMCallable] = None
    require_quotes: bool = True  # refuse a finding whose quote is not word for word in its file (agent/proof.py)


@dataclass
class AgentResult:
    text: str
    status: str  # "done" | "max_turns" | "token_budget" | "malformed"
    transcript: List[Dict[str, Any]]


# ---------- Part 3 Evaluation Types ----------


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class CriterionVerdict:
    id: str
    title: str
    passed: bool
    evidence: str = ""
    reason: str = ""
