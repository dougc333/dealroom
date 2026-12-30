"""3-Phase Matter Dossier Audit Pipeline for large Tier-2 VDRs (> 50 docs).

Each phase runs and persists its JSON artifacts independently so every stage can
be inspected offline (`--phase 0|1|2|3|all`), without modifying the small-room
`flat_exhaustive` pipeline (`<= 50` docs).

  Phase 0 ($0 deterministic offline check):
    Locates core transaction documents & Disclosure Schedules, builds the
    deterministic Disclosure Schedule Index, enumerates 100% breadcrumb sources
    (`.eml`, `.pptx`, Board/Committee Minutes), and computes `$0` 2-level
    Subfolder Structural Digests (sibling boilerplate factoring for text docs +
    full sheet/summary/variance/formula-check profiling for `.xlsx`/`.csv`).

  Phase 1 (Unbreakable Deal Spine & 100% Breadcrumb Exhaustion):
    Section-chunks core `2.x` transaction docs (Merger Agreement / SPA / LOI,
    Disclosure Schedules, Net-Debt / Working Capital / Retention / Legal Reserve
    bridges), extracts governing definitions via `aux_lm`, and exhaustively
    batches 100% of `.eml`, `.pptx`, and Board/Committee Minutes through `aux_lm`
    to produce a quote-verified Breadcrumb Lead Ledger.
    Persists `phase1_spine_and_breadcrumbs.json`.

  Phase 2 (Quota-Protected Subfolder Structural Diff & Canonical Matter Registry):
    Builds `$0` 2-level Subfolder Structural Digests (saved to
    `phase2_subfolder_digests.json`), runs one independent quota-protected
    `aux_lm` pass per subfolder cross-referenced against the Phase-1 Deal Spine
    and Breadcrumb Leads, and deterministically canonicalizes duplicate matter
    tickets across folders while guaranteeing per-domain minimum representation.
    Persists `phase2_canonical_matters.json`.

  Phase 3 (Deep Multi-Doc & Python-Math Matter Dossier Builder):
    For each canonical Matter Ticket, assembles a rich Matter Evidence Packet
    (relevant `.docx`/`.eml`/`.pptx` sections, `.xlsx` summary/reconciliation
    tables + Python-computed numeric totals, matching Disclosure Schedule
    entries, Deal Spine definitions, and Breadcrumb Leads) and prompts
    `verify_lm` for the 6-Point Deal-Spine Cross-Check. Strictly grounds all
    `support_docs` and `verified_quotes` against `docs_by_id`.
    Persists `phase3_matter_dossiers.json`.

Pure Python 3.9+ stdlib (optional `openpyxl` fast-path if installed; falls back
to pure-stdlib `tools.xlsx_tools.parse_workbook` and `DocRecord` text parsing).
Zero rubric/criteria leakage: never reads `task.json` or pre-baked summaries.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import re
import socket
import sys
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from dealroom_harness.data import verify_quote_in_text
from dealroom_harness.llm import BudgetExceeded, OutputTruncated, ScriptedLM, split_thinking
from dealroom_harness.pipelines.cross_doc_qa import (
    VALID_SEVERITIES,
    VALID_STATUSES,
    _clean_support,
    _extract_json_obj,
    _normalize_severity,
    _normalize_status,
    _parse_exposure_usd,
    _verify_quotes,
)
from dealroom_harness.types import (
    DealBaselineCard,
    DocRecord,
    FindingRecord,
    LMCallable,
    Message,
)


# ---------- Constants & Compiled Patterns ----------

PHASE0_FILE = "phase0_spine_index.json"
PHASE1_FILE = "phase1_spine_and_breadcrumbs.json"
PHASE2_DIGESTS_FILE = "phase2_subfolder_digests.json"
PHASE2_MATTERS_FILE = "phase2_canonical_matters.json"
PHASE3_DOSSIERS_FILE = "phase3_matter_dossiers.json"

_DOLLAR_RE = re.compile(
    r"(?P<neg>-\s*|\(\s*)?\$\s*(?P<num>[0-9][0-9,]*(?:\.[0-9]+)?)\s*"
    r"(?P<unit>billion|bn|b|million|mm|mn|m|thousand|k)?\b(?:\s*\))?",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"\b([0-9]{1,3}(?:\.[0-9]{1,2})?)\s*%")
_CONTRACT_OR_DOCKET_RE = re.compile(
    r"\b([A-Z]{2,6}(?:-[A-Z0-9]{2,8}){1,4}|(?:Case|Docket)\s+No\.?\s*[A-Z0-9-]+)\b"
)
_SCHEDULE_HEADING_RE = re.compile(
    r"^\s*((?:Disclosure\s+)?Schedule\s+\d+(?:\.\d+)*(?:\([a-z0-9]+\))*)"
    r"(?:\s*[|\-–—:]\s*(.+))?$",
    re.IGNORECASE,
)
_SECTION_HEADING_RE = re.compile(
    r"^\s*(?:ARTICLE\s+[IVXLC\d]+|Section\s+\d+(?:\.\d+)*|Schedule\s+\d+(?:\.\d+)*|EXHIBIT\s+[A-Z0-9]+|\d+\.\d+\s+[A-Z])\b",
    re.IGNORECASE,
)
_SHEET_LINE_RE = re.compile(r"^\[Sheet:\s*([^|\]]+?)\s*\|\s*R(\d+)\]\s*(.*)$")
_SLIDE_HEADING_RE = re.compile(r"^\[Slide\s+(\d+)\]\s*(.*)$")
_SUM_FORMULA_RE = re.compile(
    r"^=\s*SUM\(\s*([A-Z]{1,3})(\d+)\s*:\s*([A-Z]{1,3})(\d+)\s*\)$",
    re.IGNORECASE,
)
_EXCEL_ERROR_TOKENS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")
_SUMMARY_ROW_RE = re.compile(
    r"\b(?:total|subtotal|net|gross|reconcil|variance|diff(?:erence)?|bridge|"
    r"adjust(?:ed|ment)|reserve|accrual|exception|unaccrued|unreconciled|"
    r"discrepanc|earnout|retention|indebtedness|working\s+capital|escrow|"
    r"holdback|debt[- ]like|contingent|settlement|penalty|overhang|summary|"
    r"balance|ending|opening|change|delta|error|note|footnote|comment|warning)\b",
    re.IGNORECASE,
)
_CORE_SPINE_NAME_RE = re.compile(
    r"(?:merger[- ]agreement|agreement[- ]and[- ]plan[- ]of[- ]merger|"
    r"stock[- ]purchase[- ]agreement|purchase[- ]agreement|disclosure[- ]schedule|"
    r"letter[- ]of[- ]intent|\bloi\b|net[- ]debt|working[- ]capital|"
    r"retention[- ]pool|legal[- ]reserve|closing[- ]bridge|ebitda[- ]bridge|"
    r"oibda[- ]bridge|schedule[- ]1\.1|schedule[- ]4\.5|schedule[- ]6\.12)",
    re.IGNORECASE,
)
_HIGH_SIGNAL_CLAUSE_RE = re.compile(
    r"\b(?:change[- ]of[- ]control|anti[- ]assignment|novation|non[- ]assignable|"
    r"consent\s+required|most\s+favored\s+nation|\bmfn\b|termination\s+for\s+convenience|"
    r"exclusiv(?:e|ity)|non[- ]compete|prepayment|make[- ]whole|default|breach|"
    r"unaccrued|unreserved|underaccrued|discrepanc|unreconciled|restatement|"
    r"material\s+weakness|litigation|lawsuit|arbitration|subpoena|settlement|"
    r"notice\s+of\s+violation|enforcement|penalty|consent\s+order|permit|"
    r"untransferred|remediation|contamination|gradual|vapor\s+intrusion|exclusion|"
    r"uninsured|severance|retention|erisa|nlrb|union|misclassif|280g|382|409a|"
    r"uncertain\s+tax|transfer\s+pricing|audit|open[- ]source|\bgpl\b|data\s+breach|"
    r"sanctions|earnout|contingent|ceiling|cap|residual|co[- ]financ|participation)\b",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "are", "was", "were",
    "have", "has", "had", "not", "but", "into", "under", "over", "per", "all",
    "any", "its", "our", "their", "company", "target", "buyer", "seller", "inc",
    "llc", "llp", "lp", "ltd", "corp", "corporation", "holdings", "group",
    "media", "partners", "capital", "agreement", "contract", "schedule",
    "section", "document", "matter", "issue", "claim", "claims", "review",
    "analysis", "summary", "report", "memo", "email", "thread", "board",
    "committee", "minutes", "dated", "july", "june", "august", "may", "april",
    "march", "february", "january", "september", "october", "november",
    "december", "2020", "2021", "2022", "2023", "2024", "2025", "2026",
    "fy2021", "fy2022", "fy2023", "fy2024", "usd", "million", "thousand",
    "billion", "legal", "financial", "potential", "related", "other", "new",
    "non", "sub", "pre", "post", "pro", "forma", "general", "annual", "monthly",
}
_ENTITY_SUFFIX_RE = re.compile(
    r"\b(?:inc|incorporated|llc|lp|llp|ltd|limited|corp|corporation|co|company|"
    r"holdings|group|partners|plc|studio|studios|network|networks|entertainment)\b\.?",
    re.IGNORECASE,
)
_PROPER_ENTITY_RE = re.compile(
    r"\b([A-Z][a-zA-Z0-9&'.-]{2,}(?:\s+[A-Z][a-zA-Z0-9&'.-]{1,}){0,3}"
    r"(?:\s+(?:Inc\.|LLC|LLP|LP|Corp\.|Ltd\.|Studios?|Group|Holdings|Pictures|Guild|Commission|Bank))?)\b"
)
_DATE_STEM_RE = re.compile(
    r"(?:[-_ ](?:19|20)\d{2}(?:[-_ ]\d{2}){0,2}|"
    r"[-_ ](?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[-_ ]\d{1,2}[-_ ](?:19|20)\d{2}|"
    r"[-_ ](?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[-_ ](?:19|20)\d{2}|"
    r"[-_ ]fy\d{2,4}(?:[-_ ]q\d)?|[-_ ]q[1-4][-_ ](?:19|20)\d{2}|"
    r"[-_ ]v\d+(?:\.\d+)?|[-_ ]\d{3,}|[-_ ](?:final|draft|executed|signed|redline|clean|copy))",
    re.IGNORECASE,
)
_BOILERPLATE_SKIP_LINE_RE = re.compile(r"^\s*(?:page\s+\d+|\d+\s*$|table\s+of\s+contents)", re.IGNORECASE)
_SEVERITY_RANK = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}

VALID_MATTER_STATUSES = {"candidate_red_flag", "cleared_non_issue"}
_DOMAIN_MAP = {
    "1.0": "Corporate/Governance",
    "2.0": "Transaction/Deal Spine",
    "3.0": "Capitalization/Equity",
    "4.0": "Financial/Valuation",
    "5.0": "Debt/Financing",
    "6.0": "Contractual/Commercial",
    "7.0": "IP/Content/Technology",
    "8.0": "Employment/Labor",
    "9.0": "Regulatory/Government",
    "10.0": "Privacy/Cyber/Sanctions",
    "11.0": "Tax",
    "12.0": "Real Estate/Environmental",
    "13.0": "Litigation/Claims",
    "14.0": "Insurance",
}


# ---------- Configuration ----------


@dataclass
class MatterDossierConfig:
    """Configuration for the 3-phase Matter Dossier Audit pipeline."""

    spine_chunk_chars: int = 8000
    max_spine_chunks: int = 18
    breadcrumb_batch_size: int = 4
    breadcrumb_doc_chars: int = 3200
    max_workers: int = 6
    max_digest_chars_per_subfolder: int = 14_000
    max_xlsx_profile_chars: int = 3800
    max_xlsx_inspect_per_subfolder: int = 20
    max_canonical_matters: int = 45
    min_matters_per_domain: int = 1
    max_packet_chars: int = 22_000
    dedup_jaccard: float = 0.55
    use_disk_xlsx: bool = True

    @classmethod
    def from_env(cls, **overrides: Any) -> "MatterDossierConfig":
        def _env_int(name: str, default: int) -> int:
            raw = os.environ.get(name, "").strip()
            if raw:
                try:
                    return max(1, int(raw))
                except ValueError:
                    pass
            return default

        cfg = cls(
            max_workers=_env_int("DEALROOM_CONCURRENCY", cls.max_workers),
            max_canonical_matters=_env_int("DEALROOM_MAX_MATTERS", cls.max_canonical_matters),
            breadcrumb_batch_size=_env_int("DEALROOM_BREADCRUMB_BATCH", cls.breadcrumb_batch_size),
            min_matters_per_domain=_env_int("DEALROOM_MIN_PER_DOMAIN", cls.min_matters_per_domain),
        )
        for k, v in overrides.items():
            if hasattr(cfg, k) and v is not None:
                setattr(cfg, k, v)
        return cfg


# ---------- Data Models ----------


@dataclass
class DisclosureScheduleEntry:
    """Deterministic entry extracted from a Disclosure Schedule document."""

    schedule_id: str
    title: str
    doc_id: str
    entities: List[str] = field(default_factory=list)
    contract_or_docket_ids: List[str] = field(default_factory=list)
    dollar_amounts: List[str] = field(default_factory=list)
    is_carveout_or_exception: bool = False
    excerpt: str = ""
    char_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DealSpine:
    """Governing transaction definitions + deterministic Disclosure Schedule index."""

    core_doc_ids: List[str] = field(default_factory=list)
    indebtedness_net_debt: str = ""
    transaction_expenses: str = ""
    net_working_capital: str = ""
    caps_escrow_survival_rw: str = ""
    closing_conditions: str = ""
    key_thresholds: List[str] = field(default_factory=list)
    material_definitions: Dict[str, str] = field(default_factory=dict)
    disclosure_schedule_index: List[DisclosureScheduleEntry] = field(default_factory=list)
    chunks_processed: int = 0
    chunks_parsed: int = 0

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["disclosure_schedule_index"] = [e.to_dict() for e in self.disclosure_schedule_index]
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DealSpine":
        entries = [
            DisclosureScheduleEntry(**e)
            for e in (data.get("disclosure_schedule_index") or [])
            if isinstance(e, dict)
        ]
        return cls(
            core_doc_ids=list(data.get("core_doc_ids") or []),
            indebtedness_net_debt=str(data.get("indebtedness_net_debt") or ""),
            transaction_expenses=str(data.get("transaction_expenses") or ""),
            net_working_capital=str(data.get("net_working_capital") or ""),
            caps_escrow_survival_rw=str(data.get("caps_escrow_survival_rw") or ""),
            closing_conditions=str(data.get("closing_conditions") or ""),
            key_thresholds=list(data.get("key_thresholds") or []),
            material_definitions=dict(data.get("material_definitions") or {}),
            disclosure_schedule_index=entries,
            chunks_processed=int(data.get("chunks_processed") or 0),
            chunks_parsed=int(data.get("chunks_parsed") or 0),
        )

    def compact_summary(self, max_chars: int = 2400) -> str:
        parts = [
            f"Core Docs ({len(self.core_doc_ids)}): {', '.join(self.core_doc_ids[:8])}",
        ]
        if self.indebtedness_net_debt:
            parts.append(f"Indebtedness/Net Debt: {self.indebtedness_net_debt[:400]}")
        if self.transaction_expenses:
            parts.append(f"Transaction Expenses: {self.transaction_expenses[:350]}")
        if self.net_working_capital:
            parts.append(f"Net Working Capital: {self.net_working_capital[:350]}")
        if self.caps_escrow_survival_rw:
            parts.append(f"Caps/Escrow/Survival/R&W: {self.caps_escrow_survival_rw[:400]}")
        if self.closing_conditions:
            parts.append(f"Closing Conditions: {self.closing_conditions[:350]}")
        if self.key_thresholds:
            parts.append("Thresholds: " + " | ".join(self.key_thresholds[:8]))
        if self.disclosure_schedule_index:
            sched_ids = [e.schedule_id for e in self.disclosure_schedule_index[:30]]
            parts.append(f"Disclosure Schedules Indexed ({len(self.disclosure_schedule_index)}): {', '.join(sched_ids)}")
        out = "\n".join(parts)
        return out[:max_chars]


@dataclass
class BreadcrumbLead:
    """One quote-verified narrative lead extracted from `.eml`, `.pptx`, or Minutes."""

    lead_id: str
    matter_slug: str
    domain: str
    entities: List[str] = field(default_factory=list)
    referenced_docs_or_sections: List[str] = field(default_factory=list)
    dollar_figures: List[str] = field(default_factory=list)
    summary: str = ""
    source_doc_id: str = ""
    verbatim_quote: str = ""
    quote_verified: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BreadcrumbLead":
        return cls(
            lead_id=str(data.get("lead_id") or ""),
            matter_slug=str(data.get("matter_slug") or ""),
            domain=str(data.get("domain") or "Other"),
            entities=list(data.get("entities") or []),
            referenced_docs_or_sections=list(data.get("referenced_docs_or_sections") or []),
            dollar_figures=list(data.get("dollar_figures") or []),
            summary=str(data.get("summary") or ""),
            source_doc_id=str(data.get("source_doc_id") or ""),
            verbatim_quote=str(data.get("verbatim_quote") or ""),
            quote_verified=bool(data.get("quote_verified")),
        )


@dataclass
class Phase1Result:
    """Persisted output of Phase 1: Deal Spine + 100% Breadcrumb Ledger."""

    spine: DealSpine
    breadcrumb_doc_ids: List[str] = field(default_factory=list)
    breadcrumb_leads: List[BreadcrumbLead] = field(default_factory=list)
    batches_attempted: int = 0
    batches_parsed: int = 0
    stopped_on_budget: bool = False
    duration_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        verified_q = sum(1 for b in self.breadcrumb_leads if b.quote_verified)
        return {
            "stats": {
                "core_docs": len(self.spine.core_doc_ids),
                "disclosure_schedules_indexed": len(self.spine.disclosure_schedule_index),
                "breadcrumb_docs_total": len(self.breadcrumb_doc_ids),
                "breadcrumb_leads": len(self.breadcrumb_leads),
                "breadcrumb_quotes_verified": verified_q,
                "batches_attempted": self.batches_attempted,
                "batches_parsed": self.batches_parsed,
                "stopped_on_budget": self.stopped_on_budget,
                "duration_ms": round(self.duration_ms, 1),
            },
            "spine": self.spine.to_dict(),
            "breadcrumb_doc_ids": list(self.breadcrumb_doc_ids),
            "breadcrumb_leads": [b.to_dict() for b in self.breadcrumb_leads],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Phase1Result":
        stats = data.get("stats") or {}
        return cls(
            spine=DealSpine.from_dict(data.get("spine") or {}),
            breadcrumb_doc_ids=list(data.get("breadcrumb_doc_ids") or []),
            breadcrumb_leads=[
                BreadcrumbLead.from_dict(b)
                for b in (data.get("breadcrumb_leads") or [])
                if isinstance(b, dict)
            ],
            batches_attempted=int(stats.get("batches_attempted") or 0),
            batches_parsed=int(stats.get("batches_parsed") or 0),
            stopped_on_budget=bool(stats.get("stopped_on_budget")),
            duration_ms=float(stats.get("duration_ms") or 0.0),
        )


@dataclass
class WorkbookProfile:
    """Compact `$0` structural profile of a single `.xlsx` / `.csv` workbook."""

    doc_id: str
    orig_chars: int
    sheet_count: int
    sheets: List[Dict[str, Any]] = field(default_factory=list)
    summary_rows: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    formula_count: int = 0
    formula_anomalies: List[Dict[str, Any]] = field(default_factory=list)
    largest_dollars: List[str] = field(default_factory=list)
    profile_source: str = "text"  # "openpyxl" | "stdlib_xlsx" | "sheets" | "text"
    digest_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SubfolderStructuralDigest:
    """`$0` structural diff & spreadsheet digest for one 2-level VDR subfolder."""

    subfolder: str
    domain: str
    doc_count: int
    orig_chars: int
    digest_chars: int
    ext_counts: Dict[str, int] = field(default_factory=dict)
    sibling_clusters: List[Dict[str, Any]] = field(default_factory=list)
    workbook_profiles: List[Dict[str, Any]] = field(default_factory=list)
    outliers: List[str] = field(default_factory=list)
    top_dollars: List[str] = field(default_factory=list)
    contract_or_docket_ids: List[str] = field(default_factory=list)
    doc_ids: List[str] = field(default_factory=list)
    digest_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SubfolderStructuralDigest":
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class MatterTicket:
    """Canonical or nominated M&A diligence matter spanning 1 or more subfolders."""

    matter_slug: str
    title: str
    category: str
    status: str = "candidate_red_flag"  # "candidate_red_flag" | "cleared_non_issue"
    entities: List[str] = field(default_factory=list)
    contract_or_docket_ids: List[str] = field(default_factory=list)
    primary_docs: List[str] = field(default_factory=list)
    source_subfolders: List[str] = field(default_factory=list)
    breadcrumb_lead_ids: List[str] = field(default_factory=list)
    hypothesis: str = ""
    preliminary_exposure_usd: Optional[float] = None
    domain_bucket: str = ""
    priority_score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MatterTicket":
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Phase2Result:
    """Persisted output of Phase 2: Subfolder Digests + Canonical Matter Registry."""

    digests: List[SubfolderStructuralDigest] = field(default_factory=list)
    raw_tickets: List[MatterTicket] = field(default_factory=list)
    canonical_matters: List[MatterTicket] = field(default_factory=list)
    subfolders_attempted: int = 0
    subfolders_parsed: int = 0
    stopped_on_budget: bool = False
    duration_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        orig_total = sum(d.orig_chars for d in self.digests)
        dig_total = sum(d.digest_chars for d in self.digests)
        xlsx_total = sum(len(d.workbook_profiles) for d in self.digests)
        return {
            "stats": {
                "subfolders": len(self.digests),
                "orig_chars_total": orig_total,
                "digest_chars_total": dig_total,
                "compression_ratio": round(orig_total / dig_total, 2) if dig_total else 0.0,
                "xlsx_workbooks_profiled": xlsx_total,
                "raw_tickets": len(self.raw_tickets),
                "canonical_matters": len(self.canonical_matters),
                "subfolders_attempted": self.subfolders_attempted,
                "subfolders_parsed": self.subfolders_parsed,
                "stopped_on_budget": self.stopped_on_budget,
                "duration_ms": round(self.duration_ms, 1),
            },
            "canonical_matters": [m.to_dict() for m in self.canonical_matters],
            "raw_ticket_count": len(self.raw_tickets),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Phase2Result":
        stats = data.get("stats") or {}
        matters = [
            MatterTicket.from_dict(m)
            for m in (data.get("canonical_matters") or [])
            if isinstance(m, dict)
        ]
        return cls(
            canonical_matters=matters,
            subfolders_attempted=int(stats.get("subfolders_attempted") or 0),
            subfolders_parsed=int(stats.get("subfolders_parsed") or 0),
            stopped_on_budget=bool(stats.get("stopped_on_budget")),
            duration_ms=float(stats.get("duration_ms") or 0.0),
        )


@dataclass
class Phase3Result:
    """Persisted output of Phase 3: Deep 6-Point Matter Dossiers -> FindingRecords."""

    findings: List[FindingRecord] = field(default_factory=list)
    dossiers: List[Dict[str, Any]] = field(default_factory=list)
    matters_attempted: int = 0
    matters_verified: int = 0
    stopped_on_budget: bool = False
    duration_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stats": {
                "matters_attempted": self.matters_attempted,
                "matters_verified": self.matters_verified,
                "findings_count": len(self.findings),
                "red_flags": sum(1 for f in self.findings if f.status == "confirmed_red_flag"),
                "cleared_items": sum(1 for f in self.findings if f.status == "cleared_non_issue"),
                "quotes_verified": sum(len(f.verified_quotes) for f in self.findings),
                "stopped_on_budget": self.stopped_on_budget,
                "duration_ms": round(self.duration_ms, 1),
            },
            "findings": [asdict(f) for f in self.findings],
            "dossiers": self.dossiers,
        }


@dataclass
class MatterDossierAuditResult:
    """Combined end-to-end result compatible with `adapters.py`."""

    findings: List[FindingRecord]
    phase1: Phase1Result
    phase2: Phase2Result
    phase3: Phase3Result

    @property
    def total_subfolders(self) -> int:
        return len(self.phase2.digests)

    @property
    def breadcrumb_docs_count(self) -> int:
        return len(self.phase1.breadcrumb_doc_ids)

    @property
    def canonical_matters_count(self) -> int:
        return len(self.phase2.canonical_matters)


# ---------- Small Deterministic Helpers ----------


def get_subfolder_key(doc_id: str) -> str:
    """Return 2-level VDR subfolder key (e.g. `4.0 Fin.../4.5 Working...`)."""
    norm = doc_id.replace("\\", "/").strip("/")
    parts = norm.split("/")
    if len(parts) >= 3:
        return f"{parts[0]}/{parts[1]}"
    if len(parts) == 2:
        return parts[0]
    return "(root)"


def get_domain_for_path(doc_or_folder: str) -> str:
    """Infer coarse diligence domain strictly from VDR folder numbering/name."""
    low = doc_or_folder.lower()
    m = re.match(r"^(\d+)\.0\b", doc_or_folder.strip())
    if m:
        key = f"{m.group(1)}.0"
        if key in _DOMAIN_MAP:
            return _DOMAIN_MAP[key]
    if "tax" in low:
        return "Tax"
    if "insur" in low:
        return "Insurance"
    if "litig" in low or "claim" in low:
        return "Litigation/Claims"
    if "employ" in low or "labor" in low or "payroll" in low or "benefit" in low:
        return "Employment/Labor"
    if "privac" in low or "cyber" in low or "sanction" in low or "security" in low:
        return "Privacy/Cyber/Sanctions"
    if "regulat" in low or "fcc" in low or "sec" in low or "antitrust" in low:
        return "Regulatory/Government"
    if "financ" in low or "account" in low or "oibda" in low or "ebitda" in low or "working capital" in low:
        return "Financial/Valuation"
    if "debt" in low or "treasur" in low or "credit" in low:
        return "Debt/Financing"
    if "estate" in low or "environ" in low or "facilit" in low:
        return "Real Estate/Environmental"
    if "content" in low or "rights" in low or "intellectual" in low or "software" in low:
        return "IP/Content/Technology"
    if "commerc" in low or "distribut" in low or "advert" in low or "talent" in low:
        return "Contractual/Commercial"
    if "capital" in low or "equity" in low:
        return "Capitalization/Equity"
    if "corp" in low or "govern" in low or "board" in low or "minute" in low:
        return "Corporate/Governance"
    if "transaction" in low or "merger" in low or "disclosure" in low:
        return "Transaction/Deal Spine"
    return "Other"


def get_top_folder(doc_or_folder: str) -> str:
    norm = doc_or_folder.replace("\\", "/").strip("/")
    return norm.split("/", 1)[0] if "/" in norm else norm


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:64] if s else "unnamed-matter"


def _parse_dollar_match(m: re.Match[str]) -> Optional[float]:
    raw_num = (m.group("num") or "").replace(",", "")
    unit = (m.group("unit") or "").lower()
    neg = bool(m.group("neg"))
    try:
        val = float(raw_num)
    except ValueError:
        return None
    if unit in ("billion", "bn", "b"):
        val *= 1_000_000_000.0
    elif unit in ("million", "mm", "mn", "m"):
        val *= 1_000_000.0
    elif unit in ("thousand", "k"):
        val *= 1_000.0
    return -val if neg else val


def _extract_dollars(text: str, *, limit: int = 8, min_abs: float = 1_000.0) -> List[str]:
    found: List[Tuple[float, str]] = []
    seen: Set[str] = set()
    for m in _DOLLAR_RE.finditer(text or ""):
        val = _parse_dollar_match(m)
        if val is None or abs(val) < min_abs:
            continue
        raw = re.sub(r"\s+", " ", m.group(0)).strip()
        if raw not in seen:
            seen.add(raw)
            found.append((abs(val), raw))
    found.sort(key=lambda x: x[0], reverse=True)
    return [raw for _, raw in found[:limit]]


def _extract_percents(text: str, *, limit: int = 5) -> List[str]:
    found: List[str] = []
    seen: Set[str] = set()
    for m in _PERCENT_RE.finditer(text or ""):
        s = f"{m.group(1)}%"
        if s not in seen:
            seen.add(s)
            found.append(s)
            if len(found) >= limit:
                break
    return found


def _extract_contract_or_docket_ids(text: str, *, limit: int = 8) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for m in _CONTRACT_OR_DOCKET_RE.finditer(text or ""):
        cid = re.sub(r"\s+", " ", m.group(1)).strip()
        # Reject common false positives like ISO dates 2024-07-08 or short boilerplate
        if re.match(r"^(?:19|20)\d{2}-\d{2}", cid):
            continue
        if len(cid) < 6:
            continue
        norm = cid.upper()
        if norm not in seen:
            seen.add(norm)
            out.append(cid)
            if len(out) >= limit:
                break
    return out


def _extract_entities(text: str, *, limit: int = 10) -> List[str]:
    counts: Counter[str] = Counter()
    ignore = {
        "Agreement", "Schedule", "Section", "Article", "Exhibit", "Company",
        "Parent", "Buyer", "Seller", "Target", "Board", "Committee", "Effective Date",
        "Merger Agreement", "Disclosure Schedules", "United States", "Delaware",
        "California", "New York", "Table Contents", "Document Identification",
        "Cover", "Slide", "Sheet", "Item", "Value", "Date", "Subject", "From", "To",
        "Confidential", "Summary", "Total", "Subtotal", "Notes", "Note", "Appendix",
    }
    for m in _PROPER_ENTITY_RE.finditer(text or ""):
        cand = m.group(1).strip(" .,:;")
        if len(cand) < 4 or cand in ignore:
            continue
        if all(w in ignore for w in cand.split()):
            continue
        if re.match(r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b", cand):
            continue
        counts[cand] += 1
    return [e for e, _ in counts.most_common(limit)]


def _extract_json_array_or_obj(raw: str) -> Any:
    """Robustly parse JSON object or array from LM output (stripping think tags/fences)."""
    obj = _extract_json_obj(raw)
    if obj is not None:
        return obj
    if not raw or not raw.strip():
        return None
    _, visible = split_thinking(raw)
    text = visible.strip() if visible.strip() else raw.strip()
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end > start:
        try:
            arr = json.loads(text[start : end + 1])
            if isinstance(arr, list):
                return arr
        except (ValueError, TypeError):
            pass
    return None


def _normalize_doc_list(raw_docs: Any, docs_by_id: Dict[str, DocRecord]) -> List[str]:
    """Strictly resolve nominated doc IDs against `docs_by_id`."""
    if not isinstance(raw_docs, list):
        return []
    by_base: Dict[str, List[str]] = defaultdict(list)
    for did in docs_by_id:
        by_base[did.rsplit("/", 1)[-1].lower()].append(did)
    out: List[str] = []
    seen: Set[str] = set()
    for item in raw_docs:
        cand = str(item or "").strip()
        if not cand:
            continue
        resolved: Optional[str] = None
        if cand in docs_by_id:
            resolved = cand
        else:
            matches = by_base.get(cand.rsplit("/", 1)[-1].lower(), [])
            if len(matches) == 1:
                resolved = matches[0]
        if resolved and resolved not in seen:
            seen.add(resolved)
            out.append(resolved)
    return out


def _safe_lm_call(lm: LMCallable, messages: List[Message]) -> Tuple[str, bool, bool]:
    """Call LM gracefully capturing BudgetExceeded and OutputTruncated (re-raising fatal network/key errors)."""
    try:
        return lm(messages), False, False
    except BudgetExceeded:
        return "", True, False
    except OutputTruncated as exc:
        return exc.text or "", False, True
    except (TimeoutError, socket.timeout) as exc:  # distinct types before Python 3.10
        # Skipping keeps the run alive, but the dropped call must be visible: its results are lost.
        head = str(messages[-1].get("content") or "")[:160].replace("\n", " ") if messages else ""
        print(
            f"[matter_dossier_audit] WARNING: LLM call timed out after {getattr(lm, 'timeout', '?')}s; "
            f"results dropped ({exc}). Prompt: {head}",
            file=sys.stderr,
            flush=True,
        )
        return "", False, False
    except RuntimeError as exc:
        msg = str(exc)
        if "LLM network error" in msg or "No LLM API key" in msg:
            raise
        return "", False, False
    except Exception:
        return "", False, False


def _tokens_for_dedup(text: str) -> Set[str]:
    return {t for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOPWORDS}


def _jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _format_num(val: float) -> str:
    if abs(val) >= 1_000_000:
        return f"${val / 1_000_000:,.2f}M"
    if abs(val) >= 1_000:
        return f"${val:,.0f}"
    return f"${val:,.2f}"


# ---------- Phase 1 Helpers: Deal Spine, Disclosure Index & Breadcrumbs ----------


def locate_deal_spine_docs(docs: Sequence[DocRecord]) -> List[DocRecord]:
    """Deterministically locate core transaction docs (`2.x`, DS, bridges)."""
    ranked: List[Tuple[int, str, DocRecord]] = []
    for d in docs:
        low = d.doc_id.lower()
        base = low.rsplit("/", 1)[-1]
        is_2x = low.startswith("2.") or "/2." in low
        score = 0
        if "disclosure-schedule" in base or "disclosure_schedule" in base or "disclosure schedule" in low:
            score += 100
        if "agreement-and-plan-of-merger" in base or "merger-agreement" in base or "stock-purchase-agreement" in base:
            score += 95
        if re.search(r"\bloi\b|letter-of-intent", base):
            score += 85
        if _CORE_SPINE_NAME_RE.search(base):
            score += 65
        if is_2x and d.ext in (".docx", ".pdf", ".txt", ".xlsx"):
            score += 35
        if d.is_anchor and (is_2x or "working-capital" in base or "net-debt" in base or "retention" in base or "reserve" in base):
            score += 25
        if score >= 50:
            ranked.append((score, d.doc_id, d))
    ranked.sort(key=lambda x: (-x[0], x[1]))
    return [d for _, _, d in ranked[:12]]


def build_disclosure_schedule_index(docs: Sequence[DocRecord]) -> List[DisclosureScheduleEntry]:
    """Deterministically parse Disclosure Schedule documents into indexed entries."""
    ds_docs = [
        d for d in docs
        if re.search(r"disclosure[-_ ]schedule", d.doc_id, re.IGNORECASE)
        and d.ext.lower() in (".docx", ".txt", ".md", ".pdf")
    ]
    if not ds_docs:
        ds_docs = [
            d for d in docs
            if d.ext.lower() in (".docx", ".txt", ".md")
            and "disclosure schedules" in (d.text[:2500] or "").lower()
        ][:3]

    entries: List[DisclosureScheduleEntry] = []
    seen_keys: Set[Tuple[str, str]] = set()
    for doc in ds_docs:
        lines = doc.lines if doc.lines else doc.text.splitlines()
        cur_id = ""
        cur_title = ""
        cur_buf: List[str] = []

        def _flush() -> None:
            if not cur_id:
                return
            body = "\n".join(cur_buf).strip()
            norm_id = re.sub(r"\s+", " ", cur_id).strip()
            # Keep richest version if TOC + body both list same schedule ID
            key = (doc.doc_id, norm_id.lower())
            if key in seen_keys and len(body) < 40:
                return
            if key in seen_keys:
                for idx, existing in enumerate(entries):
                    if (existing.doc_id, existing.schedule_id.lower()) == key:
                        if len(body) > existing.char_count:
                            entries[idx] = _make_ds_entry(doc.doc_id, norm_id, cur_title, body)
                        return
            seen_keys.add(key)
            entries.append(_make_ds_entry(doc.doc_id, norm_id, cur_title, body))

        for ln in lines:
            stripped = ln.strip()
            if not stripped:
                continue
            m = _SCHEDULE_HEADING_RE.match(stripped)
            if m:
                _flush()
                cur_id = m.group(1)
                cur_title = (m.group(2) or "").strip()
                cur_buf = []
            elif cur_id:
                cur_buf.append(stripped)
        _flush()
    return entries


def _make_ds_entry(doc_id: str, sched_id: str, title: str, body: str) -> DisclosureScheduleEntry:
    combined = f"{title}\n{body}"
    is_exc = bool(re.search(
        r"\b(?:except|exception|carve[- ]?out|excluded|does\s+not\s+include|not\s+transfer|"
        r"threatened|pending|disputed|litigation|claim|consent\s+required|non[- ]?compliance)\b",
        combined,
        re.IGNORECASE,
    ))
    return DisclosureScheduleEntry(
        schedule_id=sched_id,
        title=title[:180],
        doc_id=doc_id,
        entities=_extract_entities(combined, limit=8),
        contract_or_docket_ids=_extract_contract_or_docket_ids(combined, limit=6),
        dollar_amounts=_extract_dollars(combined, limit=6),
        is_carveout_or_exception=is_exc,
        excerpt=body[:480],
        char_count=len(body),
    )


def section_chunk_document(
    text: str,
    *,
    max_chars: int = 8000,
    max_chunks: int = 12,
) -> List[Tuple[str, str]]:
    """Split a long transaction doc on section/article headings without truncating JSON calls."""
    if not text:
        return []
    lines = text.splitlines()
    chunks: List[Tuple[str, str]] = []
    cur_label = "Preamble"
    cur_lines: List[str] = []
    cur_len = 0

    for ln in lines:
        if _SECTION_HEADING_RE.match(ln) and cur_len > max_chars // 2:
            chunks.append((cur_label, "\n".join(cur_lines)))
            if len(chunks) >= max_chunks:
                return chunks
            cur_label = ln.strip()[:80]
            cur_lines = [ln]
            cur_len = len(ln) + 1
            continue
        if cur_len + len(ln) + 1 > max_chars and cur_lines:
            chunks.append((cur_label, "\n".join(cur_lines)))
            if len(chunks) >= max_chunks:
                return chunks
            cur_lines = [ln]
            cur_len = len(ln) + 1
        else:
            cur_lines.append(ln)
            cur_len += len(ln) + 1
    if cur_lines and len(chunks) < max_chunks:
        chunks.append((cur_label, "\n".join(cur_lines)))
    return chunks


def select_breadcrumb_docs(docs: Sequence[DocRecord]) -> List[DocRecord]:
    """Select 100% of `.eml`, 100% of `.pptx`, and 100% of Board/Committee Minutes."""
    selected: List[DocRecord] = []
    seen: Set[str] = set()
    for d in docs:
        ext = d.ext.lower()
        low = d.doc_id.lower().replace("\\", "/")
        fname = low.rsplit("/", 1)[-1]
        is_eml = ext in (".eml", ".msg")
        is_pptx = ext in (".pptx", ".ppt")
        is_minutes = (
            "/1.2 " in f"/{low}"
            or low.startswith("1.2 ")
            or "minutes" in fname
            or "committee" in fname
        )
        if (is_eml or is_pptx or is_minutes) and d.doc_id not in seen:
            seen.add(d.doc_id)
            selected.append(d)
    selected.sort(key=lambda x: x.doc_id)
    return selected


# ---------- Phase 1 Runner ----------


_SPINE_SYSTEM_PROMPT = """You extract governing M&A transaction definitions from a chunk of a core deal document.
Respond with ONLY ONE valid JSON object:
{
  "indebtedness_net_debt": "concise definition/inclusions/exclusions or empty string",
  "transaction_expenses": "concise definition/inclusions or empty string",
  "net_working_capital": "concise target/peg/methodology/exclusions or empty string",
  "caps_escrow_survival_rw": "indemnity caps, baskets, escrow, holdback, survival, R&W terms or empty string",
  "closing_conditions": "material closing conditions / consents / regulatory approvals or empty string",
  "key_thresholds": ["exact dollar/percent thresholds or dates"],
  "material_definitions": {"Term": "concise definition"}
}
Copy exact figures and section references. Leave fields empty if not in this chunk."""

_BREADCRUMB_SYSTEM_PROMPT = """You are an M&A due diligence analyst reading emails, presentations, and board/committee minutes to extract EVERY narrative breadcrumb lead.
Respond with ONLY ONE valid JSON object:
{
  "leads": [
    {
      "matter_slug": "short-kebab-case-entity-or-matter-slug",
      "domain": "Financial/Valuation | Debt/Financing | Contractual/Commercial | IP/Content/Technology | Employment/Labor | Regulatory/Government | Privacy/Cyber/Sanctions | Tax | Real Estate/Environmental | Litigation/Claims | Insurance | Corporate/Governance | Capitalization/Equity",
      "entities": ["exact entity/counterparty names"],
      "referenced_docs_or_sections": ["referenced contracts, schedules, dockets, emails, decks"],
      "dollar_figures": ["exact $ amounts mentioned"],
      "summary": "1-2 sentence concrete lead explaining the risk, anomaly, dispute, or open item",
      "source_doc_id": "exact doc_id from input",
      "verbatim_quote": "short exact verbatim quote copied from that doc"
    }
  ]
}
Return {"leads": []} if the batch contains only purely routine administrative scheduling with zero diligence signal."""


def _merge_spine_fields(dst: str, src: str, max_len: int = 900) -> str:
    s = (src or "").strip()
    if not s:
        return dst
    if not dst:
        return s[:max_len]
    if s.lower() in dst.lower():
        return dst
    combined = f"{dst} | {s}"
    return combined[:max_len]


def run_phase1_spine_and_breadcrumbs(
    docs: Sequence[DocRecord],
    aux_lm: LMCallable,
    *,
    config: Optional[MatterDossierConfig] = None,
    output_dir: Optional[Path] = None,
) -> Phase1Result:
    """Phase 1: Build Deal Spine + Disclosure Schedule Index + 100% Breadcrumb Ledger."""
    t0 = time.perf_counter()
    cfg = config or MatterDossierConfig.from_env()
    docs_by_id = {d.doc_id: d for d in docs}

    # 1A. Deterministic spine locator + Disclosure Schedule index
    core_docs = locate_deal_spine_docs(docs)
    ds_index = build_disclosure_schedule_index(docs)
    spine = DealSpine(
        core_doc_ids=[d.doc_id for d in core_docs],
        disclosure_schedule_index=ds_index,
    )

    # 1B. Section-chunk core transaction docs (preferring agreements/LOI/bridges over full DS raw text)
    stopped_budget = False
    chunk_queue: List[Tuple[str, str, str]] = []
    for d in core_docs:
        if len(chunk_queue) >= cfg.max_spine_chunks:
            break
        if re.search(r"disclosure[-_ ]schedule", d.doc_id, re.IGNORECASE) and ds_index:
            # Deterministic index already captured headings; sample only intro + carve-out summary
            sample = "\n".join(
                f"{e.schedule_id} | {e.title} | {', '.join(e.dollar_amounts[:3])} | {e.excerpt[:200]}"
                for e in ds_index[:25]
            )
            if sample:
                chunk_queue.append((d.doc_id, "Disclosure Schedule Summary", sample[: cfg.spine_chunk_chars]))
            continue
        remaining = cfg.max_spine_chunks - len(chunk_queue)
        for label, txt in section_chunk_document(
            d.text, max_chars=cfg.spine_chunk_chars, max_chunks=min(6, remaining)
        ):
            chunk_queue.append((d.doc_id, label, txt))

    for doc_id, label, txt in chunk_queue:
        if stopped_budget:
            break
        spine.chunks_processed += 1
        msgs: List[Message] = [
            {"role": "system", "content": _SPINE_SYSTEM_PROMPT},
            {"role": "user", "content": f"DOC_ID: {doc_id}\nSECTION: {label}\n\n{txt}"},
        ]
        raw, bud, _ = _safe_lm_call(aux_lm, msgs)
        if bud:
            stopped_budget = True
            break
        parsed = _extract_json_obj(raw)
        if not isinstance(parsed, dict):
            continue
        spine.chunks_parsed += 1
        spine.indebtedness_net_debt = _merge_spine_fields(
            spine.indebtedness_net_debt, str(parsed.get("indebtedness_net_debt") or "")
        )
        spine.transaction_expenses = _merge_spine_fields(
            spine.transaction_expenses, str(parsed.get("transaction_expenses") or "")
        )
        spine.net_working_capital = _merge_spine_fields(
            spine.net_working_capital, str(parsed.get("net_working_capital") or "")
        )
        spine.caps_escrow_survival_rw = _merge_spine_fields(
            spine.caps_escrow_survival_rw, str(parsed.get("caps_escrow_survival_rw") or "")
        )
        spine.closing_conditions = _merge_spine_fields(
            spine.closing_conditions, str(parsed.get("closing_conditions") or "")
        )
        for th in parsed.get("key_thresholds") or []:
            ts = str(th or "").strip()
            if ts and ts not in spine.key_thresholds and len(spine.key_thresholds) < 25:
                spine.key_thresholds.append(ts)
        mdefs = parsed.get("material_definitions")
        if isinstance(mdefs, dict):
            for k, v in mdefs.items():
                ks, vs = str(k or "").strip(), str(v or "").strip()
                if ks and vs and ks not in spine.material_definitions and len(spine.material_definitions) < 30:
                    spine.material_definitions[ks] = vs[:300]

    # 1C. 100% Narrative Breadcrumb Exhaustion (.eml + .pptx + Board/Committee Minutes)
    breadcrumb_docs = select_breadcrumb_docs(docs)
    batches: List[List[DocRecord]] = [
        breadcrumb_docs[i : i + cfg.breadcrumb_batch_size]
        for i in range(0, len(breadcrumb_docs), cfg.breadcrumb_batch_size)
    ]

    def _run_bc_batch(batch: List[DocRecord]) -> Tuple[List[BreadcrumbLead], bool, bool]:
        blocks: List[str] = []
        for d in batch:
            snippet = _smart_window(d.text, max_chars=cfg.breadcrumb_doc_chars)
            blocks.append(f"=== DOC_ID: {d.doc_id} ===\n{snippet}")
        msgs: List[Message] = [
            {"role": "system", "content": _BREADCRUMB_SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(blocks)},
        ]
        raw, bud, _ = _safe_lm_call(aux_lm, msgs)
        if bud:
            return [], False, True
        parsed = _extract_json_array_or_obj(raw)
        raw_leads = (
            parsed.get("leads") if isinstance(parsed, dict) else parsed
        )
        if not isinstance(raw_leads, list):
            return [], isinstance(parsed, dict), False

        valid_ids = {d.doc_id for d in batch}
        out: List[BreadcrumbLead] = []
        for item in raw_leads:
            if not isinstance(item, dict):
                continue
            src_id = str(item.get("source_doc_id") or "").strip()
            if src_id not in valid_ids:
                resolved = _normalize_doc_list([src_id], {d.doc_id: d for d in batch})
                src_id = resolved[0] if resolved else batch[0].doc_id
            quote = str(item.get("verbatim_quote") or "").strip()
            q_ok = bool(quote and verify_quote_in_text(quote, docs_by_id[src_id].text))
            summary = str(item.get("summary") or "").strip()
            if not summary and not quote:
                continue
            slug = _slugify(str(item.get("matter_slug") or summary[:48]))
            out.append(
                BreadcrumbLead(
                    lead_id="",
                    matter_slug=slug,
                    domain=str(item.get("domain") or get_domain_for_path(src_id)).strip(),
                    entities=[str(x).strip() for x in (item.get("entities") or []) if str(x).strip()][:10],
                    referenced_docs_or_sections=[
                        str(x).strip() for x in (item.get("referenced_docs_or_sections") or []) if str(x).strip()
                    ][:10],
                    dollar_figures=[str(x).strip() for x in (item.get("dollar_figures") or []) if str(x).strip()][:8],
                    summary=summary[:500],
                    source_doc_id=src_id,
                    verbatim_quote=quote[:400],
                    quote_verified=q_ok,
                )
            )
        return out, True, False

    all_leads: List[BreadcrumbLead] = []
    attempted = 0
    parsed_ok = 0
    workers = 1 if isinstance(aux_lm, ScriptedLM) else max(1, min(cfg.max_workers, len(batches) or 1))

    if batches and not stopped_budget:
        if workers <= 1 or len(batches) <= 1:
            for b in batches:
                attempted += 1
                leads, ok, bud = _run_bc_batch(b)
                if ok:
                    parsed_ok += 1
                all_leads.extend(leads)
                if bud:
                    stopped_budget = True
                    break
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [pool.submit(_run_bc_batch, b) for b in batches]
                for fut in as_completed(futs):
                    attempted += 1
                    leads, ok, bud = fut.result()
                    if ok:
                        parsed_ok += 1
                    all_leads.extend(leads)
                    if bud:
                        stopped_budget = True

    all_leads.sort(key=lambda l: (l.source_doc_id, l.matter_slug))
    for i, lead in enumerate(all_leads, start=1):
        lead.lead_id = f"BC-{i:04d}"

    res = Phase1Result(
        spine=spine,
        breadcrumb_doc_ids=[d.doc_id for d in breadcrumb_docs],
        breadcrumb_leads=all_leads,
        batches_attempted=attempted,
        batches_parsed=parsed_ok,
        stopped_on_budget=stopped_budget,
        duration_ms=(time.perf_counter() - t0) * 1000.0,
    )
    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / PHASE1_FILE).write_text(json.dumps(res.to_dict(), indent=2), encoding="utf-8")
    return res


def _smart_window(text: str, *, max_chars: int = 3200) -> str:
    """Keep document header + highest-signal trigger/dollar paragraphs within `max_chars`."""
    if len(text) <= max_chars:
        return text
    header = text[: min(900, max_chars // 3)]
    rest = text[len(header) :]
    paras = [p.strip() for p in re.split(r"\n{1,2}", rest) if p.strip()]
    scored: List[Tuple[float, int, str]] = []
    for idx, p in enumerate(paras):
        hits = len(_HIGH_SIGNAL_CLAUSE_RE.findall(p))
        dollars = len(_DOLLAR_RE.findall(p))
        if hits == 0 and dollars == 0 and len(p) > 400:
            continue
        score = hits * 3.0 + dollars * 1.5
        if score > 0:
            scored.append((score, idx, p))
    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen: List[Tuple[int, str]] = []
    used = len(header) + 8
    for _, idx, p in scored:
        clipped = p[:900]
        if used + len(clipped) + 2 > max_chars:
            continue
        chosen.append((idx, clipped))
        used += len(clipped) + 2
        if used >= max_chars - 120:
            break
    chosen.sort(key=lambda x: x[0])
    if not chosen:
        return text[:max_chars]
    return header + "\n...\n" + "\n".join(p for _, p in chosen)


# ---------- Phase 2 Helpers: $0 Subfolder Structural Diff & XLSX Profiler ----------


def _normalize_stem_key(doc_id: str) -> str:
    fname = doc_id.rsplit("/", 1)[-1]
    stem = fname.rsplit(".", 1)[0].lower()
    cleaned = _DATE_STEM_RE.sub("", stem)
    cleaned = re.sub(r"[-_ ]+", "-", cleaned).strip("-")
    tokens = [t for t in cleaned.split("-") if t and len(t) > 1]
    return "-".join(tokens[:4]) if tokens else stem[:24]


def _extract_doc_headings(text: str, *, limit: int = 8) -> List[str]:
    out: List[str] = []
    for ln in (text or "").splitlines()[:120]:
        s = ln.strip()
        if not s or len(s) > 110:
            continue
        if (
            s.startswith("[Slide ")
            or _SECTION_HEADING_RE.match(s)
            or _SCHEDULE_HEADING_RE.match(s)
            or (len(s) <= 80 and s.isupper() and any(ch.isalpha() for ch in s))
        ):
            out.append(s)
            if len(out) >= limit:
                break
    return out


def _detect_openpyxl() -> Any:
    try:
        import openpyxl  # type: ignore
        return openpyxl
    except Exception:
        return None


def _check_simple_sum_mismatch(formula: str, cached_val: Any, getter: Callable[[int, int], Any], col_num_fn: Callable[[str], int]) -> Optional[str]:
    m = _SUM_FORMULA_RE.match((formula or "").strip())
    if not m or not isinstance(cached_val, (int, float)):
        return None
    c1, r1, c2, r2 = col_num_fn(m.group(1).upper()), int(m.group(2)), col_num_fn(m.group(3).upper()), int(m.group(4))
    if r2 < r1 or c2 < c1 or (r2 - r1 + 1) * (c2 - c1 + 1) > 1000:
        return None
    total = 0.0
    numeric_found = 0
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            v = getter(r, c)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                total += float(v)
                numeric_found += 1
    if numeric_found == 0:
        return None
    if abs(total - float(cached_val)) > max(1.0, abs(total) * 0.005):
        return f"formula={formula} computed={total:,.2f} cached={float(cached_val):,.2f}"
    return None


def profile_workbook_doc(
    doc: DocRecord,
    *,
    documents_dir: Optional[Path] = None,
    use_disk_xlsx: bool = True,
    max_chars: int = 3800,
) -> WorkbookProfile:
    """Compact `$0` structural profiler for `.xlsx`/`.csv` workbooks.

    Preference order:
      1. `openpyxl` in `read_only=True` mode (if installed & file exists on disk)
      2. Pure-stdlib `tools.xlsx_tools.parse_workbook` (inspects formulas + cached values!)
      3. `DocRecord.sheets` metadata (if populated)
      4. `DocRecord.text` (`[Sheet: ... | R...]` rendering from SQLite BM25 index)
    """
    disk_path = (documents_dir / doc.rel_path) if (documents_dir is not None and doc.rel_path) else None
    if use_disk_xlsx and disk_path is not None and disk_path.is_file() and doc.ext.lower() == ".xlsx":
        oxl = _detect_openpyxl()
        if oxl is not None:
            prof = _profile_with_openpyxl(doc, disk_path, oxl, max_chars=max_chars)
            if prof is not None:
                return prof
        prof = _profile_with_stdlib_xlsx(doc, disk_path, max_chars=max_chars)
        if prof is not None:
            return prof

    if doc.sheets:
        return _profile_from_doc_sheets(doc, max_chars=max_chars)
    return _profile_from_doc_text(doc, max_chars=max_chars)


def _profile_with_openpyxl(doc: DocRecord, path: Path, oxl: Any, *, max_chars: int) -> Optional[WorkbookProfile]:
    try:
        wb_val = oxl.load_workbook(str(path), read_only=True, data_only=True)
        wb_frm = oxl.load_workbook(str(path), read_only=True, data_only=False)
    except Exception:
        return None
    try:
        sheets_meta: List[Dict[str, Any]] = []
        summary_rows: List[str] = []
        notes: List[str] = []
        anomalies: List[Dict[str, Any]] = []
        formula_count = 0
        all_dollars: List[Tuple[float, str]] = []
        for sname in wb_val.sheetnames[:15]:
            ws_v = wb_val[sname]
            ws_f = wb_frm[sname]
            rows_v = list(ws_v.iter_rows(max_row=250, values_only=True))
            rows_f = list(ws_f.iter_rows(max_row=250, values_only=True))
            headers = [str(c).strip()[:40] for c in (rows_v[0] if rows_v else ()) if c is not None][:12]
            sheets_meta.append({
                "name": sname,
                "rows": ws_v.max_row or len(rows_v),
                "cols": ws_v.max_column or len(headers),
                "headers": headers,
            })
            for r_idx, rv in enumerate(rows_v, start=1):
                rf = rows_f[r_idx - 1] if r_idx - 1 < len(rows_f) else ()
                joined = " | ".join(str(x).strip() for x in rv if x is not None and str(x).strip())
                if not joined:
                    continue
                for c_idx, fv in enumerate(rf):
                    if isinstance(fv, str) and fv.startswith("="):
                        formula_count += 1
                        cv = rv[c_idx] if c_idx < len(rv) else None
                        if isinstance(cv, str) and any(tok in cv for tok in _EXCEL_ERROR_TOKENS):
                            anomalies.append({"sheet": sname, "row": r_idx, "col": c_idx + 1, "issue": cv, "formula": fv[:80]})
                for m in _DOLLAR_RE.finditer(joined):
                    dv = _parse_dollar_match(m)
                    if dv is not None and abs(dv) >= 1_000:
                        all_dollars.append((abs(dv), m.group(0).strip()))
                if _SUMMARY_ROW_RE.search(joined) and len(summary_rows) < 18:
                    summary_rows.append(f"[{sname} R{r_idx}] {joined[:220]}")
                elif len(joined) > 85 and re.search(r"[a-z]{4,}\s+[a-z]{4,}", joined, re.I) and len(notes) < 8:
                    notes.append(f"[{sname} R{r_idx}] {joined[:220]}")
        all_dollars.sort(key=lambda x: x[0], reverse=True)
        largest = list(dict.fromkeys(d for _, d in all_dollars))[:6]
        prof = WorkbookProfile(
            doc_id=doc.doc_id,
            orig_chars=len(doc.text),
            sheet_count=len(wb_val.sheetnames),
            sheets=sheets_meta,
            summary_rows=summary_rows,
            notes=notes,
            formula_count=formula_count,
            formula_anomalies=anomalies[:8],
            largest_dollars=largest,
            profile_source="openpyxl",
        )
        prof.digest_text = _render_workbook_profile(prof, max_chars=max_chars)
        return prof
    finally:
        try:
            wb_val.close()
            wb_frm.close()
        except Exception:
            pass


def _profile_with_stdlib_xlsx(doc: DocRecord, path: Path, *, max_chars: int) -> Optional[WorkbookProfile]:
    try:
        from tools.xlsx_tools import _col_name, _col_num, parse_workbook

        parsed_sheets = parse_workbook(path)
    except Exception:
        return None

    sheets_meta: List[Dict[str, Any]] = []
    summary_rows: List[str] = []
    notes: List[str] = []
    anomalies: List[Dict[str, Any]] = []
    formula_count = 0
    all_dollars: List[Tuple[float, str]] = []

    for s in parsed_sheets[:20]:
        hr = s.detect_header_row()
        hdrs = s.headers(hr)
        header_list = [hdrs[c][:40] for c in sorted(hdrs)][:12]
        sheets_meta.append({
            "name": s.name,
            "rows": s.maxr,
            "cols": s.maxc,
            "headers": header_list,
            "formulas": len(s.formulas),
        })
        formula_count += len(s.formulas)

        # Check formula errors + SUM vs cached value mismatches
        for (r, c), formula in s.formulas.items():
            val = s.get(r, c)
            coord = f"{_col_name(c)}{r}"
            if isinstance(val, str) and any(tok in val for tok in _EXCEL_ERROR_TOKENS):
                anomalies.append({
                    "sheet": s.name, "cell": coord, "issue": f"error={val}", "formula": formula[:80],
                })
            elif val is None:
                if len(anomalies) < 12:
                    anomalies.append({
                        "sheet": s.name, "cell": coord, "issue": "missing_cached_value", "formula": formula[:80],
                    })
            else:
                mm = _check_simple_sum_mismatch(formula, val, s.get, _col_num)
                if mm:
                    anomalies.append({"sheet": s.name, "cell": coord, "issue": mm, "formula": formula[:80]})

        # Collect summary / reconciliation / reserve / note rows
        row_nums = sorted({r for r, _ in s.cells})
        row_limit = min(len(row_nums), 300)
        tail_rows = set(row_nums[-12:]) if len(row_nums) > row_limit else set()
        scan_rows = sorted(set(row_nums[:row_limit]) | tail_rows)
        for r in scan_rows:
            vals = []
            for c in range(1, min(s.maxc, 16) + 1):
                v = s.get(r, c)
                if v is None or str(v).strip() == "":
                    continue
                vals.append(f"{v:,.2f}" if isinstance(v, float) else str(v).strip())
            if not vals:
                continue
            joined = " | ".join(vals)
            for m in _DOLLAR_RE.finditer(joined):
                dv = _parse_dollar_match(m)
                if dv is not None and abs(dv) >= 1_000:
                    all_dollars.append((abs(dv), m.group(0).strip()))
            if any(tok in joined for tok in _EXCEL_ERROR_TOKENS) and len(anomalies) < 12:
                anomalies.append({"sheet": s.name, "cell": f"R{r}", "issue": "cell_error_token", "formula": joined[:80]})
            if _SUMMARY_ROW_RE.search(joined) and len(summary_rows) < 18:
                summary_rows.append(f"[{s.name} R{r}] {joined[:220]}")
            elif (
                len(joined) >= 70
                and re.search(r"[a-z]{4,}\s+[a-z]{4,}", joined, re.I)
                and len(notes) < 8
            ):
                notes.append(f"[{s.name} R{r}] {joined[:220]}")

    all_dollars.sort(key=lambda x: x[0], reverse=True)
    largest = list(dict.fromkeys(d for _, d in all_dollars))[:6]
    prof = WorkbookProfile(
        doc_id=doc.doc_id,
        orig_chars=len(doc.text),
        sheet_count=len(parsed_sheets),
        sheets=sheets_meta,
        summary_rows=summary_rows,
        notes=notes,
        formula_count=formula_count,
        formula_anomalies=anomalies[:10],
        largest_dollars=largest,
        profile_source="stdlib_xlsx",
    )
    prof.digest_text = _render_workbook_profile(prof, max_chars=max_chars)
    return prof


def _profile_from_doc_sheets(doc: DocRecord, *, max_chars: int) -> WorkbookProfile:
    sheets_meta: List[Dict[str, Any]] = []
    summary_rows: List[str] = []
    notes: List[str] = []
    for sh in (doc.sheets or [])[:20]:
        sname = str(sh.get("name") or "Sheet")
        rows = sh.get("rows") or []
        headers = [str(h) for h in (sh.get("headers") or [])][:12]
        sheets_meta.append({"name": sname, "rows": len(rows), "cols": len(headers), "headers": headers})
        for r_idx, row in enumerate(rows[:200], start=1):
            joined = " | ".join(str(x) for x in (row if isinstance(row, (list, tuple)) else [row]))
            if _SUMMARY_ROW_RE.search(joined) and len(summary_rows) < 18:
                summary_rows.append(f"[{sname} R{r_idx}] {joined[:220]}")
    prof = WorkbookProfile(
        doc_id=doc.doc_id,
        orig_chars=len(doc.text),
        sheet_count=len(doc.sheets or []),
        sheets=sheets_meta,
        summary_rows=summary_rows,
        notes=notes,
        largest_dollars=_extract_dollars(doc.text, limit=6),
        profile_source="sheets",
    )
    prof.digest_text = _render_workbook_profile(prof, max_chars=max_chars)
    return prof


def _profile_from_doc_text(doc: DocRecord, *, max_chars: int) -> WorkbookProfile:
    """Fallback profiler parsing `[Sheet: <name> | R<row>] ...` text from SQLite."""
    sheet_rows: Dict[str, List[Tuple[int, str]]] = defaultdict(list)
    untagged: List[str] = []
    lines = doc.lines if doc.lines else (doc.text.splitlines() if doc.text else [])
    for ln in lines:
        m = _SHEET_LINE_RE.match(ln)
        if m:
            sheet_rows[m.group(1).strip()].append((int(m.group(2)), m.group(3).strip()))
        elif ln.strip():
            untagged.append(ln.strip())

    sheets_meta: List[Dict[str, Any]] = []
    summary_rows: List[str] = []
    notes: List[str] = []
    anomalies: List[Dict[str, Any]] = []

    if sheet_rows:
        for sname, rlist in list(sheet_rows.items())[:20]:
            max_r = max(r for r, _ in rlist)
            first_row = rlist[0][1]
            hdrs = [p.strip()[:40] for p in first_row.split("|") if p.strip()][:12]
            sheets_meta.append({"name": sname, "rows": max_r, "cols": len(hdrs), "headers": hdrs})
            for r_num, content in rlist:
                if any(tok in content for tok in _EXCEL_ERROR_TOKENS) and len(anomalies) < 8:
                    anomalies.append({"sheet": sname, "cell": f"R{r_num}", "issue": "error_token", "formula": content[:80]})
                if _SUMMARY_ROW_RE.search(content) and len(summary_rows) < 18:
                    summary_rows.append(f"[{sname} R{r_num}] {content[:220]}")
                elif len(content) >= 80 and re.search(r"[a-z]{4,}\s+[a-z]{4,}", content, re.I) and len(notes) < 8:
                    notes.append(f"[{sname} R{r_num}] {content[:220]}")
    else:
        sheets_meta.append({"name": "text", "rows": len(untagged), "cols": 0, "headers": []})
        for idx, content in enumerate(untagged, start=1):
            if _SUMMARY_ROW_RE.search(content) and len(summary_rows) < 18:
                summary_rows.append(f"[R{idx}] {content[:220]}")

    prof = WorkbookProfile(
        doc_id=doc.doc_id,
        orig_chars=len(doc.text),
        sheet_count=len(sheets_meta),
        sheets=sheets_meta,
        summary_rows=summary_rows,
        notes=notes,
        formula_anomalies=anomalies,
        largest_dollars=_extract_dollars(doc.text, limit=6),
        profile_source="text",
    )
    prof.digest_text = _render_workbook_profile(prof, max_chars=max_chars)
    return prof


def _render_workbook_profile(prof: WorkbookProfile, *, max_chars: int = 3800) -> str:
    fname = prof.doc_id.rsplit("/", 1)[-1]
    parts = [
        f"XLSX {fname} ({prof.orig_chars:,} chars, {prof.sheet_count} sheets, "
        f"formulas={prof.formula_count}, src={prof.profile_source})"
    ]
    for sh in prof.sheets[:10]:
        hdr_s = ", ".join(sh.get("headers") or [])
        parts.append(f"  - Sheet '{sh['name']}' ({sh['rows']}x{sh['cols']}): [{hdr_s}]")
    if prof.largest_dollars:
        parts.append("  Largest $: " + ", ".join(prof.largest_dollars))
    if prof.formula_anomalies:
        parts.append("  Formula/Value Anomalies:")
        for a in prof.formula_anomalies[:6]:
            parts.append(f"    ! {a.get('sheet')} {a.get('cell', '')}: {a.get('issue')} ({a.get('formula', '')})")
    if prof.summary_rows:
        parts.append("  Summary/Recon/Reserve Rows:")
        for sr in prof.summary_rows[:12]:
            parts.append(f"    * {sr}")
    if prof.notes:
        parts.append("  Notes:")
        for nt in prof.notes[:5]:
            parts.append(f"    ~ {nt}")
    txt = "\n".join(parts)
    return txt[:max_chars]


def _build_text_sibling_clusters(docs: Sequence[DocRecord]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Cluster sibling text docs by stem prefix + shared-boilerplate overlap, factoring out boilerplate."""
    if not docs:
        return [], []
    # 1. Pre-tokenize normalized lines per doc once
    doc_lines_map: Dict[str, List[str]] = {}
    doc_norm_sets: Dict[str, Set[str]] = {}
    for d in docs:
        kept: List[str] = []
        norm_set: Set[str] = set()
        for raw in (d.lines if d.lines else d.text.splitlines())[:180]:
            s = raw.strip()
            if len(s) < 12 or _BOILERPLATE_SKIP_LINE_RE.match(s):
                continue
            kept.append(s)
            norm = re.sub(r"\s+", " ", s.lower())
            if len(norm) >= 24:
                norm_set.add(norm)
        doc_lines_map[d.doc_id] = kept
        doc_norm_sets[d.doc_id] = norm_set

    # 2. Group siblings by normalized stem prefix (2-token prefix if shared, else full stem)
    prefix_counts: Counter[str] = Counter()
    full_stems: Dict[str, str] = {}
    prefixes: Dict[str, str] = {}
    for d in docs:
        st = _normalize_stem_key(d.doc_id)
        full_stems[d.doc_id] = st
        toks = [t for t in st.split("-") if t]
        pref = "-".join(toks[:2]) if len(toks) >= 2 else st
        prefixes[d.doc_id] = pref
        prefix_counts[pref] += 1

    # Union docs sharing stem prefix OR >= 2 shared long boilerplate lines
    doc_list = list(docs)
    uf = _UnionFind(len(doc_list))
    group_owner: Dict[str, int] = {}
    line_owner: Dict[str, List[int]] = defaultdict(list)
    for i, d in enumerate(doc_list):
        key = prefixes[d.doc_id] if prefix_counts[prefixes[d.doc_id]] >= 2 else full_stems[d.doc_id]
        if key in group_owner:
            uf.union(i, group_owner[key])
        else:
            group_owner[key] = i
        for norm in list(doc_norm_sets[d.doc_id])[:40]:
            line_owner[norm].append(i)

    # Merge pairs sharing >= 2 identical normalized boilerplate lines (capped for speed)
    pair_hits: Counter[Tuple[int, int]] = Counter()
    for idxs in line_owner.values():
        if 2 <= len(idxs) <= 12:
            for a_i in range(len(idxs)):
                for b_i in range(a_i + 1, len(idxs)):
                    pair_hits[(idxs[a_i], idxs[b_i])] += 1
    for (a, b), cnt in pair_hits.items():
        if cnt >= 2:
            uf.union(a, b)

    raw_groups: Dict[int, List[DocRecord]] = defaultdict(list)
    for i, d in enumerate(doc_list):
        raw_groups[uf.find(i)].append(d)

    groups: Dict[str, List[DocRecord]] = {}
    for members in raw_groups.values():
        members.sort(key=lambda x: x.doc_id)
        stem = prefixes[members[0].doc_id] if len(members) >= 2 else full_stems[members[0].doc_id]
        while stem in groups:
            stem = f"{stem}-grp"
        groups[stem] = members

    clusters_out: List[Dict[str, Any]] = []
    outliers: List[str] = []

    lengths = [len(d.text) for d in docs]
    avg_len = (sum(lengths) / len(lengths)) if lengths else 0.0

    for stem, members in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        members.sort(key=lambda x: x.doc_id)
        # Count normalized lines across members to factor out shared boilerplate
        line_doc_freq: Counter[str] = Counter()
        for d in members:
            seen_ln: Set[str] = set()
            for s in doc_lines_map[d.doc_id]:
                norm = re.sub(r"\s+", " ", s.lower())
                if norm not in seen_ln:
                    seen_ln.add(norm)
                    line_doc_freq[norm] += 1

        shared_threshold = 2 if len(members) >= 2 else 999
        shared_norms = {n for n, cnt in line_doc_freq.items() if cnt >= shared_threshold}
        shared_sample: List[str] = []
        if shared_norms:
            for s in doc_lines_map[members[0].doc_id]:
                if re.sub(r"\s+", " ", s.lower()) in shared_norms:
                    shared_sample.append(s[:120])
                    if len(shared_sample) >= 5:
                        break

        member_diffs: List[Dict[str, Any]] = []
        for d in members:
            unique_signal: List[str] = []
            for s in doc_lines_map[d.doc_id]:
                norm = re.sub(r"\s+", " ", s.lower())
                if norm in shared_norms:
                    continue
                if _HIGH_SIGNAL_CLAUSE_RE.search(s) or _DOLLAR_RE.search(s):
                    unique_signal.append(s[:220])
                    if len(unique_signal) >= 4:
                        break
            if not unique_signal:
                for s in doc_lines_map[d.doc_id]:
                    norm = re.sub(r"\s+", " ", s.lower())
                    if norm not in shared_norms:
                        unique_signal.append(s[:180])
                        if len(unique_signal) >= 2:
                            break
            dollars = _extract_dollars(d.text, limit=4)
            pcts = _extract_percents(d.text, limit=3)
            ids = _extract_contract_or_docket_ids(d.text, limit=3)
            is_outlier = (
                len(members) == 1
                or (avg_len > 0 and len(d.text) >= max(avg_len * 2.2, 6000))
                or any(_HIGH_SIGNAL_CLAUSE_RE.search(u) for u in unique_signal)
            )
            if is_outlier and (dollars or ids or _HIGH_SIGNAL_CLAUSE_RE.search(" ".join(unique_signal))):
                outliers.append(d.doc_id)
            member_diffs.append({
                "doc_id": d.doc_id,
                "chars": len(d.text),
                "headings": _extract_doc_headings(d.text, limit=4),
                "dollars": dollars,
                "percents": pcts,
                "ids": ids,
                "unique_clauses": unique_signal,
            })

        clusters_out.append({
            "stem": stem,
            "doc_count": len(members),
            "shared_boilerplate_lines_removed": len(shared_norms),
            "shared_headings_sample": shared_sample,
            "docs": member_diffs,
        })

    return clusters_out, list(dict.fromkeys(outliers))[:15]


def _render_subfolder_digest_text(
    subfolder: str,
    domain: str,
    ext_counts: Dict[str, int],
    orig_chars: int,
    sibling_clusters: List[Dict[str, Any]],
    wb_profiles: List[WorkbookProfile],
    outliers: List[str],
    top_dollars: List[str],
    ids: List[str],
    *,
    max_chars: int,
) -> str:
    lines = [
        f"SUBFOLDER: {subfolder} | Domain: {domain}",
        f"Docs: {sum(ext_counts.values())} ({', '.join(f'{k}:{v}' for k, v in sorted(ext_counts.items()))}) | Orig chars: {orig_chars:,}",
    ]
    if top_dollars:
        lines.append("Largest $: " + ", ".join(top_dollars[:10]))
    if ids:
        lines.append("Contract/Docket IDs: " + ", ".join(ids[:12]))
    if outliers:
        lines.append("Outlier Docs: " + ", ".join(o.rsplit("/", 1)[-1] for o in outliers[:8]))

    # Workbook profiles (prioritize ones with anomalies or summary rows)
    ranked_wbs = sorted(
        wb_profiles,
        key=lambda w: (len(w.formula_anomalies) * 5 + len(w.summary_rows), w.orig_chars),
        reverse=True,
    )
    if ranked_wbs:
        lines.append("\n[WORKBOOK STRUCTURAL PROFILES]")
        for wp in ranked_wbs:
            block = wp.digest_text[:1100]
            if sum(len(x) for x in lines) + len(block) > max_chars // 2 + 1500:
                break
            lines.append(block)

    # Text sibling diff clusters (prioritize ones with dollars, IDs, or unique signal clauses)
    ranked_cl = sorted(
        sibling_clusters,
        key=lambda c: (
            sum(len(d["dollars"]) + len(d["ids"]) for d in c["docs"]),
            sum(len(d["unique_clauses"]) for d in c["docs"]),
            c["doc_count"],
        ),
        reverse=True,
    )
    if ranked_cl:
        lines.append("\n[TEXT SIBLING DIFF CLUSTERS]")
        for cl in ranked_cl:
            hdr = (
                f"Cluster '{cl['stem']}' ({cl['doc_count']} docs, "
                f"{cl['shared_boilerplate_lines_removed']} shared lines factored out)"
            )
            if cl["shared_headings_sample"]:
                hdr += " | Shared: " + " / ".join(s[:50] for s in cl["shared_headings_sample"][:2])
            if sum(len(x) for x in lines) + len(hdr) + 120 > max_chars:
                break
            lines.append(hdr)
            for md in cl["docs"][:6]:
                name = md["doc_id"].rsplit("/", 1)[-1]
                bits = [f"  - {name} ({md['chars']:,}ch)"]
                if md["dollars"]:
                    bits.append("$=" + ",".join(md["dollars"][:3]))
                if md["percents"]:
                    bits.append("%=" + ",".join(md["percents"][:2]))
                if md["ids"]:
                    bits.append("ID=" + ",".join(md["ids"][:2]))
                if md["unique_clauses"]:
                    bits.append("DIFF: " + " || ".join(c[:140] for c in md["unique_clauses"][:2]))
                entry = " | ".join(bits)
                if sum(len(x) for x in lines) + len(entry) + 4 > max_chars:
                    break
                lines.append(entry)

    out = "\n".join(lines)
    return out[:max_chars]


def build_subfolder_structural_digests(
    docs: Sequence[DocRecord],
    *,
    documents_dir: Optional[Path] = None,
    config: Optional[MatterDossierConfig] = None,
) -> List[SubfolderStructuralDigest]:
    """$0 Python function: build structural diff + `.xlsx` workbook digests for every 2-level subfolder."""
    cfg = config or MatterDossierConfig.from_env()
    by_sub: Dict[str, List[DocRecord]] = defaultdict(list)
    for d in docs:
        by_sub[get_subfolder_key(d.doc_id)].append(d)

    digests: List[SubfolderStructuralDigest] = []
    for subfolder in sorted(by_sub):
        sub_docs = sorted(by_sub[subfolder], key=lambda x: x.doc_id)
        domain = get_domain_for_path(subfolder)
        ext_counts = dict(Counter(d.ext.lower() for d in sub_docs))
        orig_chars = sum(len(d.text) for d in sub_docs)

        text_docs = [d for d in sub_docs if d.ext.lower() not in (".xlsx", ".xls", ".csv")]
        xlsx_docs = [d for d in sub_docs if d.ext.lower() in (".xlsx", ".xls", ".csv")]

        sibling_clusters, outliers = _build_text_sibling_clusters(text_docs)

        # Profile all xlsx docs up to `max_xlsx_inspect_per_subfolder` (largest/highest-signal first)
        xlsx_ranked = sorted(
            xlsx_docs,
            key=lambda d: (
                1 if _SUMMARY_ROW_RE.search(d.doc_id) else 0,
                1 if d.is_anchor else 0,
                len(d.text),
            ),
            reverse=True,
        )
        wb_profiles: List[WorkbookProfile] = []
        for wd in xlsx_ranked[: cfg.max_xlsx_inspect_per_subfolder]:
            wb_profiles.append(
                profile_workbook_doc(
                    wd,
                    documents_dir=documents_dir,
                    use_disk_xlsx=cfg.use_disk_xlsx,
                    max_chars=cfg.max_xlsx_profile_chars,
                )
            )
        # Ensure remaining xlsx files still get lightweight text-summary entries counted
        if len(xlsx_ranked) > cfg.max_xlsx_inspect_per_subfolder:
            for wd in xlsx_ranked[cfg.max_xlsx_inspect_per_subfolder :]:
                wb_profiles.append(
                    profile_workbook_doc(
                        wd,
                        documents_dir=None,
                        use_disk_xlsx=False,
                        max_chars=600,
                    )
                )

        combined_sample = " ".join(
            [d.doc_id for d in sub_docs]
            + [x for cl in sibling_clusters for md in cl["docs"] for x in md["dollars"] + md["ids"]]
            + [x for wp in wb_profiles for x in wp.largest_dollars]
        )
        top_dollars = _extract_dollars(combined_sample, limit=10)
        ids = _extract_contract_or_docket_ids(combined_sample, limit=12)

        digest_text = _render_subfolder_digest_text(
            subfolder=subfolder,
            domain=domain,
            ext_counts=ext_counts,
            orig_chars=orig_chars,
            sibling_clusters=sibling_clusters,
            wb_profiles=wb_profiles,
            outliers=outliers,
            top_dollars=top_dollars,
            ids=ids,
            max_chars=cfg.max_digest_chars_per_subfolder,
        )
        digests.append(
            SubfolderStructuralDigest(
                subfolder=subfolder,
                domain=domain,
                doc_count=len(sub_docs),
                orig_chars=orig_chars,
                digest_chars=len(digest_text),
                ext_counts=ext_counts,
                sibling_clusters=sibling_clusters,
                workbook_profiles=[w.to_dict() for w in wb_profiles],
                outliers=outliers,
                top_dollars=top_dollars,
                contract_or_docket_ids=ids,
                doc_ids=[d.doc_id for d in sub_docs],
                digest_text=digest_text,
            )
        )
    return digests


# ---------- Phase 2 Canonicalization ----------


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _norm_entity_key(name: str, deal_party_tokens: Set[str]) -> str:
    s = _ENTITY_SUFFIX_RE.sub("", (name or "").lower())
    toks = [t for t in _TOKEN_RE.findall(s) if t not in _STOPWORDS and t not in deal_party_tokens]
    return " ".join(toks[:3]) if toks else ""


def _infer_deal_party_tokens(tickets: Sequence[MatterTicket]) -> Set[str]:
    """Identify ubiquitous target/buyer names so unrelated matters never collapse together.

    Uses a strict >= 70% document frequency threshold across distinct top-level
    domains (>= 4 domains) so a hot cross-folder dispute like `Vistari Studios`
    is never accidentally treated as the target company name.
    """
    distinct_domains = {t.domain_bucket or get_top_folder(t.source_subfolders[0] if t.source_subfolders else "") for t in tickets}
    if len(tickets) < 6 or len(distinct_domains) < 4:
        return set()
    df: Counter[str] = Counter()
    dom_df: Dict[str, Set[str]] = defaultdict(set)
    for t in tickets:
        dom = t.domain_bucket or get_top_folder(t.source_subfolders[0] if t.source_subfolders else "")
        seen: Set[str] = set()
        for e in t.entities:
            for tok in _TOKEN_RE.findall(e.lower()):
                if tok not in _STOPWORDS:
                    seen.add(tok)
        for tok in seen:
            df[tok] += 1
            dom_df[tok].add(dom)
    threshold = max(4, math.ceil(len(tickets) * 0.70))
    return {
        tok for tok, cnt in df.items()
        if cnt >= threshold and len(dom_df[tok]) >= max(4, math.ceil(len(distinct_domains) * 0.70))
    }


def _compute_matter_priority(t: MatterTicket) -> float:
    score = 0.0
    if t.status == "candidate_red_flag":
        score += 10.0
    score += len(set(t.source_subfolders)) * 3.0
    score += min(len(set(t.primary_docs)), 12) * 0.6
    score += len(set(t.breadcrumb_lead_ids)) * 1.5
    score += len(set(t.contract_or_docket_ids)) * 0.8
    if t.preliminary_exposure_usd:
        score += math.log10(max(10.0, abs(t.preliminary_exposure_usd))) * 1.2
    return round(score, 3)


def canonicalize_matter_tickets(
    tickets: Sequence[MatterTicket],
    breadcrumb_leads: Optional[Sequence[BreadcrumbLead]] = None,
    *,
    max_matters: int = 45,
    min_per_domain: int = 1,
) -> List[MatterTicket]:
    """Deterministically merge duplicate matter tickets across subfolders & breadcrumbs.

    Guarantees per-domain quota representation across every active top-level VDR
    domain before filling remaining slots by cross-folder corroboration & exposure.
    """
    if not tickets and not breadcrumb_leads:
        return []
    working = list(tickets)
    deal_party_tokens = _infer_deal_party_tokens(working)

    n = len(working)
    uf = _UnionFind(n)
    slug_owner: Dict[str, int] = {}
    id_owner: Dict[str, int] = {}
    entity_owner: Dict[str, int] = {}

    for i, t in enumerate(working):
        slug = _slugify(t.matter_slug or t.title)
        if slug and slug != "unnamed-matter":
            if slug in slug_owner:
                uf.union(i, slug_owner[slug])
            else:
                slug_owner[slug] = i

        for cid in t.contract_or_docket_ids:
            norm_id = re.sub(r"[^a-z0-9]", "", cid.lower())
            if len(norm_id) >= 6:
                if norm_id in id_owner:
                    uf.union(i, id_owner[norm_id])
                else:
                    id_owner[norm_id] = i

        for ent in t.entities:
            ek = _norm_entity_key(ent, deal_party_tokens)
            # Require either multi-word or >=6 chars to prevent noisy single-word collisions
            if ek and (len(ek) >= 6 or " " in ek):
                if ek in entity_owner:
                    uf.union(i, entity_owner[ek])
                else:
                    entity_owner[ek] = i

    grouped: Dict[int, List[MatterTicket]] = defaultdict(list)
    for i, t in enumerate(working):
        grouped[uf.find(i)].append(t)

    canonical: List[MatterTicket] = []
    for members in grouped.values():
        members.sort(
            key=lambda m: (
                1 if m.status == "candidate_red_flag" else 0,
                m.preliminary_exposure_usd or 0.0,
                len(m.primary_docs),
            ),
            reverse=True,
        )
        lead = members[0]
        all_docs = list(dict.fromkeys(d for m in members for d in m.primary_docs))
        all_subs = list(dict.fromkeys(s for m in members for s in m.source_subfolders))
        all_ents = list(dict.fromkeys(e for m in members for e in m.entities))
        all_ids = list(dict.fromkeys(c for m in members for c in m.contract_or_docket_ids))
        all_bcs = list(dict.fromkeys(b for m in members for b in m.breadcrumb_lead_ids))
        hyps = list(dict.fromkeys(m.hypothesis.strip() for m in members if m.hypothesis.strip()))
        max_exp = max((m.preliminary_exposure_usd for m in members if m.preliminary_exposure_usd is not None), default=None)
        status = (
            "candidate_red_flag"
            if any(m.status == "candidate_red_flag" for m in members)
            else "cleared_non_issue"
        )
        domain_bucket = get_top_folder(all_subs[0]) if all_subs else (lead.category or "Other")
        mt = MatterTicket(
            matter_slug=_slugify(lead.matter_slug or lead.title),
            title=lead.title,
            category=lead.category,
            status=status,
            entities=all_ents[:15],
            contract_or_docket_ids=all_ids[:15],
            primary_docs=all_docs[:40],
            source_subfolders=all_subs,
            breadcrumb_lead_ids=all_bcs[:20],
            hypothesis=" | ".join(hyps)[:1200],
            preliminary_exposure_usd=max_exp,
            domain_bucket=domain_bucket,
        )
        mt.priority_score = _compute_matter_priority(mt)
        canonical.append(mt)

    # Attach matching Phase-1 breadcrumb leads to canonical matters
    if breadcrumb_leads:
        for bc in breadcrumb_leads:
            bc_slug = _slugify(bc.matter_slug)
            bc_ents = {_norm_entity_key(e, deal_party_tokens) for e in bc.entities}
            bc_ents.discard("")
            for mt in canonical:
                mt_ents = {_norm_entity_key(e, deal_party_tokens) for e in mt.entities}
                mt_ents.discard("")
                if (
                    (bc_slug and bc_slug == mt.matter_slug)
                    or (bc_ents & mt_ents)
                    or (bc.source_doc_id in mt.primary_docs)
                ):
                    if bc.lead_id and bc.lead_id not in mt.breadcrumb_lead_ids:
                        mt.breadcrumb_lead_ids.append(bc.lead_id)
                    if bc.source_doc_id and bc.source_doc_id not in mt.primary_docs:
                        mt.primary_docs.append(bc.source_doc_id)
                    mt.priority_score = _compute_matter_priority(mt)

    # Quota-protected selection: guarantee `min_per_domain` from every active top-level domain
    by_domain: Dict[str, List[MatterTicket]] = defaultdict(list)
    for mt in canonical:
        by_domain[mt.domain_bucket or mt.category or "Other"].append(mt)
    for dom in by_domain:
        by_domain[dom].sort(key=lambda m: (-m.priority_score, m.matter_slug))

    selected: List[MatterTicket] = []
    selected_slugs: Set[str] = set()
    for dom in sorted(by_domain):
        for mt in by_domain[dom][: max(0, min_per_domain)]:
            if mt.matter_slug not in selected_slugs:
                selected.append(mt)
                selected_slugs.add(mt.matter_slug)

    remaining = sorted(
        (m for m in canonical if m.matter_slug not in selected_slugs),
        key=lambda m: (-m.priority_score, m.matter_slug),
    )
    for mt in remaining:
        if len(selected) >= max_matters:
            break
        selected.append(mt)
        selected_slugs.add(mt.matter_slug)

    selected.sort(key=lambda m: (-m.priority_score, m.matter_slug))
    return selected[:max_matters] if max_matters > 0 else selected


# ---------- Phase 2 Runner ----------


_SUBFOLDER_SYSTEM_PROMPT = """You are a senior M&A due diligence partner auditing ONE VDR subfolder's structural diff digest alongside the Deal Spine and Breadcrumb Leads.
Nominate ONLY concrete matters (potential red flags OR material distractors/cleared items) supported by this subfolder's documents.
Respond with ONLY ONE valid JSON object:
{
  "matters": [
    {
      "matter_slug": "short-kebab-case-slug-for-counterparty-or-issue",
      "title": "Concise descriptive matter title",
      "category": "Financial/Valuation | Debt/Financing | Contractual/Commercial | IP/Content/Technology | Employment/Labor | Regulatory/Government | Privacy/Cyber/Sanctions | Tax | Real Estate/Environmental | Litigation/Claims | Insurance | Corporate/Governance | Capitalization/Equity",
      "status": "candidate_red_flag" | "cleared_non_issue",
      "entities": ["exact counterparty/entity names"],
      "contract_or_docket_ids": ["exact contract/schedule/docket IDs"],
      "primary_docs": ["exact doc_ids from this subfolder"],
      "hypothesis": "Specific discrepancy, unaccrued liability, omission, trigger, or clearance reason",
      "preliminary_exposure_usd": null,
      "breadcrumb_lead_ids": ["matching BC-XXXX ids if any"]
    }
  ]
}
Use consistent `matter_slug` naming for counterparties so cross-folder duplicates merge cleanly. Return {"matters": []} if nothing material is present."""


def _matching_breadcrumbs_for_subfolder(
    subfolder: str,
    domain: str,
    leads: Sequence[BreadcrumbLead],
    *,
    limit: int = 12,
) -> List[BreadcrumbLead]:
    top = get_top_folder(subfolder).lower()
    dom_low = domain.lower()
    out: List[BreadcrumbLead] = []
    for bc in leads:
        if (
            get_subfolder_key(bc.source_doc_id) == subfolder
            or bc.source_doc_id.lower().startswith(top)
            or dom_low in bc.domain.lower()
            or any(subfolder.rsplit("/", 1)[-1].lower()[:12] in r.lower() for r in bc.referenced_docs_or_sections)
        ):
            out.append(bc)
            if len(out) >= limit:
                break
    return out


def run_phase2_subfolder_audit(
    docs: Sequence[DocRecord],
    phase1: Phase1Result,
    aux_lm: LMCallable,
    *,
    documents_dir: Optional[Path] = None,
    config: Optional[MatterDossierConfig] = None,
    output_dir: Optional[Path] = None,
    digests: Optional[List[SubfolderStructuralDigest]] = None,
) -> Phase2Result:
    """Phase 2: `$0` Subfolder Structural Diff + quota-protected per-subfolder `aux_lm` + canonicalization."""
    t0 = time.perf_counter()
    cfg = config or MatterDossierConfig.from_env()
    docs_by_id = {d.doc_id: d for d in docs}

    sub_digests = digests if digests is not None else build_subfolder_structural_digests(
        docs, documents_dir=documents_dir, config=cfg
    )
    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / PHASE2_DIGESTS_FILE).write_text(
            json.dumps([d.to_dict() for d in sub_digests], indent=2),
            encoding="utf-8",
        )

    spine_brief = phase1.spine.compact_summary(max_chars=1800)

    def _audit_one_subfolder(dg: SubfolderStructuralDigest) -> Tuple[List[MatterTicket], bool, bool]:
        bcs = _matching_breadcrumbs_for_subfolder(dg.subfolder, dg.domain, phase1.breadcrumb_leads, limit=10)
        bc_text = (
            "\n".join(
                f"- [{b.lead_id}] slug={b.matter_slug} ({b.source_doc_id}): {b.summary} | $={','.join(b.dollar_figures[:3])}"
                for b in bcs
            )
            if bcs
            else "(none)"
        )
        prompt = (
            f"DEAL SPINE:\n{spine_brief}\n\n"
            f"RELATED BREADCRUMB LEADS:\n{bc_text}\n\n"
            f"SUBFOLDER STRUCTURAL DIGEST:\n{dg.digest_text}"
        )
        msgs: List[Message] = [
            {"role": "system", "content": _SUBFOLDER_SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ]
        raw, bud, _ = _safe_lm_call(aux_lm, msgs)
        if bud:
            return [], False, True
        parsed = _extract_json_array_or_obj(raw)
        raw_matters = parsed.get("matters") if isinstance(parsed, dict) else parsed
        if not isinstance(raw_matters, list):
            return [], isinstance(parsed, dict), False

        valid_bc = {b.lead_id for b in bcs}
        tickets: List[MatterTicket] = []
        for item in raw_matters:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            slug = _slugify(str(item.get("matter_slug") or title))
            status = str(item.get("status") or "candidate_red_flag").strip().lower()
            if status not in VALID_MATTER_STATUSES:
                status = "candidate_red_flag"
            prim_docs = _normalize_doc_list(item.get("primary_docs"), docs_by_id)
            if not prim_docs and dg.doc_ids:
                prim_docs = dg.doc_ids[:2]
            bc_ids = [str(x).strip() for x in (item.get("breadcrumb_lead_ids") or []) if str(x).strip() in valid_bc]
            tickets.append(
                MatterTicket(
                    matter_slug=slug,
                    title=title[:180],
                    category=str(item.get("category") or dg.domain).strip(),
                    status=status,
                    entities=[str(x).strip() for x in (item.get("entities") or []) if str(x).strip()][:10],
                    contract_or_docket_ids=[
                        str(x).strip() for x in (item.get("contract_or_docket_ids") or []) if str(x).strip()
                    ][:10],
                    primary_docs=prim_docs[:15],
                    source_subfolders=[dg.subfolder],
                    breadcrumb_lead_ids=bc_ids,
                    hypothesis=str(item.get("hypothesis") or "").strip()[:600],
                    preliminary_exposure_usd=_parse_exposure_usd(item.get("preliminary_exposure_usd")),
                    domain_bucket=get_top_folder(dg.subfolder),
                )
            )
        return tickets, True, False

    raw_tickets: List[MatterTicket] = []
    attempted = 0
    parsed_ok = 0
    stopped_budget = False
    workers = 1 if isinstance(aux_lm, ScriptedLM) else max(1, min(cfg.max_workers, len(sub_digests) or 1))

    if sub_digests:
        if workers <= 1 or len(sub_digests) <= 1:
            for dg in sub_digests:
                attempted += 1
                ts, ok, bud = _audit_one_subfolder(dg)
                if ok:
                    parsed_ok += 1
                raw_tickets.extend(ts)
                if bud:
                    stopped_budget = True
                    break
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [pool.submit(_audit_one_subfolder, dg) for dg in sub_digests]
                for fut in as_completed(futs):
                    attempted += 1
                    ts, ok, bud = fut.result()
                    if ok:
                        parsed_ok += 1
                    raw_tickets.extend(ts)
                    if bud:
                        stopped_budget = True

    canonical = canonicalize_matter_tickets(
        raw_tickets,
        breadcrumb_leads=phase1.breadcrumb_leads,
        max_matters=cfg.max_canonical_matters,
        min_per_domain=cfg.min_matters_per_domain,
    )
    res = Phase2Result(
        digests=sub_digests,
        raw_tickets=raw_tickets,
        canonical_matters=canonical,
        subfolders_attempted=attempted,
        subfolders_parsed=parsed_ok,
        stopped_on_budget=stopped_budget,
        duration_ms=(time.perf_counter() - t0) * 1000.0,
    )
    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / PHASE2_MATTERS_FILE).write_text(json.dumps(res.to_dict(), indent=2), encoding="utf-8")
    return res


# ---------- Phase 3: Deep Multi-Doc & Python-Math Matter Dossier Builder ----------


_DOSSIER_SYSTEM_PROMPT = """You are a senior M&A due diligence partner performing the 6-Point Deal-Spine Cross-Check on ONE canonical matter dossier.

Complete all 6 checks strictly from the supplied EVIDENCE PACKET:
1. Quantified Exposure & Math: show exact component figures, deltas, and totals (do not guess unstated numbers).
2. Corroborating / Conflicting Docs: cite exact `doc_id`s and copy verbatim quotes from the evidence packet.
3. Disclosure Schedule Status: state explicitly whether disclosed, understated, or omitted relative to the indexed Disclosure Schedules.
4. Accrual / Reserve Gap: compare balance-sheet reserve/accrual against exposure (explicitly flagging unreserved gaps).
5. Merger Agreement Impact: map impact to Net Debt / Indebtedness, Net Working Capital, Transaction Expenses, Indemnity Cap / Basket / Escrow / Holdback / Survival / R&W.
6. Insurance & Remedy: check coverage, exclusions, or reservation of rights, and state a concrete Closing condition, special indemnity, escrow, or purchase price adjustment.

Respond with ONLY ONE valid JSON object:
{
  "title": "Concise finding title",
  "status": "confirmed_red_flag" | "cleared_non_issue" | "unsubstantiated",
  "category": "Financial/Valuation | Debt/Financing | Contractual/Commercial | IP/Content/Technology | Employment/Labor | Regulatory/Government | Privacy/Cyber/Sanctions | Tax | Real Estate/Environmental | Litigation/Claims | Insurance | Corporate/Governance | Capitalization/Equity | Other",
  "severity": "Critical" | "High" | "Medium" | "Low",
  "summary": "Evidence-grounded synthesis covering all 6 points with exact figures and doc_ids",
  "financial_exposure": "Quantified dollar/range and Net Debt / EV / NWC impact",
  "exposure_usd": null,
  "disclosure_status": "disclosed" | "understated" | "omitted" | "not_applicable",
  "reserve_gap": "brief reserve vs. exposure comparison",
  "agreement_impact": "Net Debt / NWC / Tx Expense / Escrow / Cap / Survival mapping",
  "insurance_check": "coverage / exclusion / reservation-of-rights note",
  "support_docs": ["ONLY exact doc_ids present in the evidence packet"],
  "quotes": [{"doc_id": "exact doc_id", "location": "Section/Sheet/Row", "quote": "exact verbatim quote"}],
  "recommended_action": "Concrete pre-signing deliverable, closing condition, escrow, special indemnity, or price adjustment",
  "open_questions": "Unresolved items requiring management or counsel confirmation"
}"""


def match_disclosure_entries(
    ticket: MatterTicket,
    ds_entries: Sequence[DisclosureScheduleEntry],
    *,
    limit: int = 8,
) -> List[DisclosureScheduleEntry]:
    """Deterministically retrieve Disclosure Schedule entries matching a canonical matter."""
    if not ds_entries:
        return []
    t_toks = _tokens_for_dedup(
        " ".join([ticket.title, ticket.hypothesis] + ticket.entities + ticket.contract_or_docket_ids)
    )
    t_ids = {re.sub(r"[^a-z0-9]", "", c.lower()) for c in ticket.contract_or_docket_ids if len(c) >= 5}
    scored: List[Tuple[float, DisclosureScheduleEntry]] = []
    for e in ds_entries:
        e_toks = _tokens_for_dedup(f"{e.schedule_id} {e.title} {e.excerpt} {' '.join(e.entities)}")
        e_ids = {re.sub(r"[^a-z0-9]", "", c.lower()) for c in e.contract_or_docket_ids if len(c) >= 5}
        score = len(t_toks & e_toks) * 1.5 + len(t_ids & e_ids) * 6.0
        if score > 0:
            scored.append((score, e))
    scored.sort(key=lambda x: (-x[0], x[1].schedule_id))
    return [e for _, e in scored[:limit]]


def _build_matter_evidence_packet(
    ticket: MatterTicket,
    docs_by_id: Dict[str, DocRecord],
    phase1: Phase1Result,
    *,
    documents_dir: Optional[Path] = None,
    config: MatterDossierConfig,
) -> Tuple[str, Set[str], Dict[str, Any]]:
    """Assemble grounded multi-doc + Python-math evidence packet for one canonical matter."""
    attached_ids: List[str] = []
    for did in ticket.primary_docs:
        if did in docs_by_id and did not in attached_ids:
            attached_ids.append(did)

    # Also pull any breadcrumb source doc linked to this ticket
    bc_map = {b.lead_id: b for b in phase1.breadcrumb_leads}
    linked_bcs = [bc_map[bid] for bid in ticket.breadcrumb_lead_ids if bid in bc_map]
    for bc in linked_bcs:
        if bc.source_doc_id in docs_by_id and bc.source_doc_id not in attached_ids:
            attached_ids.append(bc.source_doc_id)

    matched_ds = match_disclosure_entries(ticket, phase1.spine.disclosure_schedule_index, limit=6)
    seen_doc_ids: Set[str] = set(attached_ids)
    for e in matched_ds:
        if e.doc_id in docs_by_id:
            seen_doc_ids.add(e.doc_id)

    sections: List[str] = [
        f"CANONICAL MATTER: [{ticket.matter_slug}] {ticket.title}",
        f"Category: {ticket.category} | Status hypothesis: {ticket.status} | Subfolders: {', '.join(ticket.source_subfolders)}",
        f"Entities: {', '.join(ticket.entities)}",
        f"Contract/Docket IDs: {', '.join(ticket.contract_or_docket_ids)}",
        f"Preliminary Hypothesis: {ticket.hypothesis}",
        "",
        "=== DEAL SPINE DEFINITIONS ===",
        phase1.spine.compact_summary(max_chars=2000),
    ]

    if matched_ds:
        sections.append("\n=== MATCHING DISCLOSURE SCHEDULE ENTRIES ===")
        for e in matched_ds:
            flag = "EXCEPTION/CARVE-OUT" if e.is_carveout_or_exception else "entry"
            sections.append(
                f"- {e.schedule_id} | {e.title} ({flag}, doc={e.doc_id})\n"
                f"  $={', '.join(e.dollar_amounts[:4])} | IDs={', '.join(e.contract_or_docket_ids[:4])}\n"
                f"  Excerpt: {e.excerpt[:350]}"
            )
    else:
        sections.append("\n=== MATCHING DISCLOSURE SCHEDULE ENTRIES ===\n(No matching Disclosure Schedule entries found — verify whether omitted!)")

    if linked_bcs:
        sections.append("\n=== LINKED BREADCRUMB LEADS ===")
        for bc in linked_bcs[:8]:
            vflag = "verified" if bc.quote_verified else "unverified"
            sections.append(
                f"- [{bc.lead_id}] ({bc.source_doc_id}, quote={vflag}): {bc.summary}\n"
                f"  Quote: {bc.verbatim_quote[:250]}"
            )

    # Python numeric math check across attached docs & workbook profiles
    python_math_items: List[Tuple[str, float, str]] = []
    budget_left = max(4000, config.max_packet_chars - sum(len(s) for s in sections))
    per_doc_cap = max(800, min(3200, budget_left // max(1, len(attached_ids[:10]))))

    doc_blocks: List[str] = []
    for did in attached_ids[:10]:
        doc = docs_by_id[did]
        if doc.ext.lower() in (".xlsx", ".xls", ".csv"):
            wp = profile_workbook_doc(
                doc,
                documents_dir=documents_dir,
                use_disk_xlsx=config.use_disk_xlsx,
                max_chars=per_doc_cap,
            )
            doc_blocks.append(f"--- DOC_ID: {did} (WORKBOOK) ---\n{wp.digest_text}")
            for d_str in wp.largest_dollars[:4]:
                for m in _DOLLAR_RE.finditer(d_str):
                    dv = _parse_dollar_match(m)
                    if dv is not None:
                        python_math_items.append((did.rsplit("/", 1)[-1], dv, d_str))
        else:
            win = _smart_window(doc.text, max_chars=per_doc_cap)
            doc_blocks.append(f"--- DOC_ID: {did} ---\n{win}")
            for d_str in _extract_dollars(win, limit=4):
                for m in _DOLLAR_RE.finditer(d_str):
                    dv = _parse_dollar_match(m)
                    if dv is not None:
                        python_math_items.append((did.rsplit("/", 1)[-1], dv, d_str))

    if python_math_items:
        distinct_vals: List[Tuple[str, float, str]] = []
        seen_vals: Set[Tuple[str, float]] = set()
        for src, val, raw in python_math_items:
            k = (src, round(val, 2))
            if k not in seen_vals:
                seen_vals.add(k)
                distinct_vals.append((src, val, raw))
        max_abs = max(abs(v) for _, v, _ in distinct_vals)
        sum_pos = sum(v for _, v, _ in distinct_vals if v > 0)
        sections.append("\n=== PYTHON-COMPUTED NUMERIC CHECK ===")
        sections.append(
            f"Distinct figures cited across packet: {len(distinct_vals)} | "
            f"Max magnitude: {_format_num(max_abs)} | Sum of positive cited figures (check overlap before adopting!): {_format_num(sum_pos)}"
        )
        for src, val, raw in distinct_vals[:10]:
            sections.append(f"  - {src}: {raw} ({val:,.2f})")

    if doc_blocks:
        sections.append("\n=== ATTACHED DOCUMENT EVIDENCE ===")
        sections.extend(doc_blocks)

    packet = "\n".join(sections)[: config.max_packet_chars]
    math_summary = {
        "attached_docs": attached_ids,
        "matched_disclosure_schedules": [e.schedule_id for e in matched_ds],
        "python_figures_count": len(python_math_items),
    }
    return packet, seen_doc_ids, math_summary


def _deduplicate_findings(findings: Sequence[FindingRecord], *, jaccard_threshold: float = 0.55) -> List[FindingRecord]:
    merged: List[FindingRecord] = []
    merged_toks: List[Set[str]] = []
    for f in findings:
        toks = _tokens_for_dedup(f.title)
        dup_idx: Optional[int] = None
        for idx, m_toks in enumerate(merged_toks):
            if _jaccard(toks, m_toks) >= jaccard_threshold:
                dup_idx = idx
                break
        if dup_idx is None:
            merged.append(f)
            merged_toks.append(toks)
        else:
            tgt = merged[dup_idx]
            if _SEVERITY_RANK.get(f.severity, 0) > _SEVERITY_RANK.get(tgt.severity, 0):
                tgt.severity = f.severity
            if f.exposure_usd is not None and (tgt.exposure_usd is None or abs(f.exposure_usd) > abs(tgt.exposure_usd)):
                tgt.exposure_usd = f.exposure_usd
                if f.financial_exposure:
                    tgt.financial_exposure = f.financial_exposure
            for d in f.support_docs:
                if d not in tgt.support_docs:
                    tgt.support_docs.append(d)
            seen_q = {(q.get("doc_id"), q.get("quote")) for q in tgt.verified_quotes}
            for q in f.verified_quotes:
                k = (q.get("doc_id"), q.get("quote"))
                if k not in seen_q:
                    tgt.verified_quotes.append(q)
                    seen_q.add(k)
    return merged


def run_phase3_matter_dossiers(
    docs: Sequence[DocRecord],
    phase1: Phase1Result,
    phase2: Phase2Result,
    verify_lm: LMCallable,
    *,
    documents_dir: Optional[Path] = None,
    config: Optional[MatterDossierConfig] = None,
    output_dir: Optional[Path] = None,
) -> Phase3Result:
    """Phase 3: Build & verify 6-point Deal-Spine dossiers for all canonical matters."""
    t0 = time.perf_counter()
    cfg = config or MatterDossierConfig.from_env()
    docs_by_id = {d.doc_id: d for d in docs}
    matters = list(phase2.canonical_matters)

    def _verify_one(mt: MatterTicket) -> Tuple[Optional[FindingRecord], Optional[Dict[str, Any]], bool]:
        packet, seen_ids, math_meta = _build_matter_evidence_packet(
            mt, docs_by_id, phase1, documents_dir=documents_dir, config=cfg
        )
        msgs: List[Message] = [
            {"role": "system", "content": _DOSSIER_SYSTEM_PROMPT},
            {"role": "user", "content": packet},
        ]
        raw, bud, _ = _safe_lm_call(verify_lm, msgs)
        if bud:
            return None, None, True
        parsed = _extract_json_obj(raw)
        if not isinstance(parsed, dict):
            return None, None, False
        title = str(parsed.get("title") or mt.title).strip()
        status = _normalize_status(parsed.get("status"))
        support = _clean_support(parsed.get("support_docs"), seen_ids, docs_by_id)
        verified_q = _verify_quotes(parsed.get("quotes"), seen_ids, docs_by_id)
        finding = FindingRecord(
            issue_id="",
            title=title,
            status=status,
            category=str(parsed.get("category") or mt.category).strip(),
            severity=_normalize_severity(parsed.get("severity")),
            summary=str(parsed.get("summary") or "").strip(),
            financial_exposure=str(parsed.get("financial_exposure") or "").strip(),
            exposure_usd=_parse_exposure_usd(parsed.get("exposure_usd")),
            support_docs=support,
            verified_quotes=verified_q,
            recommended_action=str(parsed.get("recommended_action") or "").strip(),
            open_questions=str(parsed.get("open_questions") or "").strip(),
        )
        dossier_rec = {
            "matter_slug": mt.matter_slug,
            "disclosure_status": str(parsed.get("disclosure_status") or "").strip(),
            "reserve_gap": str(parsed.get("reserve_gap") or "").strip(),
            "agreement_impact": str(parsed.get("agreement_impact") or "").strip(),
            "insurance_check": str(parsed.get("insurance_check") or "").strip(),
            "math_meta": math_meta,
            "finding": asdict(finding),
        }
        return finding, dossier_rec, False

    raw_findings: List[FindingRecord] = []
    dossiers: List[Dict[str, Any]] = []
    attempted = 0
    verified = 0
    stopped_budget = False
    workers = 1 if isinstance(verify_lm, ScriptedLM) else max(1, min(cfg.max_workers, len(matters) or 1))

    if matters:
        if workers <= 1 or len(matters) <= 1:
            for mt in matters:
                attempted += 1
                f_rec, dos, bud = _verify_one(mt)
                if f_rec is not None:
                    verified += 1
                    raw_findings.append(f_rec)
                    if dos is not None:
                        dossiers.append(dos)
                if bud:
                    stopped_budget = True
                    break
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [pool.submit(_verify_one, mt) for mt in matters]
                for fut in as_completed(futs):
                    attempted += 1
                    f_rec, dos, bud = fut.result()
                    if f_rec is not None:
                        verified += 1
                        raw_findings.append(f_rec)
                        if dos is not None:
                            dossiers.append(dos)
                    if bud:
                        stopped_budget = True

    deduped = _deduplicate_findings(raw_findings, jaccard_threshold=cfg.dedup_jaccard)
    # Assign sequential IDs (RF-01, ... / CL-01, ...)
    rf_n = 0
    cl_n = 0
    for f in deduped:
        if f.status == "cleared_non_issue":
            cl_n += 1
            f.issue_id = f"CL-{cl_n:02d}"
        else:
            rf_n += 1
            f.issue_id = f"RF-{rf_n:02d}"

    res = Phase3Result(
        findings=deduped,
        dossiers=dossiers,
        matters_attempted=attempted,
        matters_verified=verified,
        stopped_on_budget=stopped_budget,
        duration_ms=(time.perf_counter() - t0) * 1000.0,
    )
    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / PHASE3_DOSSIERS_FILE).write_text(json.dumps(res.to_dict(), indent=2), encoding="utf-8")
    return res


# ---------- Phase 0 ($0 Deterministic Check) & End-to-End Orchestrator ----------


def run_phase0_deterministic(
    docs: Sequence[DocRecord],
    *,
    documents_dir: Optional[Path] = None,
    config: Optional[MatterDossierConfig] = None,
    output_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """100% `$0` deterministic check: Deal Spine locator + Disclosure Index + Breadcrumbs + Subfolder Digests."""
    t0 = time.perf_counter()
    cfg = config or MatterDossierConfig.from_env()
    core_docs = locate_deal_spine_docs(docs)
    ds_index = build_disclosure_schedule_index(docs)
    breadcrumb_docs = select_breadcrumb_docs(docs)
    digests = build_subfolder_structural_digests(docs, documents_dir=documents_dir, config=cfg)

    orig_total = sum(d.orig_chars for d in digests)
    digest_total = sum(d.digest_chars for d in digests)
    xlsx_total = sum(len(d.workbook_profiles) for d in digests)
    formula_anomalies_total = sum(
        len(wp.get("formula_anomalies") or [])
        for d in digests
        for wp in d.workbook_profiles
    )
    summary = {
        "stats": {
            "total_docs": len(docs),
            "core_spine_docs": len(core_docs),
            "disclosure_schedules_indexed": len(ds_index),
            "breadcrumb_docs_total": len(breadcrumb_docs),
            "breadcrumb_eml": sum(1 for d in breadcrumb_docs if d.ext.lower() in (".eml", ".msg")),
            "breadcrumb_pptx": sum(1 for d in breadcrumb_docs if d.ext.lower() in (".pptx", ".ppt")),
            "breadcrumb_minutes_or_1_2": sum(
                1 for d in breadcrumb_docs
                if d.ext.lower() not in (".eml", ".msg", ".pptx", ".ppt")
            ),
            "subfolders": len(digests),
            "orig_chars_total": orig_total,
            "digest_chars_total": digest_total,
            "compression_ratio": round(orig_total / digest_total, 2) if digest_total else 0.0,
            "xlsx_workbooks_profiled": xlsx_total,
            "xlsx_formula_anomalies": formula_anomalies_total,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        },
        "core_spine_doc_ids": [d.doc_id for d in core_docs],
        "disclosure_schedule_index": [e.to_dict() for e in ds_index],
        "breadcrumb_doc_ids": [d.doc_id for d in breadcrumb_docs],
    }
    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / PHASE0_FILE).write_text(json.dumps(summary, indent=2), encoding="utf-8")
        (out / PHASE2_DIGESTS_FILE).write_text(
            json.dumps([d.to_dict() for d in digests], indent=2),
            encoding="utf-8",
        )
    return summary


def run_matter_dossier_audit(
    baseline: DealBaselineCard,
    docs: Sequence[DocRecord],
    extract_lm: LMCallable,
    verify_lm: Optional[LMCallable] = None,
    *,
    documents_dir: Optional[str | Path] = None,
    config: Optional[MatterDossierConfig] = None,
    output_dir: Optional[str | Path] = None,
    baseline_context: str = "",
) -> MatterDossierAuditResult:
    """Run Phases 1 -> 2 -> 3 end-to-end, persisting each phase JSON if `output_dir` is set."""
    del baseline, baseline_context  # Phase 1 builds full Deal Spine directly from docs
    cfg = config or MatterDossierConfig.from_env()
    v_lm = verify_lm if verify_lm is not None else extract_lm
    d_dir = Path(documents_dir) if documents_dir is not None else None
    out_dir = Path(output_dir) if output_dir is not None else None

    phase1 = run_phase1_spine_and_breadcrumbs(docs, extract_lm, config=cfg, output_dir=out_dir)
    if phase1.stopped_on_budget:
        empty_p2 = Phase2Result(stopped_on_budget=True)
        empty_p3 = Phase3Result(stopped_on_budget=True)
        return MatterDossierAuditResult(findings=[], phase1=phase1, phase2=empty_p2, phase3=empty_p3)

    phase2 = run_phase2_subfolder_audit(
        docs, phase1, extract_lm, documents_dir=d_dir, config=cfg, output_dir=out_dir
    )
    if phase2.stopped_on_budget and not phase2.canonical_matters:
        empty_p3 = Phase3Result(stopped_on_budget=True)
        return MatterDossierAuditResult(findings=[], phase1=phase1, phase2=phase2, phase3=empty_p3)

    phase3 = run_phase3_matter_dossiers(
        docs, phase1, phase2, v_lm, documents_dir=d_dir, config=cfg, output_dir=out_dir
    )
    return MatterDossierAuditResult(
        findings=list(phase3.findings),
        phase1=phase1,
        phase2=phase2,
        phase3=phase3,
    )


def export_matter_dossier_artifacts(result: MatterDossierAuditResult, output_dir: Path) -> Dict[str, Path]:
    """Ensure all phase artifacts are written to `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "phase1": output_dir / PHASE1_FILE,
        "phase2_digests": output_dir / PHASE2_DIGESTS_FILE,
        "phase2_matters": output_dir / PHASE2_MATTERS_FILE,
        "phase3": output_dir / PHASE3_DOSSIERS_FILE,
    }
    paths["phase1"].write_text(json.dumps(result.phase1.to_dict(), indent=2), encoding="utf-8")
    paths["phase2_digests"].write_text(
        json.dumps([d.to_dict() for d in result.phase2.digests], indent=2), encoding="utf-8"
    )
    paths["phase2_matters"].write_text(json.dumps(result.phase2.to_dict(), indent=2), encoding="utf-8")
    paths["phase3"].write_text(json.dumps(result.phase3.to_dict(), indent=2), encoding="utf-8")
    return paths


# ---------- CLI Entry Point ----------


def _load_docs_for_cli(documents_dir: Path, *, use_sqlite_index: bool = True) -> List[DocRecord]:
    if use_sqlite_index:
        from dealroom_harness.pipelines.room_index import build_or_open_vdr_index

        idx = build_or_open_vdr_index(documents_dir)
        return idx.load_docs()
    from dealroom_harness.data import load_vdr_corpus

    docs, _ = load_vdr_corpus(documents_dir)
    return docs


def main() -> None:
    ap = argparse.ArgumentParser(description="3-Phase Matter Dossier Audit Pipeline for large VDRs")
    ap.add_argument("--documents-dir", type=Path, required=True, help="VDR documents/ directory")
    ap.add_argument("--output-dir", type=Path, required=True, help="Directory for phase JSON artifacts")
    ap.add_argument("--phase", choices=("0", "1", "2", "3", "all"), default="0", help="Which phase to run")
    ap.add_argument("--no-sqlite-index", action="store_true", help="Load docs directly instead of SQLite BM25 cache")
    ap.add_argument("--no-disk-xlsx", action="store_true", help="Profile .xlsx purely from DocRecord text/sheets")
    args = ap.parse_args()

    docs_dir = args.documents_dir.expanduser().resolve()
    out_dir = args.output_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = MatterDossierConfig.from_env(use_disk_xlsx=not args.no_disk_xlsx)

    docs = _load_docs_for_cli(docs_dir, use_sqlite_index=not args.no_sqlite_index)

    if args.phase == "0":
        res = run_phase0_deterministic(docs, documents_dir=docs_dir, config=cfg, output_dir=out_dir)
        print(json.dumps(res["stats"], indent=2))
        return

    from dealroom_harness.llm import LM

    aux_lm = LM("aux", tag="matter_dossier_aux")
    verify_lm = LM("solver", tag="matter_dossier_verify")

    if args.phase == "1":
        p1 = run_phase1_spine_and_breadcrumbs(docs, aux_lm, config=cfg, output_dir=out_dir)
        print(json.dumps(p1.to_dict()["stats"], indent=2))
    elif args.phase == "2":
        p1_data = json.loads((out_dir / PHASE1_FILE).read_text(encoding="utf-8"))
        p1 = Phase1Result.from_dict(p1_data)
        p2 = run_phase2_subfolder_audit(docs, p1, aux_lm, documents_dir=docs_dir, config=cfg, output_dir=out_dir)
        print(json.dumps(p2.to_dict()["stats"], indent=2))
    elif args.phase == "3":
        p1_data = json.loads((out_dir / PHASE1_FILE).read_text(encoding="utf-8"))
        p2_data = json.loads((out_dir / PHASE2_MATTERS_FILE).read_text(encoding="utf-8"))
        p1 = Phase1Result.from_dict(p1_data)
        p2 = Phase2Result.from_dict(p2_data)
        p3 = run_phase3_matter_dossiers(docs, p1, p2, verify_lm, documents_dir=docs_dir, config=cfg, output_dir=out_dir)
        print(json.dumps(p3.to_dict()["stats"], indent=2))
    else:
        res = run_matter_dossier_audit(
            DealBaselineCard(), docs, aux_lm, verify_lm,
            documents_dir=docs_dir, config=cfg, output_dir=out_dir,
        )
        print(json.dumps({
            "phase1": res.phase1.to_dict()["stats"],
            "phase2": res.phase2.to_dict()["stats"],
            "phase3": res.phase3.to_dict()["stats"],
        }, indent=2))


if __name__ == "__main__":
    main()
