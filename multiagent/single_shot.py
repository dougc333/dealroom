"""Lean, strictly capped single-shot M&A due diligence audit pass (`<= 28` calls).

Self-contained inside `multiagent/` (pure Python stdlib + `multiagent.*`).
Workflow:
  1. `$0` Deal Map & Disclosure Schedule index (`VDRRepository.build_deal_map()`).
  2. `1` single-shot Deal Spine Charter call over core transaction docs + schedules.
  3. `$0` deterministic Core Bridge & Contract Selector (`select_core_audit_targets`)
     picking up to `26` high-leverage targets across generic M&A buckets with
     per-subfolder diversity and >2,000-row raw GL dump penalties.
  4. `$0` Pre-Joined Evidence Packet per target (all-sheet Excel summaries or
     high-signal document excerpts + 3-4 auto-joined cross-folder snippets &
     Disclosure Schedule lookups).
  5. Up to `26` concurrent single-shot audit calls (`concurrency=6`, `max_tokens=1500`,
     zero multi-turn loops, zero synthesis calls).
  6. Python provenance grounding, canonical deduplication (`max_red_flags=40`),
     and `red-flags-report.md` + `multiagent_trace.json` output.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import math
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from multiagent.agents import (
    VALID_CATEGORIES,
    VALID_SEVERITIES,
    _ground_doc_list,
    _ground_quotes,
    _parse_usd,
    canonicalize_findings,
)
from multiagent.corpus import VDRRepository, _DOLLAR_RE, _RISK_LINE_RE, _SUMMARY_ROW_RE, parse_xlsx_workbook
from multiagent.llm import BudgetLimitReached, ScriptedModel, extract_json_dict
from multiagent.report import render_red_flags_report_markdown, write_outputs
from multiagent.types import (
    AgentRunReport,
    AgentStepLog,
    ChatMessage,
    DealFinding,
    DealSpineCharter,
    DealTeamConfig,
    DealTeamResult,
    ModelCallable,
    VDRDoc,
)

# ---------- Generic M&A Scoring Patterns (Zero Deal-Specific Terms) ----------

_MAX_TOTAL_SOLVER_CALLS = 28
_MAX_AUDIT_TARGETS = 26
_MAX_TARGET_PACKET_CHARS = 9500
_MAX_AUTOJOIN_CHARS = 2800
_MAX_CROSS_SNIPPETS = 4
_RAW_DUMP_ROW_THRESHOLD = 2000

_GL_DUMP_PENALTY_RE = re.compile(
    r"(?:journal[-_ ]?entr|raw[-_ ]?(?:gl|dump|export|ledger|data)|"
    r"monthly[-_ ]?gl|gl[-_ ]?(?:detail|dump|line|transaction)|"
    r"transaction[-_ ]?(?:detail|dump|export)|line[-_ ]?item[-_ ]?export|"
    r"account[-_ ]?detail|trial[-_ ]?detail|ap[-_ ]?detail|ar[-_ ]?detail)",
    re.IGNORECASE,
)

_HIGH_SIGNAL_FIN_NAME_RE = re.compile(
    r"(?:bridge|oibda|ebitda|qoe|reconcil|summary|consolidated|segment|"
    r"trial[-_ ]?balance|kpi|subscriber|breakage|redemption|amortiz|"
    r"cost[-_ ]?alloc|allocat|revenue[-_ ]?ledger|contingenc|reserve|accrual|"
    r"misstatement|audit[-_ ]?adjust|unadjusted|passed[-_ ]?adjust|"
    r"working[-_ ]?capital|net[-_ ]?debt|peg|ultimate|forecast|norm|"
    r"retention|success[-_ ]?fee|transaction[-_ ]?exp)",
    re.IGNORECASE,
)

_HIGH_SIGNAL_COMM_NAME_RE = re.compile(
    r"(?:master|agreement|distribution|carriage|affiliate|customer|"
    r"amendment|rate|fee|pricing|mfn|most[-_ ]?favored|sla|service[-_ ]?level|"
    r"credit|concentration|top[-_ ]?\d+|schedule|summary|tracker|renew|termination|"
    r"reservation|change[-_ ]?of[-_ ]?control|consent|assign|license)",
    re.IGNORECASE,
)

_HIGH_SIGNAL_SPINE_EXPENSE_RE = re.compile(
    r"(?:retention[-_ ]?pool|cash[-_ ]?retention|retention|transaction[-_ ]?exp|expense[-_ ]?schedule|"
    r"closing[-_ ]?statement|bonus[-_ ]?pool|severance)",
    re.IGNORECASE,
)
_HIGH_SIGNAL_SPINE_DEBT_RE = re.compile(
    r"(?:net[-_ ]?debt|working[-_ ]?capital|nwc|peg|closing[-_ ]?adjust|indebtedness|"
    r"funds[-_ ]?flow|purchase[-_ ]?price[-_ ]?adjust)",
    re.IGNORECASE,
)
_HIGH_SIGNAL_SPINE_ADVISOR_RE = re.compile(
    r"(?:advisor[-_ ]?fee|transaction[-_ ]?exp|engagement|banker|financial[-_ ]?adv|"
    r"success[-_ ]?fee|fee[-_ ]?letter|fee[-_ ]?summary|oibda[-_ ]?bridge|ebitda[-_ ]?bridge)",
    re.IGNORECASE,
)

_CROSS_DOMAIN_PATTERNS: Tuple[Tuple[str, str, re.Pattern[str], re.Pattern[str]], ...] = (
    (
        "7.x_cofinancing",
        "7.",
        re.compile(r"(?:^|/)(?:7\.\d|7\s)", re.IGNORECASE),
        re.compile(r"(?:co[-_ ]?financ|participat|residual|royalt|ledger|waterfall|recoup|audit|summary|library|ultimate)", re.IGNORECASE),
    ),
    (
        "13.x_litigation",
        "13.",
        re.compile(r"(?:^|/)(?:13\.\d|13\s)", re.IGNORECASE),
        re.compile(r"(?:litig|claim|exposure|recoup|damages|settlement|mediator|reserve|summary|tracker|schedule|docket|inquiry|subpoena|dispute)", re.IGNORECASE),
    ),
    (
        "11.x_tax",
        "11.",
        re.compile(r"(?:^|/)(?:11\.\d|11\s)", re.IGNORECASE),
        re.compile(r"(?:asc[-_ ]?740|utp|uncertain|provision|tax[-_ ]?summary|fin[-_ ]?48|audit|apportion|transfer[-_ ]?pric|royalt|exposure|memo|workpaper)", re.IGNORECASE),
    ),
    (
        "14.x_insurance",
        "14.",
        re.compile(r"(?:^|/)(?:14\.\d|14\s)", re.IGNORECASE),
        re.compile(r"(?:insurance|policy|program|coverage|reservation|exclusion|tail|d[-_ ]?o|e[-_ ]?o|pll|claims|broker|summary|schedule|notice)", re.IGNORECASE),
    ),
    (
        "1.x_governance",
        "1.",
        re.compile(r"(?:^|/)(?:1\.\d|1\s)", re.IGNORECASE),
        re.compile(r"(?:llc|operating[-_ ]?agreement|consent|supermajority|governance|approval|resolution|minutes|bylaw|charter|voting|member|stockholder|board)", re.IGNORECASE),
    ),
)

_OPERATIVE_LINE_RE = re.compile(
    r"(?:section\s+\d|article\s+[ivx\d]+|schedule\s+\d|exhibit\s+[a-z\d]|"
    r"whereas|notwithstanding|provided,?\s+however|change[- ]of[- ]control|"
    r"assignment|consent|novation|mfn|most\s+favored|service[- ]level|credit|"
    r"liquidated|penalty|indemnif|carve[- ]?out|cap\b|basket|deductible|"
    r"escrow|holdback|survival|termination|notice\s+of\s+violation|"
    r"reservation\s+of\s+rights|exclusion|retroactive|sublimit|deductible|"
    r"uncertain\s+tax|asc\s*740|fin\s*48|statute\s+of\s+limitation|audit|"
    r"recoup|participat|shortfall|unaccrued|unreserved|reserve|accrual|"
    r"overstat|understat|discrepanc|reconcil|adjust|normalized|pro\s+forma|"
    r"misstatement|material\s+weakness|significant\s+deficiency|supermajority|"
    r"consent\s+of|non[- ]managing|voting|approval|waiver|breach|default|"
    r"litigation|complaint|settlement|mediator|damages|injunction|"
    r"\$\s*[0-9])",
    re.IGNORECASE,
)

_ENTITY_RE = re.compile(r"\b([A-Z][A-Za-z0-9&.\-]+(?:\s+[A-Z][A-Za-z0-9&.\-]+){1,3})\b")
_REF_RE = re.compile(
    r"\b((?:Section|Schedule|Exhibit|Article|Case\s+No\.?|Docket(?:\s+No\.?)?|Policy\s+No\.?|Contract\s+No\.?|ASC)\s+[A-Za-z0-9.\-()]+)",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_GENERIC_ENTITY_STOPS = {
    "Agreement", "Section", "Article", "Schedule", "Exhibit", "Company", "Parent",
    "Buyer", "Seller", "Merger", "Target", "Summary", "Total", "Subtotal", "Notes",
    "United States", "New York", "Delaware", "California", "General Ledger",
    "Balance Sheet", "Income Statement", "Cash Flow", "Fiscal Year", "Quarter Ended",
    "Net Debt", "Working Capital", "Adjusted EBITDA", "Adjusted OIBDA", "Fair Value",
    "Effective Date", "Closing Date", "Table Of", "Confidential Information",
}
_GENERIC_QUERY_STOPS = {
    "the", "and", "for", "with", "from", "that", "this", "are", "was", "were", "has",
    "have", "had", "not", "but", "all", "any", "per", "inc", "llc", "ltd", "corp",
    "company", "agreement", "section", "schedule", "summary", "report", "table",
    "sheet", "total", "subtotal", "amount", "date", "year", "fiscal", "quarter",
    "month", "period", "notes", "note", "item", "items", "status", "page", "line",
    "usd", "million", "thousand", "percent", "basis", "balance", "value", "cost",
    "costs", "revenue", "expense", "expenses", "income", "net", "gross", "cash",
    "data", "file", "xlsx", "docx", "pptx", "eml", "txt",
}

_SPINE_CHARTER_PROMPT = """You are a senior M&A attorney extracting the authoritative 1-page Deal Spine Charter from core transaction documents and Disclosure Schedules.

Return ONLY ONE valid JSON object (no markdown commentary outside JSON):
{
  "deal_name": "Project / Deal name if stated",
  "buyer": "Acquirer / Parent / Sponsor",
  "target": "Target entity and key subsidiaries",
  "structure": "Transaction structure (merger, stock purchase, recapitalization, etc.)",
  "purchase_price_and_ev": "Headline EV, equity value, per-share price, or multiple",
  "net_debt_definition": "Exact treatment of indebtedness, legal/tax reserves, unpaid participations, debt-like items",
  "working_capital_definition": "Target NWC peg and key inclusions/exclusions",
  "transaction_expenses_definition": "Treatment of retention pools, success fees, severance, D&O tail, advisor fees",
  "escrow_cap_and_survival": "R&W survival (e.g., public-style non-survival), escrow/holdback amounts, caps, carve-outs",
  "closing_conditions_summary": "Key stockholder/member/regulatory/third-party consents and conditions",
  "priority_watch_items": ["Up to 10 specific cross-document risks/caps/carve-outs to watch during audit"]
}"""

_SINGLE_SHOT_AUDIT_PROMPT = """You are a senior M&A due diligence partner performing a single-shot red flag audit on ONE pre-joined evidence packet (primary document + auto-joined cross-folder corroboration + Disclosure Schedule check).

Return ONLY ONE valid JSON object:
{
  "findings": [
    {
      "matter_key": "short-canonical-slug",
      "title": "Precise descriptive title with key dollar figure or metric",
      "status": "confirmed_red_flag" | "cleared_non_issue",
      "category": "Financial/Valuation" | "Contractual/Commercial" | "Litigation" | "Corporate/Governance" | "Tax" | "IP/Technology" | "Employment/Labor" | "Environmental/Regulatory" | "Insurance" | "Other",
      "severity": "Critical" | "High" | "Medium" | "Low",
      "summary": "Evidence-backed analysis showing exact figures, arithmetic checks/reconciliations, reserve or disclosure gaps, and cross-document contradictions.",
      "financial_exposure": "Exact dollar amount/range and impact on EV, OIBDA/EBITDA, Net Debt, Working Capital, or Transaction Expenses",
      "exposure_usd": null,
      "disclosure_status": "Disclosed on Schedule X.Y, understated, or omitted/not found",
      "agreement_impact": "Specific impact under Deal Spine Net Debt, NWC, Transaction Expenses, caps, survival, or closing conditions",
      "support_docs": ["exact doc_ids copied verbatim from this packet"],
      "quotes": [{"doc_id": "exact doc_id from packet", "location": "Sheet/Row or Section/Line", "quote": "exact verbatim quote copied character-for-character from packet"}],
      "recommended_action": "Concrete SPA/merger protection, closing condition, special indemnity, escrow, or price adjustment",
      "open_questions": "Confirmatory follow-ups"
    }
  ]
}

Critical Rules:
1. Extract ALL distinct material red flags evidenced in this packet (typically 1-5; return {"findings": []} only if genuinely clean).
2. DIRECTION CHECK (overstatement vs. understatement): ALWAYS verify the sign and direction from the numbers before writing!
   - If reported/management EBITDA/OIBDA/revenue/KPI/subscribers EXCEEDS the reconciled/normalized/adjusted/actual figure, that is an OVERSTATEMENT (and state Reported vs. Adjusted/Normalized and exact delta = Reported - Adjusted).
   - If an accrual/reserve/liability/tax/debt-like item is BELOW the estimated/claimed/probable obligation, that is an UNDERSTATEMENT / reserve shortfall (and state Required/Claimed vs. Recorded/Accrued and exact shortfall).
   - Double-check arithmetic and signs, including numbers in parentheses `(1,234)` meaning negative.
3. Cite ONLY exact `doc_id`s shown in this packet — never invent filenames.
4. Copy `quote` strings character-for-character from the packet text so automated provenance checks pass.
5. Watch for Deal Spine interactions: unaccrued liabilities excluded from Net Debt, retention pools exceeding Agreement caps, non-survival/no-escrow gaps, MFN/SLA/termination triggers, change-of-control/reservation-of-rights letters, and supermajority consent thresholds."""


# ---------- Helper Utilities ----------


def _folder_prefix(doc_id: str) -> str:
    top = doc_id.replace("\\", "/").split("/", 1)[0]
    m = re.match(r"^(\d+)", top.strip())
    return f"{m.group(1)}." if m else top.lower()


def _sub_code(subfolder: str) -> str:
    parts = subfolder.replace("\\", "/").split("/")
    target = parts[1] if len(parts) >= 2 else parts[0]
    m = re.match(r"^(\d+\.\d+)", target.strip())
    return m.group(1) if m else target.lower()


def _max_dollar_fast(text: str) -> float:
    best = 0.0
    for m in _DOLLAR_RE.finditer(text[:30000]):
        try:
            v = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        u = (m.group(2) or "").lower()
        if u in ("billion", "bn", "b"):
            v *= 1e9
        elif u in ("million", "mm", "mn", "m"):
            v *= 1e6
        elif u in ("thousand", "k"):
            v *= 1e3
        if v > best:
            best = v
    return best


def _estimate_doc_rows(doc: VDRDoc) -> int:
    if doc.sheets:
        return sum(int(s.get("total_rows") or len(s.get("rows") or [])) for s in doc.sheets)
    # Check SQLite-extracted header marker like "=== Sheet: ... (3450 rows x 12 cols) ==="
    if doc.ext == ".xlsx":
        total = 0
        found = False
        for m in re.finditer(r"\((\d[\d,]*)\s+rows?\s*x\s*\d+", doc.text[:20000], re.IGNORECASE):
            found = True
            total += int(m.group(1).replace(",", ""))
        if found:
            return total
    return len(doc.lines)


def _score_doc_generic(
    doc: VDRDoc,
    name_pat: Optional[re.Pattern[str]] = None,
    *,
    prefer_xlsx: bool = True,
    penalize_dumps: bool = True,
) -> float:
    fname = doc.doc_id.rsplit("/", 1)[-1].lower()
    head = doc.text[:16000]
    score = 0.0

    if name_pat is not None:
        hits = len(name_pat.findall(fname))
        score += min(4, hits) * 4.5
        hdr_hits = len(name_pat.findall(head[:4000]))
        score += min(4, hdr_hits) * 1.2

    if prefer_xlsx:
        if doc.ext == ".xlsx":
            score += 4.5
        elif doc.ext == ".pptx":
            score += 3.0
        elif doc.ext == ".docx":
            score += 2.0
        elif doc.ext == ".eml":
            score += 0.5
        else:
            score -= 1.0
    else:
        if doc.ext == ".docx":
            score += 3.5
        elif doc.ext == ".xlsx":
            score += 3.0
        elif doc.ext == ".pptx":
            score += 2.0
        elif doc.ext == ".eml":
            score += 1.0

    risk_hits = len(_RISK_LINE_RE.findall(head))
    score += min(18, risk_hits) * 0.45

    max_d = _max_dollar_fast(head)
    if max_d >= 100_000:
        score += min(9.0, math.log10(max_d) * 0.85)

    # Penalize massive raw GL/transaction dumps in favor of summary/bridge/reconciliation workbooks
    if penalize_dumps and doc.ext == ".xlsx":
        rows = _estimate_doc_rows(doc)
        if _GL_DUMP_PENALTY_RE.search(fname):
            score -= 10.0
        if rows > _RAW_DUMP_ROW_THRESHOLD:
            score -= 8.0
        elif rows > 900:
            score -= 3.5
        elif 10 <= rows <= 500:
            score += 2.5

    # Small penalty for boilerplate tiny stub files
    if len(doc.text) < 350:
        score -= 6.0

    # Slight boost for executive/master/final/summary indicators
    if re.search(r"(?:consolidated|master|summary|bridge|schedule|reconcil|memo|report|tracker)", fname):
        score += 2.0
    # Slight penalty for draft template blanks / individual tiny stubs
    if re.search(r"(?:template|blank|form[-_ ]of|example|sample)", fname):
        score -= 4.0

    return score


# ---------- 1. $0 Generic Core Bridge & Contract Selector ----------


_YEAR_MONTH_RE = re.compile(
    r"(?:\bfy\d{2,4}e?\b|\b20\d{2}\b|\bq[1-4]\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b)",
    re.IGNORECASE,
)


def _stem_family_key(doc_id: str) -> str:
    """Normalize a filename stem by removing year/quarter/month tokens to avoid picking FY22+FY23 duplicates."""
    base = doc_id.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
    cleaned = _YEAR_MONTH_RE.sub("", base)
    cleaned = re.sub(r"[^a-z]+", " ", cleaned).strip()
    return " ".join(cleaned.split()[:5])


def select_core_audit_targets(
    repo: VDRRepository,
    *,
    max_targets: int = _MAX_AUDIT_TARGETS,
) -> List[Tuple[str, VDRDoc]]:
    """Deterministically pick up to `max_targets` (~26) high-leverage generic M&A targets.

    Returns list of `(bucket_label, VDRDoc)` tuples with zero deal-specific rules.
    Enforces per-subfolder and filename-family diversity so duplicates don't consume slots.
    """
    picked: List[Tuple[str, VDRDoc]] = []
    picked_ids: Set[str] = set()
    picked_families: Set[str] = set()
    sub_counts: Counter[str] = Counter()

    def _add(bucket: str, doc: VDRDoc) -> bool:
        if doc.doc_id in picked_ids or len(picked) >= max_targets:
            return False
        picked.append((bucket, doc))
        picked_ids.add(doc.doc_id)
        picked_families.add(_stem_family_key(doc.doc_id))
        sub_counts[doc.subfolder] += 1
        return True

    def _best_matching(
        candidates: Sequence[VDRDoc],
        name_pat: Optional[re.Pattern[str]],
        *,
        prefer_xlsx: bool = True,
        penalize_dumps: bool = True,
    ) -> Optional[VDRDoc]:
        scored: List[Tuple[float, str, VDRDoc]] = []
        for d in candidates:
            if d.doc_id in picked_ids:
                continue
            s = _score_doc_generic(d, name_pat, prefer_xlsx=prefer_xlsx, penalize_dumps=penalize_dumps)
            if _stem_family_key(d.doc_id) in picked_families:
                s -= 12.0
            scored.append((s, d.doc_id, d))
        if not scored:
            return None
        scored.sort(key=lambda x: (-x[0], x[1]))
        return scored[0][2]

    def _docs_in_prefix(prefix: str) -> List[VDRDoc]:
        return [d for d in repo.docs if _folder_prefix(d.doc_id) == prefix]

    def _docs_in_subcode(code: str) -> List[VDRDoc]:
        return [d for d in repo.docs if _sub_code(d.subfolder) == code]

    # --- Bucket A: Core Transaction Spine (3 slots from 2.x) ---
    spine_docs = _docs_in_prefix("2.")
    # Exclude huge full-length Disclosure Schedules/Merger Agreement bodies that are in Deal Spine Charter
    spine_non_master = [
        d for d in spine_docs
        if not (
            d.ext == ".docx"
            and len(d.text) > 120_000
            and any(k in d.doc_id.lower() for k in ("disclosure-schedule", "agreement-and-plan-of-merger"))
        )
    ] or spine_docs

    for bucket, pat in (
        ("2.x_retention_expense", _HIGH_SIGNAL_SPINE_EXPENSE_RE),
        ("2.x_net_debt_nwc", _HIGH_SIGNAL_SPINE_DEBT_RE),
        ("2.x_advisor_fee_bridge", _HIGH_SIGNAL_SPINE_ADVISOR_RE),
    ):
        cand = [d for d in spine_non_master if pat.search(d.doc_id.rsplit("/", 1)[-1])]
        chosen = _best_matching(cand or spine_non_master, pat, prefer_xlsx=True)
        if chosen is not None:
            _add(bucket, chosen)

    # --- Bucket B: Core Financial & QoE Bridges/Schedules (12 slots across 4.1..4.5, + overflow from 4.x) ---
    fin_target_slots = 12
    fin_added = 0
    core_fin_codes = ["4.1", "4.2", "4.3", "4.4", "4.5"]
    # Pass 1: Guarantee at least 2 slots from each 4.1..4.5 subfolder (up to 10 slots)
    for code in core_fin_codes:
        sub_docs = _docs_in_subcode(code)
        if not sub_docs:
            continue
        for _ in range(2):
            if fin_added >= fin_target_slots:
                break
            chosen = _best_matching(sub_docs, _HIGH_SIGNAL_FIN_NAME_RE, prefer_xlsx=True, penalize_dumps=True)
            if chosen is not None and _add(f"{code}_financial", chosen):
                fin_added += 1

    # Pass 2: Fill remaining financial slots across all 4.x subfolders respecting per-subfolder diversity
    all_fin_docs = _docs_in_prefix("4.")
    while fin_added < fin_target_slots:
        remaining = [d for d in all_fin_docs if d.doc_id not in picked_ids and sub_counts[d.subfolder] < 3]
        if not remaining:
            remaining = [d for d in all_fin_docs if d.doc_id not in picked_ids]
        if not remaining:
            break
        # Prefer subfolders with fewest picks so far, penalizing duplicate filename families
        remaining_scored = [
            (
                _score_doc_generic(d, _HIGH_SIGNAL_FIN_NAME_RE, prefer_xlsx=True, penalize_dumps=True)
                - sub_counts[d.subfolder] * 2.5
                - (12.0 if _stem_family_key(d.doc_id) in picked_families else 0.0),
                d.doc_id,
                d,
            )
            for d in remaining
        ]
        remaining_scored.sort(key=lambda x: (-x[0], x[1]))
        if not _add(f"{_sub_code(remaining_scored[0][2].subfolder)}_financial", remaining_scored[0][2]):
            break
        fin_added += 1

    # --- Bucket C: Material Commercial Agreements, Amendments & Concentration (6 slots across 6.x) ---
    comm_target_slots = 6
    comm_added = 0
    comm_docs = _docs_in_prefix("6.")
    comm_subcodes = sorted({_sub_code(d.subfolder) for d in comm_docs})

    # Prioritize distinct sub-buckets & contract archetypes (agreement/amendment/MFN/SLA/concentration)
    archetype_pats = [
        ("6.x_concentration", re.compile(r"(?:concentration|top[-_ ]?\d+|customer[-_ ]?summary|distributor[-_ ]?summary|revenue[-_ ]?by[-_ ]?cust)", re.IGNORECASE)),
        ("6.x_mfn_sla", re.compile(r"(?:mfn|most[-_ ]?favored|sla|service[-_ ]?level|credit|rebate|penalty|makegood|shortfall)", re.IGNORECASE)),
        ("6.x_amendment", re.compile(r"(?:amendment|addendum|side[-_ ]?letter|extension|renewal|rate[-_ ]?card|fee[-_ ]?sched|reservation|notice)", re.IGNORECASE)),
        ("6.x_master_agreement", re.compile(r"(?:master|distribution|carriage|affiliate|carriage[-_ ]?agreement|license[-_ ]?agreement|customer[-_ ]?agreement)", re.IGNORECASE)),
    ]
    for bname, apat in archetype_pats:
        if comm_added >= comm_target_slots:
            break
        cands = [d for d in comm_docs if d.doc_id not in picked_ids and apat.search(d.doc_id.rsplit("/", 1)[-1])]
        if cands:
            chosen = _best_matching(cands, _HIGH_SIGNAL_COMM_NAME_RE, prefer_xlsx=False, penalize_dumps=True)
            if chosen is not None and _add(bname, chosen):
                comm_added += 1

    # Ensure diversity across remaining 6.x subfolders
    for code in comm_subcodes:
        if comm_added >= comm_target_slots:
            break
        sub_docs = [d for d in _docs_in_subcode(code) if d.doc_id not in picked_ids]
        if not sub_docs or any(sub_counts[d.subfolder] >= 2 for d in sub_docs):
            continue
        chosen = _best_matching(sub_docs, _HIGH_SIGNAL_COMM_NAME_RE, prefer_xlsx=False, penalize_dumps=True)
        if chosen is not None and _add(f"{code}_commercial", chosen):
            comm_added += 1

    while comm_added < comm_target_slots:
        remaining = [d for d in comm_docs if d.doc_id not in picked_ids]
        if not remaining:
            break
        scored = [
            (
                _score_doc_generic(d, _HIGH_SIGNAL_COMM_NAME_RE, prefer_xlsx=False, penalize_dumps=True)
                - sub_counts[d.subfolder] * 2.0,
                d.doc_id,
                d,
            )
            for d in remaining
        ]
        scored.sort(key=lambda x: (-x[0], x[1]))
        if not _add(f"{_sub_code(scored[0][2].subfolder)}_commercial", scored[0][2]):
            break
        comm_added += 1

    # --- Bucket D: Cross-Domain Exposure Summaries (5 slots: 7.x, 13.x, 11.x, 14.x, 1.x) ---
    for bucket, prefix, _folder_re, kw_pat in _CROSS_DOMAIN_PATTERNS:
        if len(picked) >= max_targets:
            break
        dom_docs = [d for d in _docs_in_prefix(prefix) if d.doc_id not in picked_ids]
        if not dom_docs:
            continue
        # Prefer high-signal subfolders inside each domain when present
        preferred = [
            d for d in dom_docs
            if (
                (prefix == "7." and _sub_code(d.subfolder) == "7.2")
                or (prefix == "13." and _sub_code(d.subfolder) in ("13.1", "13.2"))
                or (prefix == "11." and _sub_code(d.subfolder) in ("11.2", "11.3", "11.4"))
                or (prefix == "1." and _sub_code(d.subfolder) in ("1.1", "1.3"))
            )
        ]
        pool = preferred or dom_docs
        prefer_xlsx = prefix in ("7.", "11.")
        chosen = _best_matching(pool, kw_pat, prefer_xlsx=prefer_xlsx, penalize_dumps=True)
        if chosen is not None:
            _add(bucket, chosen)

    # Backfill if any bucket was missing in a smaller VDR
    if len(picked) < max_targets:
        all_remaining = [
            (_score_doc_generic(d, _HIGH_SIGNAL_FIN_NAME_RE, prefer_xlsx=True, penalize_dumps=True) - sub_counts[d.subfolder] * 3.0, d.doc_id, d)
            for d in repo.docs
            if d.doc_id not in picked_ids
        ]
        all_remaining.sort(key=lambda x: (-x[0], x[1]))
        for _, _, d in all_remaining:
            if len(picked) >= max_targets:
                break
            _add(f"{_sub_code(d.subfolder)}_backfill", d)

    return picked[:max_targets]


# ---------- 2. $0 Pre-Joined Evidence Packet Builder ----------


def _render_rich_excel_packet(repo: VDRRepository, doc: VDRDoc, *, max_chars: int = _MAX_TARGET_PACKET_CHARS) -> str:
    """Include ALL sheets with headers, reconciliation/summary/footnote rows & numeric rows."""
    disk_path = repo.documents_dir / doc.rel_path
    sheets = doc.sheets
    if not sheets and disk_path.is_file() and doc.ext == ".xlsx":
        sheets = parse_xlsx_workbook(disk_path, max_rows_per_sheet=450)
        doc.sheets = sheets

    if not sheets:
        return _render_rich_text_packet(doc, max_chars=max_chars)

    header_line = f"PRIMARY DOCUMENT (EXCEL): `{doc.doc_id}` ({len(sheets)} sheet(s))"
    n_sheets = max(1, len(sheets))
    budget_per_sheet = max(900, (max_chars - len(header_line) - 200) // n_sheets)

    sections: List[str] = [header_line]
    for sh in sheets:
        sname = str(sh.get("name") or "Sheet")
        total_rows = int(sh.get("total_rows") or 0)
        total_cols = int(sh.get("total_cols") or 0)
        rows: List[List[str]] = sh.get("rows") or []
        hdrs = [h for h in (sh.get("headers") or []) if h]

        buf: List[str] = [f"\n=== Sheet `{sname}` ({total_rows} rows x {total_cols} cols) ==="]
        if hdrs:
            buf.append("Headers: " + " | ".join(hdrs[:16]))
        if sh.get("formula_errors"):
            buf.append("Formula Errors: " + ", ".join(sh["formula_errors"][:10]))

        # Select rows prioritizing:
        #   1. First 18 rows (headers + opening bridge/KPI block)
        #   2. Any summary/total/reconciliation/note/footnote/variance/reserve/adjustment row
        #   3. Last 6 rows (often totals/footnotes)
        #   4. Remaining numeric rows sequentially up to sheet budget
        selected_indices: Set[int] = set(range(min(18, len(rows))))
        for idx, r in enumerate(rows):
            if idx in selected_indices:
                continue
            joined = " | ".join(c for c in r if c)
            if _SUMMARY_ROW_RE.search(joined) or _RISK_LINE_RE.search(joined) or re.search(r"\b(?:normaliz|adjust|reported|footnote|basis|pct|%|margin|overstat|understat|delta|diff|gap|excl|incl|pending|disput|mfn|sla|cap)\b", joined, re.IGNORECASE):
                selected_indices.add(idx)
        for idx in range(max(0, len(rows) - 6), len(rows)):
            selected_indices.add(idx)

        # Format sequentially while respecting sheet char budget (expand with more rows if budget remains)
        ordered = sorted(selected_indices)
        used = sum(len(x) + 1 for x in buf)
        emitted: Set[int] = set()
        for r_idx in ordered:
            joined = " | ".join(str(c) for c in rows[r_idx] if str(c).strip())
            if not joined:
                continue
            line = f"R{r_idx + 1}: {joined[:320]}"
            if used + len(line) + 1 > budget_per_sheet and len(emitted) >= 8:
                continue
            buf.append(line)
            used += len(line) + 1
            emitted.add(r_idx)

        # If small sheet still has room, append remaining unselected rows sequentially
        if used < budget_per_sheet - 120:
            extras: List[str] = []
            for r_idx in range(len(rows)):
                if r_idx in emitted:
                    continue
                joined = " | ".join(str(c) for c in rows[r_idx] if str(c).strip())
                if not joined:
                    continue
                line = f"R{r_idx + 1}: {joined[:280]}"
                if used + len(line) + 1 > budget_per_sheet:
                    break
                extras.append(line)
                used += len(line) + 1
                emitted.add(r_idx)
            if extras:
                # Re-sort all emitted lines in row order for readability
                header_lines = [b for b in buf if not re.match(r"^R\d+:", b)]
                row_lines = [b for b in buf if re.match(r"^R\d+:", b)] + extras
                row_lines.sort(key=lambda ln: int(ln.split(":", 1)[0][1:]))
                buf = header_lines + row_lines

        # Add compact Python column sums when there are >12 numeric data rows
        raw_hdrs = sh.get("headers") or []
        if len(rows) > 12 and raw_hdrs:
            col_sums: Dict[str, float] = defaultdict(float)
            col_cnt: Dict[str, int] = defaultdict(int)
            for r in rows[1:]:
                for c_i, val in enumerate(r):
                    if c_i >= len(raw_hdrs) or not raw_hdrs[c_i]:
                        continue
                    s = str(val).replace("$", "").replace(",", "").strip()
                    neg = s.startswith("(") and s.endswith(")")
                    if neg:
                        s = "-" + s[1:-1]
                    try:
                        num = float(s)
                        col_sums[str(raw_hdrs[c_i])[:24]] += num
                        col_cnt[str(raw_hdrs[c_i])[:24]] += 1
                    except ValueError:
                        continue
            sums_fmt = [
                f"{k}={col_sums[k]:,.2f} ({col_cnt[k]} rows)"
                for k in col_sums
                if col_cnt[k] >= 3 and abs(col_sums[k]) > 0
            ]
            if sums_fmt:
                sline = "Python Col Sums (loaded rows): " + " ; ".join(sums_fmt[:6])
                if used + len(sline) < budget_per_sheet + 180:
                    buf.append(sline)

        sections.append("\n".join(buf))

    out = "\n".join(sections)
    if len(out) > max_chars:
        out = out[:max_chars] + "\n...[packet truncated]..."
    return out


def _render_rich_text_packet(doc: VDRDoc, *, max_chars: int = _MAX_TARGET_PACKET_CHARS) -> str:
    """Extract opening context + key operative/financial/table clauses sequentially."""
    hdr = f"PRIMARY DOCUMENT: `{doc.doc_id}` ({len(doc.lines)} lines)\n"
    budget = max(800, max_chars - len(hdr) - 80)
    if len(doc.text) <= budget:
        numbered = "\n".join(f"{i:>4}: {ln}" for i, ln in enumerate(doc.lines, 1) if ln.strip())
        return hdr + numbered[:budget]

    # Always keep opening lines (parties, recitals, exec summary / title / key definitions)
    keep_idx: Set[int] = set()
    used = 0
    head_cap = min(2800, budget // 3)
    for i, ln in enumerate(doc.lines):
        if used >= head_cap:
            break
        if ln.strip():
            keep_idx.add(i)
            used += len(ln) + 8

    # Pull high-signal operative/financial/risk lines with +/- 1 line context
    hits: List[Tuple[int, int]] = []
    for i, ln in enumerate(doc.lines):
        if i in keep_idx or not ln.strip():
            continue
        score = len(_OPERATIVE_LINE_RE.findall(ln))
        if "|" in ln:
            score += 1  # table row
        if score > 0:
            hits.append((score, i))
    hits.sort(key=lambda x: (-x[0], x[1]))

    for _, i in hits:
        if used >= budget - 200:
            break
        for j in (i - 1, i, i + 1):
            if 0 <= j < len(doc.lines) and j not in keep_idx and doc.lines[j].strip():
                ln_txt = doc.lines[j][:420]
                if used + len(ln_txt) + 8 > budget:
                    break
                keep_idx.add(j)
                used += len(ln_txt) + 8

    out_lines: List[str] = []
    prev = -2
    for i in sorted(keep_idx):
        if prev >= 0 and i > prev + 1:
            out_lines.append("  [...]")
        out_lines.append(f"{i + 1:>4}: {doc.lines[i][:420]}")
        prev = i
    body = "\n".join(out_lines)[:budget]
    return hdr + body


def _extract_autojoin_queries(doc: VDRDoc) -> Tuple[List[str], List[str]]:
    """Extract top rare entities, section/docket/contract refs, and stem tokens at $0."""
    sample = f"{doc.title}\n{doc.text[:16000]}"
    refs: List[str] = []
    for m in _REF_RE.finditer(sample):
        r = " ".join(m.group(1).split())
        if len(r) >= 7 and r not in refs:
            refs.append(r)
        if len(refs) >= 3:
            break

    ent_counts: Counter[str] = Counter()
    for m in _ENTITY_RE.finditer(sample):
        cand = " ".join(m.group(1).split()).strip(" .,-:")
        if cand in _GENERIC_ENTITY_STOPS or len(cand) < 5:
            continue
        if any(w in ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December") for w in cand.split()):
            continue
        ent_counts[cand] += 1

    # Top rare multi-word entities
    entities = [e for e, _ in ent_counts.most_common(5)]

    # High-signal filename stem keywords (generic)
    stem_toks = [
        t for t in _WORD_RE.findall(doc.doc_id.rsplit("/", 1)[-1].lower())
        if t not in _GENERIC_QUERY_STOPS and not t.isdigit() and len(t) >= 4
    ]
    queries: List[str] = []
    if entities:
        queries.append(entities[0])
    if len(entities) >= 2:
        queries.append(entities[1])
    if refs:
        queries.append(refs[0])
    if stem_toks:
        queries.append(" ".join(stem_toks[:3]))
    return list(dict.fromkeys(queries))[:4], entities[:3]


def _auto_join_corroboration(
    repo: VDRRepository,
    doc: VDRDoc,
    *,
    max_snippets: int = _MAX_CROSS_SNIPPETS,
    max_chars: int = _MAX_AUTOJOIN_CHARS,
) -> Tuple[str, List[str]]:
    """Run $0 cross-folder BM25 search + Disclosure Schedule lookup for corroboration."""
    queries, entities = _extract_autojoin_queries(doc)
    own_sub = doc.subfolder
    own_top = _folder_prefix(doc.doc_id)

    cross_hits: List[Dict[str, Any]] = []
    seen_ids: Set[str] = {doc.doc_id}

    for q in queries:
        hits = repo.search(q, k=6)
        # Prefer cross-top-folder hits first, then cross-subfolder hits
        hits.sort(
            key=lambda h: (
                0 if _folder_prefix(h["doc_id"]) != own_top else (1 if repo.docs_by_id.get(h["doc_id"], doc).subfolder != own_sub else 2),
                -float(h.get("score") or 0.0),
            )
        )
        for h in hits:
            hid = str(h["doc_id"])
            if hid in seen_ids or hid not in repo.docs_by_id:
                continue
            seen_ids.add(hid)
            cross_hits.append({**h, "query": q})
            break
        if len(cross_hits) >= max_snippets:
            break

    # Backfill if fewer than max_snippets
    if len(cross_hits) < max_snippets and queries:
        for h in repo.search(queries[0], k=10):
            hid = str(h["doc_id"])
            if hid in seen_ids or hid not in repo.docs_by_id:
                continue
            seen_ids.add(hid)
            cross_hits.append({**h, "query": queries[0]})
            if len(cross_hits) >= max_snippets:
                break

    parts: List[str] = []
    joined_ids: List[str] = []
    used = 0

    # Disclosure Schedule check ($0)
    ds_queries = entities[:2] or ([queries[0]] if queries else [])
    ds_lines: List[str] = []
    for dq in ds_queries[:2]:
        ds_txt = repo.check_disclosure(dq)
        if "NO matching entry" in ds_txt:
            ds_lines.append(f"- `{dq}`: No matching entry in indexed Disclosure Schedules.")
        else:
            ds_lines.append(ds_txt[:420])
            for e in repo.disclosure_index:
                if e.doc_id in repo.docs_by_id and e.doc_id not in joined_ids:
                    joined_ids.append(e.doc_id)
    if ds_lines:
        ds_block = "DISCLOSURE SCHEDULE CHECK:\n" + "\n".join(ds_lines)
        parts.append(ds_block[:800])
        used += len(parts[-1]) + 2

    if cross_hits:
        parts.append("CROSS-FOLDER CORROBORATING SNIPPETS ($0 AUTO-JOIN):")
        for h in cross_hits[:max_snippets]:
            hid = str(h["doc_id"])
            sline = int(h.get("start_line") or 1)
            cdoc = repo.docs_by_id[hid]
            # Grab a crisp 5-line window around start_line for verbatim quote grounding
            lo = max(0, sline - 2)
            hi = min(len(cdoc.lines), sline + 5)
            excerpt = " | ".join(ln.strip() for ln in cdoc.lines[lo:hi] if ln.strip())[:520]
            if not excerpt:
                excerpt = str(h.get("snippet") or "")[:400]
            block = f"- `{hid}` (line ~{sline}, match=`{h['query']}`): {excerpt}"
            if used + len(block) > max_chars and joined_ids:
                break
            parts.append(block)
            joined_ids.append(hid)
            used += len(block) + 1

    return "\n".join(parts)[:max_chars], joined_ids


def build_audit_packet(
    repo: VDRRepository,
    bucket: str,
    doc: VDRDoc,
    charter: DealSpineCharter,
) -> Tuple[str, Set[str]]:
    """Build one complete single-shot user prompt and return `(prompt_text, allowed_doc_ids)`."""
    if doc.ext == ".xlsx":
        primary_txt = _render_rich_excel_packet(repo, doc, max_chars=_MAX_TARGET_PACKET_CHARS)
    else:
        primary_txt = _render_rich_text_packet(doc, max_chars=_MAX_TARGET_PACKET_CHARS)

    auto_txt, joined_ids = _auto_join_corroboration(repo, doc)
    allowed_ids: Set[str] = {doc.doc_id} | set(joined_ids)

    sections = [
        f"AUDIT BUCKET: {bucket} | SUBFOLDER: {doc.subfolder}",
        "",
        "DEAL SPINE CHARTER:",
        charter.to_brief(),
        "",
        primary_txt,
    ]
    if auto_txt.strip():
        sections.extend(["", auto_txt])
    sections.extend(
        [
            "",
            "Audit this packet for ALL distinct material M&A red flags (and check overstatement vs. understatement direction carefully). Return ONLY valid JSON `{\"findings\": [...]}`.",
        ]
    )
    return "\n".join(sections), allowed_ids


# ---------- 3. Deal Spine Call (1 Single-Shot Call) ----------


def extract_deal_spine_single_shot(
    repo: VDRRepository,
    model: ModelCallable,
    task_instructions: str = "",
) -> Tuple[DealSpineCharter, AgentRunReport]:
    """Extract `DealSpineCharter` in EXACTLY 1 single-shot LLM call."""
    previews: List[str] = []
    for did in repo.spine_doc_ids[:8]:
        d = repo.docs_by_id.get(did)
        if d is None:
            continue
        if d.ext == ".xlsx":
            snip = _render_rich_excel_packet(repo, d, max_chars=1300)
        else:
            snip = _render_rich_text_packet(d, max_chars=1500)
        previews.append(snip)

    ds_lines = [
        f"- {e.schedule_id} ({e.doc_id}): {e.heading} | dollars={', '.join(e.dollar_figures[:3])}"
        for e in repo.disclosure_index[:20]
    ]
    user_msg = "\n".join(
        [
            f"CLIENT INSTRUCTIONS: {task_instructions or 'Comprehensive M&A red-flag due diligence review.'}",
            f"VDR SCALE: {len(repo.docs)} files across {len(repo.subfolder_digests)} subfolders.",
            "",
            "INDEXED DISCLOSURE SCHEDULES:",
            "\n".join(ds_lines) if ds_lines else "(none indexed)",
            "",
            "CORE TRANSACTION DOCUMENTS:",
            "\n\n".join(previews)[:10500],
        ]
    )
    msgs: List[ChatMessage] = [
        {"role": "system", "content": _SPINE_CHARTER_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    charter = DealSpineCharter(spine_docs_inspected=list(repo.spine_doc_ids[:6]))
    stopped = "completed"
    try:
        raw = model(msgs)
        obj = extract_json_dict(raw) or {}
        if obj:
            watch = obj.get("priority_watch_items")
            watch_list = [str(x) for x in watch if str(x).strip()][:12] if isinstance(watch, list) else []
            charter = DealSpineCharter(
                deal_name=str(obj.get("deal_name") or ""),
                buyer=str(obj.get("buyer") or ""),
                target=str(obj.get("target") or ""),
                structure=str(obj.get("structure") or ""),
                purchase_price_and_ev=str(obj.get("purchase_price_and_ev") or ""),
                net_debt_definition=str(obj.get("net_debt_definition") or ""),
                working_capital_definition=str(obj.get("working_capital_definition") or ""),
                transaction_expenses_definition=str(obj.get("transaction_expenses_definition") or ""),
                escrow_cap_and_survival=str(obj.get("escrow_cap_and_survival") or ""),
                closing_conditions_summary=str(obj.get("closing_conditions_summary") or ""),
                priority_watch_items=watch_list,
                spine_docs_inspected=list(repo.spine_doc_ids[:8]),
            )
        else:
            stopped = "invalid_json"
    except BudgetLimitReached:
        stopped = "budget_limit"
    except Exception as exc:
        stopped = f"error:{type(exc).__name__}"

    rep = AgentRunReport(
        agent_id="deal_spine_single_shot",
        role_title="Deal Spine Charter Extractor (Single-Shot)",
        assigned_subfolders=["(Core Deal Spine & Disclosure Schedules)"],
        doc_count=len(repo.spine_doc_ids[:8]),
        turns_used=1,
        docs_opened=list(repo.spine_doc_ids[:8]),
        excels_inspected=[d for d in repo.spine_doc_ids[:8] if d.endswith(".xlsx")],
        findings_submitted=0,
        stopped_reason=stopped,
        steps=[AgentStepLog(1, "extract_charter", {"deal_name": charter.deal_name}, charter.to_brief()[:220])],
    )
    return charter, rep


# ---------- 4. Single-Shot Packet Auditor & Orchestrator ----------


def _parse_single_shot_findings(
    raw: str,
    *,
    bucket: str,
    primary_doc_id: str,
    allowed_ids: Set[str],
    repo: VDRRepository,
) -> List[DealFinding]:
    obj = extract_json_dict(raw)
    if not obj:
        return []
    raw_items = obj.get("findings")
    if not isinstance(raw_items, list):
        return []

    parsed: List[DealFinding] = []
    for idx, item in enumerate(raw_items, 1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        status = str(item.get("status") or "confirmed_red_flag").strip()
        if status not in ("confirmed_red_flag", "cleared_non_issue"):
            status = "confirmed_red_flag"
        sev = str(item.get("severity") or "High").strip()
        if sev not in VALID_SEVERITIES:
            sev = "High"
        cat = str(item.get("category") or "Other").strip()
        if cat not in VALID_CATEGORIES:
            cat = "Other"

        grounded_docs = _ground_doc_list(item.get("support_docs"), allowed_ids, repo)
        # Keep only docs that exist in VDR and prefer packet docs
        grounded_docs = [d for d in grounded_docs if d in allowed_ids] or grounded_docs
        if not grounded_docs and primary_doc_id in repo.docs_by_id:
            grounded_docs = [primary_doc_id]

        verified_q = _ground_quotes(item.get("quotes"), list(dict.fromkeys(grounded_docs + list(allowed_ids))), repo)
        exp_txt = str(item.get("financial_exposure") or "").strip()
        exp_usd = _parse_usd(item.get("exposure_usd"), exp_txt)
        mkey = re.sub(r"[^a-z0-9]+", "-", str(item.get("matter_key") or title[:48]).lower()).strip("-")

        parsed.append(
            DealFinding(
                issue_id="",
                matter_key=mkey or f"ss-{bucket}-{idx}",
                title=title,
                category=cat,
                severity=sev,
                status=status,
                summary=str(item.get("summary") or "").strip(),
                financial_exposure=exp_txt,
                exposure_usd=exp_usd,
                disclosure_status=str(item.get("disclosure_status") or "").strip(),
                agreement_impact=str(item.get("agreement_impact") or "").strip(),
                support_docs=grounded_docs,
                verified_quotes=verified_q,
                recommended_action=str(item.get("recommended_action") or "").strip(),
                open_questions=str(item.get("open_questions") or "").strip(),
                source_agents=[f"single_shot:{bucket}"],
            )
        )
    return parsed


def run_single_shot_audit(
    documents_dir: str | Path,
    output_dir: str | Path,
    *,
    model: ModelCallable,
    config: Optional[DealTeamConfig] = None,
    task_instructions: str = "",
    report_filename: str = "red-flags-report.md",
    max_targets: int = _MAX_AUDIT_TARGETS,
    max_red_flags: int = 40,
    on_progress: Optional[Callable[[str], None]] = None,
    abort_if_latency_over_s: float = 0.0,
) -> DealTeamResult:
    """Run the lean `<= 28`-call single-shot M&A red-flag audit pass."""
    t_start = time.monotonic()
    cfg = config or DealTeamConfig(max_total_findings=max_red_flags)
    out_path = Path(output_dir).expanduser().resolve()
    capped_targets = max(1, min(max_targets, _MAX_TOTAL_SOLVER_CALLS - 1))

    def _log(msg: str) -> None:
        if on_progress is not None:
            on_progress(msg)

    # Phase 0: $0 Deal Map + Disclosure Index + Core Target Selection
    t0 = time.monotonic()
    repo = VDRRepository(documents_dir, config=cfg)
    map_stats = repo.build_deal_map()
    targets = select_core_audit_targets(repo, max_targets=capped_targets)
    phase0_s = round(time.monotonic() - t0, 2)
    _log(
        f"[Single-Shot Phase 0] Indexed {map_stats['total_docs']} docs, selected {len(targets)} core targets "
        f"(hard cap <= {_MAX_TOTAL_SOLVER_CALLS} calls total) in {phase0_s}s."
    )

    # Phase 1: 1 Single-Shot Deal Spine Charter call
    t_solver0 = time.monotonic()
    _log("[Single-Shot Call 1] Extracting Deal Spine Charter...")
    charter, spine_rep = extract_deal_spine_single_shot(repo, model, task_instructions=task_instructions)
    solver_calls = 1

    # Phase 2: $0 Pre-Join Packets + Concurrent Single-Shot Audit Calls
    packets: List[Tuple[int, str, VDRDoc, str, Set[str]]] = []
    for idx, (bucket, doc) in enumerate(targets, 1):
        prompt_txt, allowed_ids = build_audit_packet(repo, bucket, doc, charter)
        packets.append((idx, bucket, doc, prompt_txt, allowed_ids))

    call_lock = threading.Lock()
    abort_flag = threading.Event()
    per_call_latencies: List[float] = []
    workers = 1 if isinstance(model, ScriptedModel) else max(1, min(cfg.concurrency, len(packets)))
    _log(f"[Single-Shot Phase 2] Auditing {len(packets)} pre-joined packets (workers={workers})...")

    def _run_one(item: Tuple[int, str, VDRDoc, str, Set[str]]) -> Tuple[int, List[DealFinding], AgentRunReport, float]:
        idx, bucket, doc, prompt_txt, allowed_ids = item
        if abort_flag.is_set():
            return (
                idx,
                [],
                AgentRunReport(
                    agent_id=f"ss_{idx:02d}_{bucket}",
                    role_title=f"Single-Shot Auditor ({bucket})",
                    assigned_subfolders=[doc.subfolder],
                    doc_count=len(allowed_ids),
                    turns_used=0,
                    docs_opened=[doc.doc_id],
                    excels_inspected=[doc.doc_id] if doc.ext == ".xlsx" else [],
                    findings_submitted=0,
                    stopped_reason="aborted_latency",
                ),
                0.0,
            )

        msgs: List[ChatMessage] = [
            {"role": "system", "content": _SINGLE_SHOT_AUDIT_PROMPT},
            {"role": "user", "content": prompt_txt},
        ]
        ct0 = time.monotonic()
        stopped = "completed"
        found: List[DealFinding] = []
        raw_preview = ""
        try:
            raw = model(msgs)
            raw_preview = raw[:200]
            found = _parse_single_shot_findings(
                raw,
                bucket=bucket,
                primary_doc_id=doc.doc_id,
                allowed_ids=allowed_ids,
                repo=repo,
            )
            if not found and not extract_json_dict(raw):
                stopped = "invalid_json"
        except BudgetLimitReached:
            stopped = "budget_limit"
        except Exception as exc:
            stopped = f"error:{type(exc).__name__}"
        elapsed = time.monotonic() - ct0

        with call_lock:
            per_call_latencies.append(elapsed)
            if abort_if_latency_over_s > 0 and elapsed > abort_if_latency_over_s and not isinstance(model, ScriptedModel):
                abort_flag.set()

        rep = AgentRunReport(
            agent_id=f"ss_{idx:02d}_{bucket}",
            role_title=f"Single-Shot ({bucket})",
            assigned_subfolders=[doc.subfolder],
            doc_count=len(allowed_ids),
            turns_used=1,
            docs_opened=sorted(allowed_ids),
            excels_inspected=[d for d in sorted(allowed_ids) if d.endswith(".xlsx")],
            findings_submitted=len(found),
            stopped_reason=stopped,
            steps=[
                AgentStepLog(
                    1,
                    "single_shot_audit",
                    {"primary_doc": doc.doc_id, "packet_chars": len(prompt_txt), "elapsed_s": round(elapsed, 2)},
                    raw_preview,
                )
            ],
        )
        return idx, found, rep, elapsed

    results_by_idx: Dict[int, Tuple[List[DealFinding], AgentRunReport]] = {}
    if workers <= 1:
        for pkt in packets:
            idx, f_list, rep, el = _run_one(pkt)
            results_by_idx[idx] = (f_list, rep)
            solver_calls += rep.turns_used
            _log(f"  [{idx:>2}/{len(packets)}] {rep.role_title}: {len(f_list)} findings ({el:.1f}s, {rep.stopped_reason})")
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(_run_one, pkt): pkt[0] for pkt in packets}
            for fut in as_completed(futs):
                idx, f_list, rep, el = fut.result()
                results_by_idx[idx] = (f_list, rep)
                solver_calls += rep.turns_used
                _log(f"  [{idx:>2}/{len(packets)}] {rep.role_title}: {len(f_list)} findings ({el:.1f}s, {rep.stopped_reason})")

    raw_findings: List[DealFinding] = []
    audit_reports: List[AgentRunReport] = []
    for idx in sorted(results_by_idx):
        fl, rp = results_by_idx[idx]
        raw_findings.extend(fl)
        audit_reports.append(rp)

    solver_elapsed_s = round(time.monotonic() - t_solver0, 2)

    # Phase 3: $0 Canonical Deduplication & Report Rendering (ZERO extra LLM synthesis calls)
    red_flags, cleared_items = canonicalize_findings(
        raw_findings,
        jaccard_threshold=0.45,
        max_red_flags=max_red_flags,
    )
    all_reports = [spine_rep] + audit_reports
    avg_lat = round(sum(per_call_latencies) / float(max(1, len(per_call_latencies))), 2)
    max_lat = round(max(per_call_latencies), 2) if per_call_latencies else 0.0
    exec_note = (
        f"Single-shot due diligence pass executed **{solver_calls}** LLM calls "
        f"(1 Deal Spine call + {solver_calls - 1} pre-joined document-cluster audit calls, "
        f"0 multi-turn loops, 0 synthesis calls) in **{solver_elapsed_s:.1f}s** "
        f"(avg {avg_lat:.1f}s/call, max {max_lat:.1f}s/call)."
    )
    md_text = render_red_flags_report_markdown(
        charter,
        red_flags,
        cleared_items,
        audit_reports,
        executive_narrative=exec_note,
    )

    elapsed_s = round(time.monotonic() - t_start, 2)
    report_file = out_path / report_filename
    trace_file = out_path / "multiagent_trace.json"

    result = DealTeamResult(
        charter=charter,
        findings=red_flags,
        cleared_items=cleared_items,
        agent_reports=all_reports,
        report_markdown_path=str(report_file),
        trace_json_path=str(trace_file),
        stats={
            **map_stats,
            "mode": "single-shot",
            "phase0_seconds": phase0_s,
            "solver_calls_made": solver_calls,
            "solver_elapsed_seconds": solver_elapsed_s,
            "avg_call_latency_seconds": avg_lat,
            "max_call_latency_seconds": max_lat,
            "aborted_on_latency": abort_flag.is_set(),
            "targets_selected": len(targets),
            "raw_findings_submitted": len(raw_findings),
            "canonical_red_flags": len(red_flags),
            "cleared_items": len(cleared_items),
            "elapsed_seconds": elapsed_s,
        },
    )
    write_outputs(out_path, report_filename, md_text, result)
    _log(
        f"[Single-Shot Complete] {solver_calls} calls | {len(red_flags)} red flags "
        f"(from {len(raw_findings)} raw) | {solver_elapsed_s:.1f}s solver -> {report_file}"
    )
    return result
