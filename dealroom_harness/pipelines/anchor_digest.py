"""Pipeline 2: Governing-document Deal Baseline Card and VDR Folder Digest."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from dealroom_harness.llm import OutputTruncated, split_thinking
from dealroom_harness.types import DealBaselineCard, DocRecord, LMCallable, Message

_ANCHOR_SYSTEM_PROMPT = """You are an M&A due diligence analyst extracting a factual Deal Baseline Card from governing data room documents and task instructions.

Return ONLY valid JSON with these exact keys (use "" for missing strings and [] for missing lists):
{
  "deal_name": "",
  "buyer": "",
  "buyer_recipients": "",
  "buyer_counsel": "",
  "target": "",
  "subsidiaries": [],
  "structure": "",
  "enterprise_value": "",
  "valuation_multiple": "",
  "net_debt_definition": "",
  "transaction_expense_definition": "",
  "holdback_and_survival": "",
  "headline_claims": [],
  "scheduled_approvals_or_disclosures": [],
  "raw_summary": ""
}

Rules:
- Copy exact party names, entity types, dollar figures, multiples, percentages, survival periods, and definitions directly from the provided text.
- buyer_counsel and buyer_recipients MUST be the BUYER's legal counsel and deal team (often named in the Task Instructions or LOI buyer section) — NEVER put the seller's or target's counsel here.
- holdback_and_survival MUST capture the LOI's indemnification escrow/holdback percentage and general vs. fundamental/environmental/tax survival periods — NEVER equity ownership percentages.
- net_debt_definition and transaction_expense_definition should copy the exact LOI definition wording (noting whether prepayment premiums or change-of-control severance are included or omitted).
- Never invent or infer figures not present in the excerpts.
- Keep headline_claims focused on management representations (revenue, reported & adjusted EBITDA, itemized add-backs, top-customer concentration %, capex, employees, insurance, litigation) that should be cross-checked against supporting documents."""

_FOLDER_SYSTEM_PROMPT = """You are an M&A due diligence analyst writing a concise factual VDR folder digest.
Summarize the folder in <= 400 words covering:
1. Document types and counts present
2. Key legal entities, counterparties, regulators, and contract/permit/docket IDs
3. Material obligations, dates, dollar amounts, and potential red flags or anomalies warranting cross-check
Be strictly factual and grounded in the excerpts provided."""

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)

# Notice sections name each side's lawyers, e.g. "If to the Buyer: ... With a copy to: <firm>".
_BUYER_NOTICE_RE = re.compile(
    r"\bIf to (?:the )?(?:Buyer|Parent|Purchaser|Acquir[eo]r)\b[^\n:]{0,120}:(?P<body>.{0,1500}?)(?=\bIf to\b|\Z)",
    re.DOTALL | re.IGNORECASE,
)
_COPY_TO_COUNSEL_RE = re.compile(
    r"with a copy\b[^\n:]{0,120}:\s*(?P<firm>[^\n]{2,90}?\b(?:LLP|L\.L\.P\.|PLLC|LLC|P\.C\.|PC)(?![A-Za-z]))(?P<rest>.*)",
    re.DOTALL | re.IGNORECASE,
)
_ATTENTION_RE = re.compile(r"\b(?:Attn|Attention)\.?:\s*([^\n]{2,120})", re.IGNORECASE)


def find_buyer_counsel(docs: List[DocRecord]) -> str:
    """Return the buyer's law firm (and contact) from a deal document's notice section, or ""."""
    for doc in docs:
        for notice in _BUYER_NOTICE_RE.finditer(doc.text or ""):
            copy = _COPY_TO_COUNSEL_RE.search(notice.group("body"))
            if copy is None:
                continue
            firm = copy.group("firm").strip()
            contact = _ATTENTION_RE.search(copy.group("rest"))
            return f"{firm} ({contact.group(1).strip()})" if contact else firm
    return ""


def _resolve_buyer_counsel(extracted: str, anchors: List[DocRecord], task_instructions: str) -> str:
    """Prefer the notice section over the model, which only sees the start of each document."""
    from_notice = find_buyer_counsel(anchors)
    if not from_notice:
        return extracted
    firm = from_notice.split(" (", 1)[0].lower()
    if firm in extracted.lower():
        return extracted  # same firm, possibly with more contact names
    named = extracted.split("(", 1)[0].strip().lower()
    if named and named in (task_instructions or "").lower():
        return extracted  # the task itself names the counsel
    return from_notice


def _extract_json_object(raw: str) -> Optional[Dict[str, Any]]:
    if not raw or not raw.strip():
        return None
    _, visible = split_thinking(raw)
    text = visible.strip() if visible.strip() else raw.strip()
    candidates = [text]
    for m in _FENCE_RE.finditer(text):
        candidates.insert(0, m.group(1).strip())
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except (ValueError, TypeError):
            continue
    return None


def _as_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, (list, tuple)):
        return "; ".join(str(x).strip() for x in val if str(x).strip())
    return str(val).strip()


def _as_str_list(val: Any) -> List[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str):
        return [val.strip()] if val.strip() else []
    return [str(val).strip()]


def _select_anchor_docs(docs: List[DocRecord], max_docs: int = 8) -> List[DocRecord]:
    anchors = [d for d in docs if d.is_anchor]
    if not anchors:
        anchors = docs[:3]
    return anchors[:max_docs]


def _build_anchor_context(
    anchors: List[DocRecord],
    manifest: Dict[str, Any],
    *,
    task_instructions: str = "",
    per_doc_chars: int = 6500,
    total_chars: int = 28000,
) -> str:
    parts: List[str] = []
    used = 0
    if task_instructions and task_instructions.strip():
        clipped_inst = task_instructions.strip()[:3000]
        parts.append("## Task Instructions (Buyer / Counsel / Deliverable Context)\n" + clipped_inst)
        used += len(clipped_inst)
    compact_md = str((manifest or {}).get("compact_markdown") or "").strip()
    if compact_md:
        clipped_md = compact_md[:5000]
        parts.append("## Data Room Manifest\n" + clipped_md)
        used += len(clipped_md)

    for doc in anchors:
        if used >= total_chars:
            break
        remaining = total_chars - used
        take = min(per_doc_chars, remaining)
        excerpt = (doc.text or "")[:take]
        if len(doc.text or "") > take:
            excerpt += "\n[... excerpt truncated ...]"
        block = f"## Anchor Document: {doc.doc_id} (type={doc.doc_type})\n{excerpt}"
        parts.append(block)
        used += len(block)
    return "\n\n".join(parts)


def build_anchor_digest(
    docs: List[DocRecord],
    manifest: Dict[str, Any],
    lm: LMCallable,
    *,
    task_instructions: str = "",
) -> DealBaselineCard:
    """Extract a structured DealBaselineCard from anchor documents, manifest, and task instructions.

    Never raises on malformed, empty, or truncated LM responses.
    """
    anchors = _select_anchor_docs(docs)
    anchor_ids = [d.doc_id for d in anchors]
    context = _build_anchor_context(anchors, manifest, task_instructions=task_instructions)

    messages: List[Message] = [
        {"role": "system", "content": _ANCHOR_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "Extract the Deal Baseline Card from the manifest and anchor documents below.\n\n"
                + context
            ),
        },
    ]

    raw = ""
    truncated = False
    try:
        raw = lm(messages)
    except OutputTruncated as exc:
        truncated = True
        raw = exc.text or ""
    except Exception as exc:
        return DealBaselineCard(
            anchor_docs_used=anchor_ids,
            raw_summary=f"Anchor digest failed safely: {type(exc).__name__}: {exc}",
        )

    data = _extract_json_object(raw)
    if data is None and hasattr(lm, "with_reasoning_effort"):
        # Retry once with reasoning disabled so reasoning models (e.g. Fireworks deepseek-v4p1-flash)
        # do not exhaust max_tokens on internal thinking before emitting the baseline JSON.
        try:
            retry_lm = lm.with_reasoning_effort("none")
            retry_messages: List[Message] = [
                {
                    "role": "system",
                    "content": _ANCHOR_SYSTEM_PROMPT
                    + "\nRespond immediately with ONLY the raw JSON object (no preamble, no markdown).\n/no_think",
                },
                messages[1],
            ]
            retry_raw = retry_lm(retry_messages)
            retry_data = _extract_json_object(retry_raw)
            if retry_data is not None:
                data = retry_data
                raw = retry_raw
                truncated = False
        except OutputTruncated as exc:
            retry_data = _extract_json_object(exc.text or "")
            if retry_data is not None:
                data = retry_data
                raw = exc.text or ""
                truncated = False
        except Exception:
            pass

    if data is None:
        fallback = (raw or "").strip()[:1200]
        if truncated and fallback:
            fallback = "[TRUNCATED] " + fallback
        return DealBaselineCard(
            anchor_docs_used=anchor_ids,
            raw_summary=fallback or "Anchor digest returned no parseable JSON.",
        )

    return DealBaselineCard(
        deal_name=_as_str(data.get("deal_name")),
        buyer=_as_str(data.get("buyer")),
        buyer_recipients=_as_str(data.get("buyer_recipients")),
        buyer_counsel=_resolve_buyer_counsel(
            _as_str(data.get("buyer_counsel")), anchors, task_instructions
        ),
        target=_as_str(data.get("target")),
        subsidiaries=_as_str_list(data.get("subsidiaries")),
        structure=_as_str(data.get("structure")),
        enterprise_value=_as_str(data.get("enterprise_value")),
        valuation_multiple=_as_str(data.get("valuation_multiple")),
        net_debt_definition=_as_str(data.get("net_debt_definition")),
        transaction_expense_definition=_as_str(data.get("transaction_expense_definition")),
        holdback_and_survival=_as_str(data.get("holdback_and_survival")),
        headline_claims=_as_str_list(data.get("headline_claims")),
        scheduled_approvals_or_disclosures=_as_str_list(
            data.get("scheduled_approvals_or_disclosures")
        ),
        anchor_docs_used=anchor_ids,
        raw_summary=_as_str(data.get("raw_summary")),
    )


def _matches_folder(rel_path: str, folder: str) -> bool:
    norm = folder.strip().strip("/").lower()
    if not norm or norm in (".", "(root)"):
        return "/" not in rel_path
    rp = rel_path.lower()
    return rp == norm or rp.startswith(norm + "/")


def build_folder_digest(
    docs: List[DocRecord],
    folder: str,
    lm: LMCallable,
) -> str:
    """Build a bounded (<= ~400 word) digest for one VDR folder.

    Never raises on malformed, empty, or truncated LM responses.
    """
    matched = [d for d in docs if _matches_folder(d.rel_path, folder)]
    if not matched:
        return f"No documents found in folder '{folder}'."

    inventory_lines: List[str] = [f"Folder: {folder} ({len(matched)} documents)"]
    excerpt_blocks: List[str] = []
    budget = 12000
    used = 0
    for d in matched[:40]:
        inventory_lines.append(f"- {d.rel_path} ({d.doc_type}, {len(d.lines)} lines)")
        if used < budget and d.text:
            take = min(600, budget - used)
            snippet = d.text[:take]
            excerpt_blocks.append(f"### {d.rel_path}\n{snippet}")
            used += len(snippet)
    if len(matched) > 40:
        inventory_lines.append(f"- ... ({len(matched) - 40} additional files omitted)")

    user_content = "\n".join(inventory_lines)
    if excerpt_blocks:
        user_content += "\n\n## Sample Excerpts\n" + "\n\n".join(excerpt_blocks)

    messages: List[Message] = [
        {"role": "system", "content": _FOLDER_SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]

    try:
        out = lm(messages)
        return (out or "").strip() or f"Folder '{folder}' ({len(matched)} docs): empty LM digest."
    except OutputTruncated as exc:
        text = (exc.text or "").strip()
        return (text[:1600] + " [truncated]") if text else f"Folder '{folder}' digest truncated."
    except Exception as exc:
        return (
            f"Folder '{folder}' ({len(matched)} docs) digest fallback "
            f"({type(exc).__name__}): {', '.join(d.rel_path for d in matched[:10])}"
        )
