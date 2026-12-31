"""Multi-Agent M&A Due Diligence Deal Team orchestration (`multiagent/agents.py`).

Three explicit agent tiers operating strictly within `multiagent`:
  1. `DealLeadAgent`          — Audits Core Deal Spine & Disclosure Schedules,
                                publishes the `DealSpineCharter`.
  2. `WorkstreamSpecialist`s  — Up to 7 concurrent domain associates, each owning
                                distinct subfolders, equipped with `search_vdr`,
                                `read_document`, `inspect_excel`,
                                `check_disclosure_schedule`, and `submit_finding`.
  3. `ManagingPartnerAgent`   — Canonicalizes cross-workstream findings by matter,
                                enforces zero-hallucination provenance, and drafts
                                the Executive Summary narrative.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import re
import time
from typing import Any, Callable, Collection, Dict, List, Optional, Sequence, Set, Tuple

from multiagent.corpus import VDRRepository, verify_quote_exact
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
    SubfolderDigest,
    WorkstreamSpec,
)

VALID_CATEGORIES = {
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
}
VALID_SEVERITIES = {"Critical", "High", "Medium", "Low"}
SEVERITY_RANK = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}

_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
_DOLLAR_PARSE_RE = re.compile(
    r"\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(billion|bn|b|million|mm|mn|m|thousand|k)?\b",
    re.IGNORECASE,
)
_STOP_TOKENS = {
    "the", "and", "for", "with", "from", "under", "into", "that", "this",
    "risk", "issue", "exposure", "material", "confirmed", "potential",
    "company", "meridian", "media", "group", "target", "agreement", "contract",
}


# ---------- 7 Canonical Specialist Seats on the Deal Team ----------

WORKSTREAM_SEATS: Tuple[WorkstreamSpec, ...] = (
    WorkstreamSpec(
        key="tax",
        agent_name="tax_agent",
        role_title="Tax & Transfer Pricing Associate",
        default_category="Tax",
        folder_regex=r"\btax\b|apportion|asc.?740|transfer.?pric|\birs\b",
        mandate=(
            "Audit ASC 740 tax provisions, uncertain tax positions (UTPs), open federal/state/foreign "
            "tax audits, apportionment/R&D credit exposures, Section 280G/382 limits, and unaccrued cash tax."
        ),
    ),
    WorkstreamSpec(
        key="ip_tech_privacy",
        agent_name="ip_privacy_agent",
        role_title="Content Rights, IP & Privacy/Cyber Associate",
        default_category="IP/Technology",
        folder_regex=r"content.?rights|film|television|\bip\b|intellectual|trademark|software|open.?source|privac|cyber|consumer|sanction",
        mandate=(
            "Audit film/TV library chain-of-title & co-financing participations, copyleft/LGPL/GPL "
            "open-source software contamination, data-retention/deletion failures, privacy/consumer "
            "compliance inquiries, and cybersecurity incidents."
        ),
    ),
    WorkstreamSpec(
        key="hr_env_insurance",
        agent_name="hr_env_ins_agent",
        role_title="HR/Benefits, Real Estate/Env & Insurance Associate",
        default_category="Employment/Labor",
        folder_regex=r"employ|labor|workforce|benefit|union|erisa|warn|real.?estate|facilit|environ|esa|permit|insur|tail|d-o|coverage",
        mandate=(
            "Audit cash retention pools vs. Merger Agreement caps, CoC severance, WARN/ERISA/union "
            "compliance, untransferred permits & Phase II ESA environmental liabilities, and D&O/E&O/PLL "
            "insurance exclusions or reservation-of-rights letters leaving known risks uninsured."
        ),
    ),
    WorkstreamSpec(
        key="litigation_regulatory",
        agent_name="litigation_reg_agent",
        role_title="Litigation, Antitrust & Regulatory Associate",
        default_category="Litigation",
        folder_regex=r"litig|claim|dispute|antitrust|mdl|regulat|broadcast|fcc|cma|government|inquir|settlement|legal.?hold",
        mandate=(
            "Audit active lawsuits, pleadings, damages/recoupment schedules, mediator proposals, "
            "antitrust MDLs, broadcast/FCC/agency notices of violation, liability cap carve-outs, "
            "and balance-sheet reserve gaps."
        ),
    ),
    WorkstreamSpec(
        key="financial_qoe",
        agent_name="fin_qoe_agent",
        role_title="Financial, QoE & Debt Associate",
        default_category="Financial/Valuation",
        folder_regex=r"financ|account|qoe|ebitda|oibda|working.?cap|debt|treasur|credit|forecast|kpi",
        mandate=(
            "Audit Adjusted OIBDA/EBITDA bridges & add-backs, non-paying accounts or inflated KPIs, "
            "unaccrued co-financing/success-fee/legal liabilities, Net Working Capital peg exclusions, "
            "and debt prepayment/covenant triggers."
        ),
    ),
    WorkstreamSpec(
        key="commercial_contracts",
        agent_name="commercial_agent",
        role_title="Commercial & Affiliate Contracts Associate",
        default_category="Contractual/Commercial",
        folder_regex=r"commerc|contract|distribut|affiliat|carriag|advertis|customer|vendor|supplier|revenue|pricing",
        mandate=(
            "Audit top affiliate/customer agreements for change-of-control / assignment / reservation-of-rights "
            "letters, MFN rate-reduction triggers, SLA credits, customer redemption/breakage terms, and "
            "exhausting contract ceilings."
        ),
    ),
    WorkstreamSpec(
        key="corporate_governance",
        agent_name="corp_gov_agent",
        role_title="Corporate, Governance & Transaction Associate",
        default_category="Corporate/Governance",
        folder_regex=r"corp|govern|board|organization|stockholder|voting|cap|securit|equity|transact|signing|merger",
        mandate=(
            "Audit entity/LLC governance consents (e.g. non-managing member supermajority thresholds), "
            "dormant subsidiaries, board & risk-committee minutes, stockholder demands, equity award "
            "acceleration, and Merger Agreement / SPA closing conditions & escrow gaps."
        ),
    ),
)


# ---------- Routing Subfolders to Specialist Seats ----------


def assign_subfolders_to_specialists(
    digests: Dict[str, SubfolderDigest],
    max_workstreams: int = 7,
) -> List[Tuple[WorkstreamSpec, List[SubfolderDigest]]]:
    """Partition all VDR subfolders across specialist seats so 0 folders are dropped."""
    buckets: Dict[str, List[SubfolderDigest]] = {s.key: [] for s in WORKSTREAM_SEATS}
    for sub_name, dig in sorted(digests.items()):
        matched_key: Optional[str] = None
        for seat in WORKSTREAM_SEATS:
            if re.search(seat.folder_regex, sub_name, re.IGNORECASE):
                matched_key = seat.key
                break
        if matched_key is None:
            matched_key = "corporate_governance"
        buckets[matched_key].append(dig)

    active = [(seat, buckets[seat.key]) for seat in WORKSTREAM_SEATS if buckets[seat.key]]
    if len(active) <= max_workstreams:
        return active

    # Merge smallest trailing buckets into corporate_governance if capped
    kept = active[:max_workstreams]
    overflow = active[max_workstreams:]
    for _, extra_digs in overflow:
        kept[-1][1].extend(extra_digs)
    return kept


# ---------- Agent 1: DealLeadAgent (Lead M&A Partner) ----------

_LEAD_SYSTEM_PROMPT = """You are the Lead M&A Partner directing a multi-agent due diligence team.
Inspect the Core Deal Spine documents and Disclosure Schedule summary, using tools if needed, then publish the Deal Spine Charter for your 7 workstream associates.

Respond at each turn with ONLY ONE valid JSON object:
1. Read a core document window:
   {"action": "read_document", "doc_id": "exact/path.docx", "start_line": 1}
2. Inspect an Excel bridge/schedule:
   {"action": "inspect_excel", "doc_id": "exact/path.xlsx", "sheet": null}
3. Publish the Deal Spine Charter (final turn):
   {
     "action": "publish_charter",
     "deal_name": "Project / Deal Name",
     "buyer": "Acquirer / Parent / Sponsor",
     "target": "Target Company & key subsidiaries",
     "structure": "Merger / 100% Stock Purchase / Recapitalization details",
     "purchase_price_and_ev": "Headline EV, equity value, per-share or multiple terms",
     "net_debt_definition": "How Indebtedness / Net Debt handles legal reserves, unpaid participations, debt-like items",
     "working_capital_definition": "Target NWC peg and what is excluded (e.g., legal/tax reserves)",
     "transaction_expenses_definition": "Treatment of retention bonuses, success fees, D&O tail, advisor fees",
     "escrow_cap_and_survival": "R&W survival (e.g. non-survival / public-style), escrow/holdback (or absence thereof), liability caps",
     "closing_conditions_summary": "Required stockholder/member approvals, regulatory & third-party consents",
     "priority_watch_items": ["Specific cross-workstream risks spotted in Spine & Disclosure Schedules"]
   }"""


def run_deal_lead_agent(
    repo: VDRRepository,
    lead_model: ModelCallable,
    config: DealTeamConfig,
    task_instructions: str = "",
) -> Tuple[DealSpineCharter, AgentRunReport]:
    """Run DealLeadAgent over the Core Deal Spine & Disclosure Schedules."""
    spine_previews: List[str] = []
    for did in repo.spine_doc_ids[:10]:
        doc = repo.docs_by_id.get(did)
        if doc is None:
            continue
        snippet = "\n".join(doc.lines[:35])[:1100]
        spine_previews.append(f"=== SPINE FILE: {did} ===\n{snippet}")

    ds_lines = [
        f"- {e.schedule_id} ({e.doc_id}): {e.heading} | entities={', '.join(e.entities[:5])} | dollars={', '.join(e.dollar_figures[:3])}"
        for e in repo.disclosure_index[:22]
    ]

    user_brief = "\n".join(
        [
            f"CLIENT INSTRUCTIONS: {task_instructions or 'Perform comprehensive red-flag due diligence review.'}",
            f"VDR SCALE: {len(repo.docs)} documents across {len(repo.subfolder_digests)} subfolders.",
            "",
            "INDEXED DISCLOSURE SCHEDULES:",
            "\n".join(ds_lines) if ds_lines else "(none indexed)",
            "",
            "CORE DEAL SPINE PREVIEWS:",
            "\n\n".join(spine_previews)[:11000],
            "",
            "Inspect 1-2 key Merger Agreement / LOI / Bridge windows if needed, then call `publish_charter`.",
        ]
    )

    messages: List[ChatMessage] = [
        {"role": "system", "content": _LEAD_SYSTEM_PROMPT},
        {"role": "user", "content": user_brief},
    ]

    docs_opened: List[str] = []
    excels_opened: List[str] = []
    steps: List[AgentStepLog] = []
    charter = DealSpineCharter(spine_docs_inspected=list(repo.spine_doc_ids[:6]))
    stopped = "turn_limit"
    turns_used = 0

    for turn in range(1, config.lead_max_turns + 1):
        turns_used = turn
        if turn == config.lead_max_turns and turn > 1:
            messages.append(
                {"role": "user", "content": "Final turn: emit `publish_charter` JSON now."}
            )
        try:
            raw = lead_model(messages)
        except BudgetLimitReached:
            stopped = "budget_limit"
            break

        messages.append({"role": "assistant", "content": raw})
        obj = extract_json_dict(raw)
        if not obj:
            messages.append(
                {"role": "user", "content": "Reply with ONLY ONE valid JSON object (`read_document`, `inspect_excel`, or `publish_charter`)."}
            )
            continue

        action = str(obj.get("action") or "").strip().lower()
        if action == "read_document":
            did = str(obj.get("doc_id") or "").strip()
            sline = int(obj.get("start_line") or 1)
            obs = repo.read_window(did, start_line=sline)
            if did in repo.docs_by_id and did not in docs_opened:
                docs_opened.append(did)
            steps.append(AgentStepLog(turn, action, {"doc_id": did, "start_line": sline}, obs[:240]))
            messages.append({"role": "user", "content": obs})

        elif action == "inspect_excel":
            did = str(obj.get("doc_id") or "").strip()
            sh = obj.get("sheet")
            obs = repo.inspect_excel(did, sheet=str(sh) if sh else None)
            if did in repo.docs_by_id and did not in excels_opened:
                excels_opened.append(did)
            steps.append(AgentStepLog(turn, action, {"doc_id": did, "sheet": sh}, obs[:240]))
            messages.append({"role": "user", "content": obs})

        elif action == "publish_charter" or "deal_name" in obj or "target" in obj:
            watch = obj.get("priority_watch_items")
            watch_list = [str(x) for x in watch if str(x).strip()] if isinstance(watch, list) else []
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
                spine_docs_inspected=docs_opened + excels_opened or list(repo.spine_doc_ids[:6]),
            )
            steps.append(AgentStepLog(turn, "publish_charter", {"deal_name": charter.deal_name}, "Charter published"))
            stopped = "completed"
            break
        else:
            messages.append({"role": "user", "content": "Unknown action. Call `publish_charter`."})

    report = AgentRunReport(
        agent_id="deal_lead_partner",
        role_title="Lead M&A Partner (Deal Spine & Charter)",
        assigned_subfolders=["(Core Deal Spine & Disclosure Schedules)"],
        doc_count=len(repo.spine_doc_ids),
        turns_used=turns_used,
        docs_opened=docs_opened,
        excels_inspected=excels_opened,
        findings_submitted=0,
        stopped_reason=stopped,
        steps=steps,
    )
    return charter, report


# ---------- Agents 2..8: WorkstreamSpecialistAgent (Parallel Domain Associates) ----------

_SPECIALIST_SYSTEM_PROMPT = """You are a specialized M&A due diligence associate on a Multi-Agent Deal Team.
You own the assigned VDR subfolders below. Your Structural Digest already summarizes every file in your subfolders so you know exactly where the highest-materiality risks hide.

At each turn respond with ONLY ONE valid JSON object — pick one tool:
1. Open & read a document window:
   {"action": "read_document", "doc_id": "exact/rel/path.docx", "start_line": 1}
2. Inspect an Excel workbook (sheets, headers, reconciliation rows, formula errors, and Python sums):
   {"action": "inspect_excel", "doc_id": "exact/rel/path.xlsx", "sheet": null}
3. Search across the entire VDR (use to cross-check reserves, contracts, insurance, or emails in other folders):
   {"action": "search_vdr", "query": "counterparty, contract ID, docket, or metric", "folder": null}
4. Check if an entity/matter is disclosed on the Disclosure Schedules:
   {"action": "check_disclosure_schedule", "query": "entity or schedule topic"}
5. Submit a substantiated finding (call multiple times across your turns for distinct red flags or cleared items):
   {
     "action": "submit_finding",
     "matter_key": "short-canonical-slug-e.g.-vistari-litigation-or-halcyon-cofinancing",
     "title": "Specific descriptive finding title with key metric",
     "status": "confirmed_red_flag" | "cleared_non_issue",
     "category": "Financial/Valuation" | "Contractual/Commercial" | "Litigation" | "Corporate/Governance" | "Tax" | "IP/Technology" | "Employment/Labor" | "Environmental/Regulatory" | "Insurance" | "Other",
     "severity": "Critical" | "High" | "Medium" | "Low",
     "summary": "Thorough evidence synthesis citing exact figures, clauses, reserve gaps, and cross-document links",
     "financial_exposure": "Exact dollar amount/range and Net Debt / OIBDA / Valuation impact",
     "exposure_usd": null,
     "disclosure_status": "Disclosed on Schedule X.Y, understated, or omitted from Disclosure Schedules",
     "agreement_impact": "Treatment under Net Debt, Working Capital, Transaction Expenses, caps, survival, or escrow",
     "support_docs": ["exact doc_ids you opened or retrieved"],
     "quotes": [{"doc_id": "exact/doc_id", "location": "Section / Sheet / Line", "quote": "exact verbatim quote copied from document"}],
     "recommended_action": "Concrete closing condition, special indemnity, dedicated escrow, or price reduction",
     "open_questions": "Remaining confirmatory items"
   }
6. Finish your workstream audit once you have submitted your domain's distinct findings:
   {"action": "finish_workstream", "summary": "Concise wrap-up"}

Rules:
- Read/inspect actual primary documents & Excel workbooks BEFORE calling `submit_finding` so your quotes and numbers are 100% verbatim and verified.
- Cover MULTIPLE distinct matters in your assigned subfolders (aim for 2-5 distinct material findings across your subfolders rather than spending all turns on 1 issue).
- Cite ONLY exact `doc_id`s from your brief or tool outputs — NEVER invent filenames."""


def _parse_usd(raw: Any, fallback_text: str = "") -> Optional[float]:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    for candidate in (str(raw or ""), fallback_text):
        m = _DOLLAR_PARSE_RE.search(candidate)
        if m and ("$" in candidate or m.group(2)):
            try:
                val = float(m.group(1).replace(",", ""))
            except ValueError:
                continue
            u = (m.group(2) or "").lower()
            if u in ("billion", "bn", "b"):
                return val * 1e9
            if u in ("million", "mm", "mn", "m"):
                return val * 1e6
            if u in ("thousand", "k"):
                return val * 1e3
            return val
    return None


def _ground_doc_list(
    raw_docs: Any,
    seen_docs: Set[str],
    repo: VDRRepository,
) -> List[str]:
    if not isinstance(raw_docs, list):
        return []
    by_base: Dict[str, List[str]] = {}
    for did in seen_docs:
        by_base.setdefault(did.rsplit("/", 1)[-1].lower(), []).append(did)

    grounded: List[str] = []
    for item in raw_docs:
        cand = str(item or "").strip().strip("`")
        if not cand:
            continue
        resolved: Optional[str] = None
        if cand in repo.docs_by_id and cand in seen_docs:
            resolved = cand
        elif cand in repo.docs_by_id:
            # Allow exact VDR path match even if seen via digest
            resolved = cand
        else:
            matches = by_base.get(cand.rsplit("/", 1)[-1].lower(), [])
            if len(matches) == 1:
                resolved = matches[0]
        if resolved and resolved not in grounded:
            grounded.append(resolved)
    return grounded


def _ground_quotes(
    raw_quotes: Any,
    allowed_docs: Sequence[str],
    repo: VDRRepository,
) -> List[Dict[str, str]]:
    if not isinstance(raw_quotes, list):
        return []
    verified: List[Dict[str, str]] = []
    for item in raw_quotes:
        if not isinstance(item, dict):
            continue
        did = str(item.get("doc_id") or "").strip().strip("`")
        q = str(item.get("quote") or "").strip()
        loc = str(item.get("location") or "").strip()
        if not q:
            continue
        resolved_list = _ground_doc_list([did], set(allowed_docs), repo)
        target_id = resolved_list[0] if resolved_list else ""
        if target_id and target_id in repo.docs_by_id:
            if verify_quote_exact(q, repo.docs_by_id[target_id].text):
                verified.append({"doc_id": target_id, "location": loc, "quote": q})
                continue
        # Check across other opened docs in case agent swapped two opened filenames
        for cand_id in allowed_docs:
            doc = repo.docs_by_id.get(cand_id)
            if doc and verify_quote_exact(q, doc.text):
                verified.append({"doc_id": cand_id, "location": loc, "quote": q})
                break
    return verified


_PINNED_FILES = "\n\nREAL FILES SEEN SO FAR (use only these exact doc_ids, or `search_vdr` for others): "


def _compact_specialist_messages(
    messages: List[ChatMessage], max_chars: int = 48000, doc_ids: Collection[str] = ()
) -> List[ChatMessage]:
    """Keep system + brief + latest turns verbatim while compacting older tool outputs to fit 24K ctx.

    The `doc_ids` that the cuts remove are added to the brief, the latest first, in at most a quarter of `max_chars`.
    Without them the model makes up file names.
    """
    total = sum(len(m.get("content", "")) for m in messages)
    if total <= max_chars or len(messages) <= 4:
        return messages
    before = "\n".join(m.get("content", "") for m in messages)
    seen = sorted((d for d in doc_ids if d in before), key=before.rfind, reverse=True)
    in_tools = "\n".join(m.get("content", "") for m in messages[2:])
    room = min(max_chars // 4, len(_PINNED_FILES) + sum(len(d) + 2 for d in seen if d in in_tools))
    max_chars -= room
    out: List[ChatMessage] = [dict(m) for m in messages]
    # First pass: compact older tool observations between brief (idx 1) and last 2 messages
    for i in range(2, max(2, len(out) - 2)):
        c = out[i].get("content", "")
        if out[i].get("role") == "user" and len(c) > 600:
            out[i]["content"] = c[:450] + "\n... [older tool output compacted for context budget]"
    total = sum(len(m.get("content", "")) for m in out)
    # Second pass if still huge (e.g. giant brief + giant latest read): trim brief tail slightly
    if total > max_chars and len(out[1].get("content", "")) > 14000:
        b = out[1]["content"]
        out[1]["content"] = b[:14000] + "\n... [digest trimmed for context budget]"
    total = sum(len(m.get("content", "")) for m in out)
    # Third pass: trim latest tool output if it alone exceeds remaining budget
    if total > max_chars and len(out) >= 3:
        excess = total - max_chars
        last_u = len(out) - 1 if out[-1].get("role") == "user" else len(out) - 2
        if last_u >= 2 and len(out[last_u].get("content", "")) > 1200:
            keep = max(1200, len(out[last_u]["content"]) - excess - 200)
            out[last_u]["content"] = out[last_u]["content"][:keep] + "\n... [truncated for context budget]"
    after = "\n".join(m.get("content", "") for m in out)
    pinned, left = "", room - len(_PINNED_FILES)
    for d in seen:
        if d not in after:
            if len(d) + 2 > left:
                break
            pinned += (", " if pinned else "") + d
            left -= len(d) + 2
    if pinned:
        out[1]["content"] += _PINNED_FILES + pinned
    return out


def run_workstream_specialist(
    seat: WorkstreamSpec,
    subfolders: Sequence[SubfolderDigest],
    charter: DealSpineCharter,
    repo: VDRRepository,
    specialist_model: ModelCallable,
    config: DealTeamConfig,
) -> Tuple[List[DealFinding], AgentRunReport]:
    """Run one domain specialist agent with VDR search, read, Excel, and Disclosure tools."""
    total_docs = sum(d.doc_count for d in subfolders)
    seen_docs: Set[str] = set()
    for d in subfolders:
        for hd in d.high_signal_docs:
            if hd in repo.docs_by_id:
                seen_docs.add(hd)

    # Include relevant email / board-minute breadcrumbs mentioning this domain's terms
    domain_breadcrumbs: List[str] = []
    for b_id in repo.breadcrumb_doc_ids:
        b_doc = repo.docs_by_id.get(b_id)
        if b_doc is None:
            continue
        if re.search(seat.folder_regex, f"{b_id} {b_doc.title}", re.IGNORECASE):
            seen_docs.add(b_id)
            first_subj = next((ln for ln in b_doc.lines[:8] if ln.lower().startswith("subject:")), b_doc.title)
            domain_breadcrumbs.append(f"- `{b_id}` ({first_subj[:120]})")
            if len(domain_breadcrumbs) >= 10:
                break

    digest_blob = "\n\n".join(d.digest_text for d in subfolders)
    if len(digest_blob) > 22000:
        per_sub = max(1200, 22000 // max(1, len(subfolders)))
        digest_blob = "\n\n".join(d.digest_text[:per_sub] for d in subfolders)

    brief_parts = [
        f"YOUR ROLE: {seat.role_title} (`{seat.agent_name}`)",
        f"WORKSTREAM MANDATE: {seat.mandate}",
        f"ASSIGNED SUBFOLDERS ({len(subfolders)} subfolders, {total_docs} files): {', '.join(d.subfolder for d in subfolders)}",
        "",
        "DEAL SPINE CHARTER (from Lead M&A Partner):",
        charter.to_brief(),
        "",
    ]
    if domain_breadcrumbs:
        brief_parts.append("RELEVANT EMAIL / PRESENTATION / MINUTES BREADCRUMBS:")
        brief_parts.extend(domain_breadcrumbs)
        brief_parts.append("")
    brief_parts.extend(
        [
            "SUBFOLDER STRUCTURAL & EXCEL DIGESTS ($0 full-folder scan):",
            digest_blob,
            "",
            "Begin by calling `read_document` or `inspect_excel` on the highest-priority files above, "
            "cross-check Disclosure Schedules / reserves, and call `submit_finding` for each distinct issue.",
        ]
    )

    messages: List[ChatMessage] = [
        {"role": "system", "content": _SPECIALIST_SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(brief_parts)},
    ]

    findings: List[DealFinding] = []
    docs_opened: List[str] = []
    excels_opened: List[str] = []
    steps: List[AgentStepLog] = []
    stopped = "turn_limit"
    turns_used = 0

    for turn in range(1, config.specialist_max_turns + 1):
        turns_used = turn
        if turn == config.specialist_max_turns and (docs_opened or excels_opened) and not findings:
            messages.append(
                {
                    "role": "user",
                    "content": "Final turn remaining: call `submit_finding` now for the most material issue you uncovered.",
                }
            )
        try:
            call_msgs = _compact_specialist_messages(messages, doc_ids=repo.docs_by_id)
            raw = specialist_model(call_msgs)
        except BudgetLimitReached:
            stopped = "budget_limit"
            break

        messages.append({"role": "assistant", "content": raw})
        obj = extract_json_dict(raw)
        if not obj:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Invalid JSON. Reply with ONE JSON object with `action` in "
                        "(`read_document`, `inspect_excel`, `search_vdr`, `check_disclosure_schedule`, "
                        "`submit_finding`, `finish_workstream`)."
                    ),
                }
            )
            continue

        action = str(obj.get("action") or "").strip().lower()

        if action == "read_document":
            did = str(obj.get("doc_id") or "").strip().strip("`")
            try:
                sline = max(1, int(obj.get("start_line") or 1))
            except (TypeError, ValueError):
                sline = 1
            obs = repo.read_window(did, start_line=sline)
            if did in repo.docs_by_id:
                seen_docs.add(did)
                if did not in docs_opened:
                    docs_opened.append(did)
            steps.append(AgentStepLog(turn, action, {"doc_id": did, "start_line": sline}, obs[:220]))
            messages.append({"role": "user", "content": obs})

        elif action == "inspect_excel":
            did = str(obj.get("doc_id") or "").strip().strip("`")
            sh = obj.get("sheet")
            sh_s = str(sh).strip() if isinstance(sh, str) and sh.strip() else None
            obs = repo.inspect_excel(did, sheet=sh_s)
            if did in repo.docs_by_id:
                seen_docs.add(did)
                if did not in excels_opened:
                    excels_opened.append(did)
            steps.append(AgentStepLog(turn, action, {"doc_id": did, "sheet": sh_s}, obs[:220]))
            messages.append({"role": "user", "content": obs})

        elif action == "search_vdr":
            q = str(obj.get("query") or "").strip()
            fld = obj.get("folder")
            fld_s = str(fld).strip() if isinstance(fld, str) and fld.strip() else None
            hits = repo.search(q, folder=fld_s, k=8)
            for h in hits:
                seen_docs.add(str(h["doc_id"]))
            if not hits:
                obs = f"VDR SEARCH (`{q}`): no matches."
            else:
                obs = "VDR SEARCH HITS:\n" + "\n".join(
                    f"- `{h['doc_id']}` (line {h['start_line']}, score={h['score']}): {h['snippet']}"
                    for h in hits
                )
            steps.append(AgentStepLog(turn, action, {"query": q, "folder": fld_s}, obs[:220]))
            messages.append({"role": "user", "content": obs})

        elif action == "check_disclosure_schedule":
            q = str(obj.get("query") or "").strip()
            obs = repo.check_disclosure(q)
            for ds in repo.disclosure_index:
                seen_docs.add(ds.doc_id)
            steps.append(AgentStepLog(turn, action, {"query": q}, obs[:220]))
            messages.append({"role": "user", "content": obs})

        elif action == "submit_finding":
            title = str(obj.get("title") or "").strip()
            status = str(obj.get("status") or "confirmed_red_flag").strip()
            if status not in ("confirmed_red_flag", "cleared_non_issue"):
                status = "confirmed_red_flag"
            sev = str(obj.get("severity") or "High").strip()
            if sev not in VALID_SEVERITIES:
                sev = "High"
            cat = str(obj.get("category") or seat.default_category).strip()
            if cat not in VALID_CATEGORIES:
                cat = seat.default_category

            opened_all = docs_opened + excels_opened
            grounded_docs = _ground_doc_list(obj.get("support_docs"), seen_docs, repo)
            verified_q = _ground_quotes(obj.get("quotes"), grounded_docs + opened_all, repo)
            # No real file was cited: a word-for-word quote from an opened file is proof too, but nothing else is.
            grounded_docs = grounded_docs or list(dict.fromkeys(q["doc_id"] for q in verified_q))
            if title and not grounded_docs:
                cited = obj.get("support_docs")
                cited = [str(d).strip().strip("`") for d in cited if str(d or "").strip()] if isinstance(cited, list) else []
                why = " ".join(repo.unknown_file(d) for d in cited[:3]) or "`support_docs` is empty."
                obs = f"NOT RECORDED: `{title}` cites no real file. {why} Cite a file you opened, with an exact quote, or drop this finding."
                steps.append(AgentStepLog(turn, action, {"title": title, "docs": 0, "verified_quotes": 0}, obs[:220]))
                messages.append({"role": "user", "content": obs})
                continue

            exp_txt = str(obj.get("financial_exposure") or "").strip()
            exp_usd = _parse_usd(obj.get("exposure_usd"), exp_txt)
            mkey = re.sub(r"[^a-z0-9]+", "-", str(obj.get("matter_key") or title[:45]).lower()).strip("-")

            if title and grounded_docs:
                findings.append(
                    DealFinding(
                        issue_id="",
                        matter_key=mkey or f"{seat.key}-{len(findings) + 1}",
                        title=title,
                        category=cat,
                        severity=sev,
                        status=status,
                        summary=str(obj.get("summary") or "").strip(),
                        financial_exposure=exp_txt,
                        exposure_usd=exp_usd,
                        disclosure_status=str(obj.get("disclosure_status") or "").strip(),
                        agreement_impact=str(obj.get("agreement_impact") or "").strip(),
                        support_docs=grounded_docs,
                        verified_quotes=verified_q,
                        recommended_action=str(obj.get("recommended_action") or "").strip(),
                        open_questions=str(obj.get("open_questions") or "").strip(),
                        source_agents=[seat.role_title],
                    )
                )
            steps.append(
                AgentStepLog(
                    turn,
                    action,
                    {"title": title, "docs": len(grounded_docs), "verified_quotes": len(verified_q)},
                    f"Submitted finding #{len(findings)}",
                )
            )
            if len(findings) >= config.max_findings_per_specialist:
                stopped = "max_findings"
                break
            rem = config.specialist_max_turns - turn
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"Finding #{len(findings)} recorded (`{title}`, {len(grounded_docs)} grounded docs, "
                        f"{len(verified_q)} verified quotes). {rem} turn(s) remaining — audit another distinct "
                        f"matter in your subfolders or call `finish_workstream`."
                    ),
                }
            )

        elif action == "finish_workstream":
            steps.append(AgentStepLog(turn, action, {}, str(obj.get("summary") or "Done")[:200]))
            stopped = "completed"
            break

        else:
            messages.append(
                {"role": "user", "content": f"Unknown action `{action}`. Use one of the 6 JSON actions."}
            )

    report = AgentRunReport(
        agent_id=seat.agent_name,
        role_title=seat.role_title,
        assigned_subfolders=[d.subfolder for d in subfolders],
        doc_count=total_docs,
        turns_used=turns_used,
        docs_opened=docs_opened,
        excels_inspected=excels_opened,
        findings_submitted=len(findings),
        stopped_reason=stopped,
        steps=steps,
    )
    return findings, report


# ---------- Agent 9: ManagingPartnerAgent (Canonical Merge, QA & Synthesis) ----------


def _matter_tokens(f: DealFinding) -> Set[str]:
    raw = f"{f.matter_key.replace('-', ' ')} {f.title}"
    return {t for t in _TOKEN_RE.findall(raw.lower()) if t not in _STOP_TOKENS}


def canonicalize_findings(
    raw_findings: Sequence[DealFinding],
    *,
    jaccard_threshold: float = 0.48,
    max_red_flags: int = 35,
) -> Tuple[List[DealFinding], List[DealFinding]]:
    """Deterministically merge cross-workstream hits on the same matter into 1 rich finding."""
    ordered = sorted(
        raw_findings,
        key=lambda f: (
            1 if f.status == "confirmed_red_flag" else 0,
            SEVERITY_RANK.get(f.severity, 0),
            float(f.exposure_usd or 0.0),
            len(f.verified_quotes),
            len(f.summary),
        ),
        reverse=True,
    )

    merged: List[DealFinding] = []
    merged_toks: List[Set[str]] = []

    for f in ordered:
        if not f.support_docs:
            continue
        toks = _matter_tokens(f)
        match_idx: Optional[int] = None

        for idx, ex in enumerate(merged):
            if ex.status != f.status:
                continue
            if ex.matter_key and ex.matter_key == f.matter_key:
                match_idx = idx
                break
            union = toks | merged_toks[idx]
            sim = (len(toks & merged_toks[idx]) / float(len(union))) if union else 0.0
            shared_docs = set(ex.support_docs) & set(f.support_docs)
            if sim >= jaccard_threshold or (sim >= 0.30 and len(shared_docs) >= 1):
                match_idx = idx
                break

        if match_idx is None:
            merged.append(
                DealFinding(
                    issue_id="",
                    matter_key=f.matter_key,
                    title=f.title,
                    category=f.category,
                    severity=f.severity,
                    status=f.status,
                    summary=f.summary,
                    financial_exposure=f.financial_exposure,
                    exposure_usd=f.exposure_usd,
                    disclosure_status=f.disclosure_status,
                    agreement_impact=f.agreement_impact,
                    support_docs=list(f.support_docs),
                    verified_quotes=list(f.verified_quotes),
                    recommended_action=f.recommended_action,
                    open_questions=f.open_questions,
                    source_agents=list(f.source_agents),
                )
            )
            merged_toks.append(toks)
        else:
            tgt = merged[match_idx]
            merged_toks[match_idx] |= toks
            for d in f.support_docs:
                if d not in tgt.support_docs:
                    tgt.support_docs.append(d)
            seen_q = {(q.get("doc_id"), q.get("quote")) for q in tgt.verified_quotes}
            for q in f.verified_quotes:
                qk = (q.get("doc_id"), q.get("quote"))
                if qk not in seen_q:
                    tgt.verified_quotes.append(q)
                    seen_q.add(qk)
            for ag in f.source_agents:
                if ag not in tgt.source_agents:
                    tgt.source_agents.append(ag)
            if f.summary and f.summary not in tgt.summary and len(tgt.summary) < 2200:
                tgt.summary = f"{tgt.summary} [Cross-workstream note: {f.summary}]"
            if not tgt.disclosure_status and f.disclosure_status:
                tgt.disclosure_status = f.disclosure_status
            if not tgt.agreement_impact and f.agreement_impact:
                tgt.agreement_impact = f.agreement_impact
            if (f.exposure_usd or 0.0) > (tgt.exposure_usd or 0.0):
                tgt.exposure_usd = f.exposure_usd
                if f.financial_exposure:
                    tgt.financial_exposure = f.financial_exposure

    red_flags = [f for f in merged if f.status == "confirmed_red_flag"][:max_red_flags]
    cleared = [f for f in merged if f.status == "cleared_non_issue"]

    for i, rf in enumerate(red_flags, 1):
        rf.issue_id = f"RF-{i:02d}"
    for i, cl in enumerate(cleared, 1):
        cl.issue_id = f"CL-{i:02d}"

    return red_flags, cleared


_PARTNER_SYSTEM_PROMPT = """You are the Managing M&A Partner writing the Executive Summary synthesis for the Investment Committee based strictly on your team's verified Findings Register and Deal Spine Charter.

Return ONLY valid JSON:
{
  "executive_narrative": "2-3 concise paragraphs highlighting the top transaction-shaping red flags, aggregate unaccrued/unescrowed financial exposure, key Net Debt / Working Capital / consent implications, and recommended pre-signing/closing protections (using ONLY facts and filenames present in the register)."
}"""


def run_managing_partner_synthesis(
    charter: DealSpineCharter,
    red_flags: Sequence[DealFinding],
    partner_model: ModelCallable,
) -> Tuple[str, AgentRunReport]:
    """Run ManagingPartnerAgent to draft the Executive Summary narrative."""
    if not red_flags:
        rep = AgentRunReport(
            agent_id="managing_partner",
            role_title="Managing M&A Partner (Synthesis & QA)",
            assigned_subfolders=["(All Workstreams)"],
            doc_count=0,
            turns_used=0,
            docs_opened=[],
            excels_inspected=[],
            findings_submitted=0,
            stopped_reason="no_findings",
        )
        return "", rep

    register_lines = [
        f"- [{f.issue_id}] ({f.severity} | {f.category}) {f.title} | Exposure: {f.financial_exposure} | Docs: {', '.join(f.support_docs[:3])}"
        for f in red_flags[:25]
    ]
    messages: List[ChatMessage] = [
        {"role": "system", "content": _PARTNER_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"DEAL SPINE CHARTER:\n{charter.to_brief()}\n\n"
                f"CANONICAL VERIFIED RED FLAGS ({len(red_flags)}):\n" + "\n".join(register_lines)
            ),
        },
    ]
    narrative = ""
    stopped = "completed"
    try:
        raw = partner_model(messages)
        obj = extract_json_dict(raw)
        if obj and isinstance(obj.get("executive_narrative"), str):
            narrative = obj["executive_narrative"].strip()
    except BudgetLimitReached:
        stopped = "budget_limit"

    rep = AgentRunReport(
        agent_id="managing_partner",
        role_title="Managing M&A Partner (Canonical Synthesis & QA)",
        assigned_subfolders=["(Cross-Workstream Canonicalization & QA)"],
        doc_count=sum(len(f.support_docs) for f in red_flags),
        turns_used=1,
        docs_opened=[],
        excels_inspected=[],
        findings_submitted=len(red_flags),
        stopped_reason=stopped,
        steps=[AgentStepLog(1, "synthesize_executive_summary", {"red_flags": len(red_flags)}, narrative[:220])],
    )
    return narrative, rep


# ---------- Top-Level Deal Team Orchestrator ----------


def run_deal_team(
    documents_dir: str | Path,
    output_dir: str | Path,
    *,
    lead_model: ModelCallable,
    specialist_model: Optional[ModelCallable] = None,
    partner_model: Optional[ModelCallable] = None,
    config: Optional[DealTeamConfig] = None,
    task_instructions: str = "",
    report_filename: str = "red-flags-report.md",
    on_progress: Optional[Callable[[str], None]] = None,
) -> DealTeamResult:
    """Execute the full Multi-Agent M&A Due Diligence Deal Team on `documents_dir`."""
    t_start = time.monotonic()
    cfg = config or DealTeamConfig()
    spec_lm = specialist_model or lead_model
    part_lm = partner_model or lead_model
    out_path = Path(output_dir).expanduser().resolve()

    def _log(msg: str) -> None:
        if on_progress is not None:
            on_progress(msg)

    # Phase 0: $0 VDR Load + Deal Map + Subfolder Structural Compression
    _log("[Phase 0] Building $0 VDR Deal Map, Disclosure Index & Subfolder Digests...")
    t0 = time.monotonic()
    repo = VDRRepository(documents_dir, config=cfg)
    map_stats = repo.build_deal_map()
    phase0_s = round(time.monotonic() - t0, 2)
    _log(
        f"[Phase 0] Indexed {map_stats['total_docs']} docs across {map_stats['subfolders']} subfolders "
        f"({map_stats['compression_ratio']}x compression, {map_stats['disclosure_schedules_indexed']} schedules) in {phase0_s}s"
    )

    # Phase 1: DealLeadAgent
    _log("[Agent 1 — Lead M&A Partner] Extracting Deal Spine Charter...")
    charter, lead_report = run_deal_lead_agent(
        repo,
        lead_model,
        cfg,
        task_instructions=task_instructions,
    )

    # Phase 2: Parallel WorkstreamSpecialistAgents
    assignments = assign_subfolders_to_specialists(
        repo.subfolder_digests,
        max_workstreams=cfg.max_workstreams,
    )
    workers = 1 if isinstance(spec_lm, ScriptedModel) else max(1, min(cfg.concurrency, len(assignments)))
    _log(f"[Agents 2..{len(assignments) + 1}] Dispatching {len(assignments)} Workstream Specialists (workers={workers})...")

    raw_findings: List[DealFinding] = []
    spec_reports: List[AgentRunReport] = []

    if workers <= 1 or len(assignments) <= 1:
        for seat, subs in assignments:
            f_list, rep = run_workstream_specialist(seat, subs, charter, repo, spec_lm, cfg)
            raw_findings.extend(f_list)
            spec_reports.append(rep)
            _log(f"  -> {seat.role_title}: {len(f_list)} findings ({rep.turns_used} turns)")
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            fut_map = {
                pool.submit(run_workstream_specialist, seat, subs, charter, repo, spec_lm, cfg): seat.key
                for seat, subs in assignments
            }
            by_key: Dict[str, Tuple[List[DealFinding], AgentRunReport]] = {}
            for fut in as_completed(fut_map):
                key = fut_map[fut]
                f_list, rep = fut.result()
                by_key[key] = (f_list, rep)
                _log(f"  -> {rep.role_title}: {len(f_list)} findings ({rep.turns_used} turns)")
            for seat, _ in assignments:
                if seat.key in by_key:
                    f_list, rep = by_key[seat.key]
                    raw_findings.extend(f_list)
                    spec_reports.append(rep)

    # Phase 3: ManagingPartnerAgent (Canonical Merge + QA + Synthesis)
    _log(f"[Managing Partner] Canonicalizing {len(raw_findings)} raw findings across workstreams...")
    red_flags, cleared_items = canonicalize_findings(
        raw_findings,
        jaccard_threshold=cfg.dedup_jaccard,
        max_red_flags=cfg.max_total_findings,
    )
    exec_narrative, partner_report = run_managing_partner_synthesis(charter, red_flags, part_lm)

    all_reports = [lead_report] + spec_reports + [partner_report]
    md_text = render_red_flags_report_markdown(
        charter,
        red_flags,
        cleared_items,
        spec_reports,
        executive_narrative=exec_narrative,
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
            "phase0_seconds": phase0_s,
            "raw_findings_submitted": len(raw_findings),
            "canonical_red_flags": len(red_flags),
            "cleared_items": len(cleared_items),
            "total_agent_turns": sum(r.turns_used for r in all_reports),
            "elapsed_seconds": elapsed_s,
        },
    )
    write_outputs(out_path, report_filename, md_text, result)
    _log(f"[Complete] Wrote {report_file} ({len(red_flags)} canonical red flags) in {elapsed_s}s.")
    return result
