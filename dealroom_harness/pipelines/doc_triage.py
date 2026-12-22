"""Pipeline 3: Document risk triage with $0 Hop-0 trigger filter and verbatim quote verification."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from dealroom_harness.data import verify_quote_in_text
from dealroom_harness.llm import LM, OutputTruncated, ScriptedLM, _resolve_base_url, split_thinking
from dealroom_harness.types import DealBaselineCard, DocRecord, LMCallable, Message, TriageCard

SMALL_ROOM_THRESHOLD = 50
VALID_CLASSIFICATIONS = {
    "candidate_red_flag",
    "cross_check_needed",
    "cleared_non_issue",
    "routine",
    "unknown",
}

# $0 Hop-0 trigger filter used for large VDRs (> 50 docs).
_RISK_TRIGGER_RE = re.compile(
    r"\b(?:"
    r"change[- ]of[- ]control|anti[- ]assignment|novation|non[- ]assignable|"
    r"consent\s+(?:required|of)|prepayment(?:\s+premium|\s+penalty)?|"
    r"mandatory\s+prepayment|notice\s+of\s+violation|\bnov\b|violation|"
    r"enforcement\s+action|civil\s+penalt|gradual\s+(?:release|contamination)|"
    r"key\s+exclusion|pollution\s+(?:exclusion|liability)|safe\s+harbor|"
    r"nlrb|union|collective\s+bargaining|undertaking|discrepancy|"
    r"reconciliation\s+note|unreconciled|expir(?:e|ed|es|ing|ation)|"
    r"untransferred|pending\s+transfer|dormant|litigation|lawsuit|damages|"
    r"personal\s+injury|severance|termination\s+for\s+convenience|"
    r"vapor\s+intrusion|asbestos|erisa|indemnit|default|breach|cease\s+and\s+desist"
    r")\b",
    re.IGNORECASE,
)

_TRIAGE_SYSTEM_PROMPT = """You are an M&A due diligence triage analyst. Review the document excerpt against the Deal Baseline Card and extract notable items.

Return ONLY valid JSON of the form:
{
  "items": [
    {
      "classification": "candidate_red_flag" | "cross_check_needed" | "cleared_non_issue" | "routine",
      "risk_category": "Financial/Valuation" | "Environmental/Regulatory" | "Contractual/Commercial" | "Employment/Labor" | "Insurance" | "Litigation" | "Corporate/Governance" | "IP/Technology" | "Tax" | "Other",
      "title": "Short descriptive title",
      "entities": ["Entity or regulator names"],
      "numbers": ["Exact dollar amounts, percentages, dates, IDs"],
      "location": "Section / Sheet / Row reference",
      "verbatim_quote": "Exact contiguous quote copied verbatim from the excerpt",
      "reason": "Brief explanation of why this classification applies"
    }
  ]
}

Classification rules (both recall and distractor precision matter):
- "candidate_red_flag": Material legal, financial, regulatory, environmental, labor, insurance, or litigation risk, omission, violation, uninsured exposure, or mismatch.
- "cross_check_needed": A clause, permit, lease, debt term, contract ceiling, or figure that must be verified against another document or the Deal Baseline Card.
- "cleared_non_issue": Superficially notable item that is NOT a material red flag — e.g., timely regulatory permit renewals, standard commercial termination-for-convenience (TFC) clauses, automatic copyright vesting for internal employee-created software, or normal appraisal ages.
- "routine": Boilerplate or harmless background facts (emit sparingly, or omit).

Every item MUST copy a verbatim_quote directly from the provided excerpt without paraphrasing."""

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def _extract_json_items(raw: str) -> Optional[List[Dict[str, Any]]]:
    if not raw or not raw.strip():
        return None
    _, visible = split_thinking(raw)
    text = visible.strip() if visible.strip() else raw.strip()
    candidates = [text]
    for m in _FENCE_RE.finditer(text):
        candidates.insert(0, m.group(1).strip())
    obj_start, obj_end = text.find("{"), text.rfind("}")
    if obj_start != -1 and obj_end > obj_start:
        candidates.append(text[obj_start : obj_end + 1])
    arr_start, arr_end = text.find("["), text.rfind("]")
    if arr_start != -1 and arr_end > arr_start:
        candidates.append(text[arr_start : arr_end + 1])

    for cand in candidates:
        try:
            parsed = json.loads(cand)
        except (ValueError, TypeError):
            continue
        if isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
            return [x for x in parsed["items"] if isinstance(x, dict)]
        if isinstance(parsed, list):
            return [x for x in parsed if isinstance(x, dict)]
    return None


def _baseline_summary(baseline: DealBaselineCard) -> str:
    lines: List[str] = []
    if baseline.deal_name:
        lines.append(f"Deal: {baseline.deal_name}")
    if baseline.buyer:
        lines.append(f"Buyer: {baseline.buyer}")
    if baseline.target:
        lines.append(f"Target: {baseline.target}")
    if baseline.subsidiaries:
        lines.append(f"Subsidiaries: {', '.join(baseline.subsidiaries[:8])}")
    if baseline.structure:
        lines.append(f"Structure: {baseline.structure}")
    if baseline.enterprise_value:
        lines.append(f"EV: {baseline.enterprise_value} ({baseline.valuation_multiple})")
    if baseline.net_debt_definition:
        lines.append(f"Net Debt Def: {baseline.net_debt_definition[:280]}")
    if baseline.transaction_expense_definition:
        lines.append(f"Txn Expense Def: {baseline.transaction_expense_definition[:280]}")
    if baseline.holdback_and_survival:
        lines.append(f"Holdback/Survival: {baseline.holdback_and_survival[:240]}")
    if baseline.headline_claims:
        lines.append("Headline Claims: " + " | ".join(baseline.headline_claims[:6]))
    return "\n".join(lines) or "(No Deal Baseline Card details available.)"


def _split_windows(
    text: str,
    *,
    max_chars: int = 8000,
    overlap: int = 400,
    max_windows: int = 6,
) -> List[str]:
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    windows: List[str] = []
    pos = 0
    n = len(text)
    while pos < n and len(windows) < max_windows:
        end = min(n, pos + max_chars)
        if end < n:
            nl = text.rfind("\n", pos + max_chars // 2, end)
            if nl != -1:
                end = nl
        windows.append(text[pos:end])
        if end >= n:
            break
        pos = max(pos + 1, end - overlap)
    return windows


def _select_trigger_windows(
    text: str,
    *,
    context_chars: int = 450,
    max_window_chars: int = 6000,
    max_windows: int = 4,
) -> List[str]:
    if not text:
        return []
    spans: List[Tuple[int, int]] = []
    for m in _RISK_TRIGGER_RE.finditer(text):
        lo = max(0, m.start() - context_chars)
        hi = min(len(text), m.end() + context_chars)
        if spans and lo <= spans[-1][1] + 200:
            prev_lo, prev_hi = spans[-1]
            if hi - prev_lo <= max_window_chars:
                spans[-1] = (prev_lo, max(prev_hi, hi))
                continue
        spans.append((lo, hi))
        if len(spans) >= 40:
            break
    if not spans:
        return []

    windows: List[str] = []
    cur_parts: List[str] = []
    cur_len = 0
    for lo, hi in spans:
        seg = text[lo:hi].strip()
        if not seg:
            continue
        if cur_parts and cur_len + len(seg) > max_window_chars:
            windows.append("\n[...]\n".join(cur_parts))
            if len(windows) >= max_windows:
                return windows
            cur_parts = [seg]
            cur_len = len(seg)
        else:
            cur_parts.append(seg)
            cur_len += len(seg)
    if cur_parts and len(windows) < max_windows:
        windows.append("\n[...]\n".join(cur_parts))
    return windows


def _as_str_list(val: Any) -> List[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    return [str(val).strip()] if str(val).strip() else []


def _triage_no_think_enabled() -> bool:
    raw = os.environ.get("DEALROOM_TRIAGE_NO_THINK", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _prepare_triage_lm(lm: LMCallable) -> LMCallable:
    """Disable API-level reasoning tokens during bulk doc_triage when supported.

    Qwen3 on vLLM respects `/no_think` in the system prompt, whereas Fireworks
    serverless reasoning models (e.g. `deepseek-v4p1-flash`) ignore `/no_think`
    and require `"reasoning_effort": "none"` to avoid truncating at max_tokens.
    """
    if not _triage_no_think_enabled() or not isinstance(lm, LM):
        return lm
    if lm.reasoning_effort is not None:
        return lm
    override = os.environ.get("DEALROOM_TRIAGE_REASONING_EFFORT", "").strip()
    if override:
        return lm.with_reasoning_effort(override)
    base_url = _resolve_base_url().lower()
    if "fireworks.ai" in base_url:
        return lm.with_reasoning_effort("none")
    return lm


def _default_concurrency(lm: LMCallable, override: Optional[int] = None) -> int:
    if isinstance(lm, ScriptedLM):
        return 1
    if override is not None:
        return max(1, int(override))
    raw = os.environ.get("DEALROOM_CONCURRENCY", "6").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 6


def triage_document(
    doc: DocRecord,
    baseline: DealBaselineCard,
    lm: LMCallable,
    *,
    _use_trigger_filter: bool = False,
) -> List[TriageCard]:
    """Triage one document into quote-verified TriageCards.

    Never raises on malformed, empty, or truncated LM responses.
    """
    if not doc.text or not doc.text.strip():
        return []

    if _use_trigger_filter:
        windows = _select_trigger_windows(doc.text)
        if not windows:
            return []
    else:
        windows = _split_windows(doc.text, max_windows=12)

    base_txt = _baseline_summary(baseline)
    sys_prompt = _TRIAGE_SYSTEM_PROMPT + ("\n/no_think" if _triage_no_think_enabled() else "")
    cards: List[TriageCard] = []
    seen_keys: Set[Tuple[str, str, str]] = set()

    triage_lm = _prepare_triage_lm(lm)
    for win_idx, excerpt in enumerate(windows, start=1):
        label = (
            f"Document: {doc.doc_id} (type={doc.doc_type}, window {win_idx}/{len(windows)})"
            if len(windows) > 1
            else f"Document: {doc.doc_id} (type={doc.doc_type})"
        )
        messages: List[Message] = [
            {"role": "system", "content": sys_prompt},
            {
                "role": "user",
                "content": (
                    f"## Deal Baseline Card\n{base_txt}\n\n"
                    f"## {label}\n{excerpt}"
                ),
            },
        ]

        raw = ""
        try:
            raw = triage_lm(messages)
        except OutputTruncated as exc:
            raw = exc.text or ""
        except Exception:
            continue

        items = _extract_json_items(raw)
        if not items:
            continue

        for item in items:
            raw_cls = str(item.get("classification") or "unknown").strip().lower()
            classification = raw_cls if raw_cls in VALID_CLASSIFICATIONS else "unknown"
            title = str(item.get("title") or "").strip()
            quote = str(item.get("verbatim_quote") or "").strip()
            key = (classification, title.lower(), quote[:80].lower())
            if key in seen_keys:
                continue
            seen_keys.add(key)

            q_ok = verify_quote_in_text(quote, doc.text) if quote else False
            cards.append(
                TriageCard(
                    doc_id=doc.doc_id,
                    classification=classification,
                    risk_category=str(item.get("risk_category") or "Other").strip(),
                    title=title,
                    entities=_as_str_list(item.get("entities")),
                    numbers=_as_str_list(item.get("numbers")),
                    location=str(item.get("location") or "").strip(),
                    verbatim_quote=quote,
                    quote_verified=q_ok,
                    reason=str(item.get("reason") or "").strip(),
                )
            )
    return cards


def select_triage_candidates(
    docs: List[DocRecord],
    *,
    use_trigger_filter: Optional[bool] = None,
    max_windows_per_doc: int = 4,
    input_usd_per_mtok: float = 0.15,
    output_usd_per_mtok: float = 0.60,
    est_output_tokens_per_window: int = 350,
) -> Dict[str, Any]:
    """$0 Hop-0 scan & cost estimator returning candidate docs, windows, and triggers."""
    apply_filter = (len(docs) > SMALL_ROOM_THRESHOLD) if use_trigger_filter is None else use_trigger_filter
    candidates: List[Dict[str, Any]] = []
    skipped_routine = 0
    total_windows = 0
    total_input_tokens = 0
    total_output_tokens = 0

    for doc in docs:
        if not doc.text or not doc.text.strip():
            skipped_routine += 1
            continue
        if apply_filter:
            windows = _select_trigger_windows(doc.text, max_windows=max_windows_per_doc)
            if not windows:
                skipped_routine += 1
                continue
            triggers = sorted({m.group(0).lower() for m in _RISK_TRIGGER_RE.finditer(doc.text)})[:8]
        else:
            windows = _split_windows(doc.text, max_windows=max_windows_per_doc)
            triggers = sorted({m.group(0).lower() for m in _RISK_TRIGGER_RE.finditer(doc.text)})[:8]

        in_toks = sum((len(w) + 3) // 4 + 320 for w in windows)  # prompt overhead ~320 tokens/win
        out_toks = len(windows) * est_output_tokens_per_window
        est_usd = (in_toks / 1_000_000.0) * input_usd_per_mtok + (out_toks / 1_000_000.0) * output_usd_per_mtok

        total_windows += len(windows)
        total_input_tokens += in_toks
        total_output_tokens += out_toks
        candidates.append(
            {
                "doc_id": doc.doc_id,
                "doc_type": doc.doc_type,
                "is_anchor": doc.is_anchor,
                "windows": len(windows),
                "triggers": triggers,
                "est_input_tokens": in_toks,
                "est_output_tokens": out_toks,
                "est_usd": round(est_usd, 6),
            }
        )

    total_est_usd = (
        (total_input_tokens / 1_000_000.0) * input_usd_per_mtok
        + (total_output_tokens / 1_000_000.0) * output_usd_per_mtok
    )
    return {
        "total_docs": len(docs),
        "use_trigger_filter": apply_filter,
        "candidate_count": len(candidates),
        "skipped_routine_count": skipped_routine,
        "total_windows": total_windows,
        "est_input_tokens": total_input_tokens,
        "est_output_tokens": total_output_tokens,
        "est_usd": round(total_est_usd, 4),
        "candidates": candidates,
    }


def triage_batch(
    docs: List[DocRecord],
    baseline: DealBaselineCard,
    lm: LMCallable,
    *,
    use_trigger_filter: bool = True,
) -> Tuple[List[TriageCard], int]:
    """Triage a bounded batch of documents sequentially inside one activity/worker slot."""
    cards: List[TriageCard] = []
    processed = 0
    for doc in docs:
        cards.extend(triage_document(doc, baseline, lm, _use_trigger_filter=use_trigger_filter))
        processed += 1
    return cards, processed


def triage_room(
    docs: List[DocRecord],
    baseline: DealBaselineCard,
    lm: LMCallable,
    *,
    max_workers: Optional[int] = None,
) -> List[TriageCard]:
    """Triage all documents in a data room.

    Small rooms (<= 50 docs): scans every document completely.
    Large VDRs (> 50 docs): applies $0 Hop-0 regex trigger filter before calling `lm`.
    Uses ThreadPoolExecutor concurrency (DEALROOM_CONCURRENCY, default 6) for real LMs
    so vLLM continuous batching utilizes the GPU while preserving deterministic order.
    """
    use_trigger = len(docs) > SMALL_ROOM_THRESHOLD
    workers = _default_concurrency(lm, max_workers)
    if workers <= 1 or len(docs) <= 1:
        all_cards: List[TriageCard] = []
        for doc in docs:
            all_cards.extend(
                triage_document(doc, baseline, lm, _use_trigger_filter=use_trigger)
            )
        return all_cards

    def _run_one(d: DocRecord) -> List[TriageCard]:
        return triage_document(d, baseline, lm, _use_trigger_filter=use_trigger)

    all_cards = []
    with ThreadPoolExecutor(max_workers=min(workers, len(docs))) as pool:
        for doc_cards in pool.map(_run_one, docs):
            all_cards.extend(doc_cards)
    return all_cards
