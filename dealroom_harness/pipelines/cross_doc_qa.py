"""Pipeline 4: Bounded 3-hop cross-document discrepancy and omission verifier."""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from dealroom_harness.data import verify_quote_in_text
from tools.file_numbers import FileNumbers, of_paths
from dealroom_harness.llm import OutputTruncated, split_thinking
from dealroom_harness.types import (
    DealBaselineCard,
    DocRecord,
    DocWindow,
    FindingRecord,
    LMCallable,
    Message,
    SearchResult,
    TriageCard,
)

VALID_STATUSES = {"confirmed_red_flag", "cleared_non_issue", "unsubstantiated"}
VALID_SEVERITIES = {"Critical", "High", "Medium", "Low"}

_QA_SYSTEM_PROMPT = """You are a senior M&A due diligence attorney performing cross-document verification.

At each turn respond with ONLY ONE valid JSON object — choose one action:
1. Search the data room:
   {"action": "search", "query": "specific terms, IDs, or clauses"}
2. Read a document window (1-indexed start_line):
   {"action": "read", "file": 177, "start_line": 1}
3. Conclude your verification:
   {
     "action": "conclude",
     "title": "Concise finding title",
     "status": "confirmed_red_flag" | "cleared_non_issue" | "unsubstantiated",
     "category": "Financial/Valuation" | "Environmental/Regulatory" | "Contractual/Commercial" | "Employment/Labor" | "Insurance" | "Litigation" | "Corporate/Governance" | "IP/Technology" | "Tax" | "Other",
     "severity": "Critical" | "High" | "Medium" | "Low",
     "summary": "Evidence-grounded synthesis cross-referencing conflicting or confirming documents",
     "financial_exposure": "Quantified dollar/range and valuation/net-debt impact",
     "exposure_usd": null,
     "support_docs": [177, 42],
     "quotes": [{"file": 177, "location": "Section/Row", "quote": "exact verbatim quote"}],
     "recommended_action": "Concrete pre-signing deliverable, closing condition, escrow, indemnity, or price adjustment",
     "open_questions": "Any unresolved item requiring management/counsel confirmation"
   }

Rules:
- Every file has a number, shown as "File 177: path". In the JSON fields `file` and `support_docs` use the number. Cite ONLY files you actually retrieved via search or read in this session.
- In the prose `summary`, write file names exactly as shown (NEVER invent, shorten, or abbreviate `.docx`/`.xlsx`/`.pdf` filenames).
- Copy verbatim quotes exactly from retrieved text.
- Cross-check governing LOI definitions (Net Debt, Transaction Expenses, Holdback/Survival) against debt prepayment premiums, change-of-control severance, and unreserved liabilities, and cross-check insurance exclusions against known environmental/litigation reports.
- Sum ALL individual executive/contract dollar amounts (do not stop at the first two entries), itemize individual EBITDA add-backs and top-10 customer concentration figures when present, and preserve exact case/docket numbers, statutory/FAR citations, prepayment premium percentages/amounts, asset age vs. useful life comparisons, and explicit Closing-condition recommendations.
- Classify material issues (>$500K exposure, regulatory/permit violations, uninsured environmental liabilities, change-of-control triggers, omitted labor/ERISA compliance violations) as "Critical" or "High".
- Mark harmless distractors (timely renewals, standard commercial TFC clauses, automatic copyright vesting, normal appraisals) as "cleared_non_issue" rather than red flags."""

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def _repair_json(text: str) -> str:
    """Escape stray quotes and raw line breaks inside strings, and drop trailing commas.

    Models often quote a term inside a string without escaping it: {"summary": "the state ("CDPHE") said"}.
    A quote is treated as closing its string only if what follows is valid JSON punctuation there.
    """
    out: List[str] = []
    stack: List[str] = []
    in_str = False
    is_key = False
    expect_key = False
    i, n = 0, len(text)

    def _next(pos: int) -> int:
        while pos < n and text[pos] in " \t\r\n":
            pos += 1
        return pos

    while i < n:
        ch = text[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                out.append(text[i : i + 2])
                i += 2
                continue
            if ch == '"':
                k = _next(i + 1)
                after = text[k] if k < n else ""
                if is_key:
                    closes = after == ":"
                elif after == ",":
                    m = _next(k + 1)
                    follow = text[m] if m < n else ""
                    if stack and stack[-1] == "{":
                        closes = follow in ('"', "}", "")
                    else:
                        closes = follow in ('"', "{", "[", "]", "") or follow.isdigit()
                else:
                    closes = after in ("}", "]", "")
                if closes:
                    in_str = False
                    out.append(ch)
                else:
                    out.append('\\"')
            elif ch == "\n":
                out.append("\\n")
            elif ch == "\t":
                out.append("\\t")
            elif ch != "\r":
                out.append(ch)
        elif ch == '"':
            in_str = True
            is_key = expect_key
            out.append(ch)
        elif ch == "," and _next(i + 1) < n and text[_next(i + 1)] in "}]":
            pass  # trailing comma
        else:
            if ch in "{[":
                stack.append(ch)
                expect_key = ch == "{"
            elif ch in "}]":
                if stack:
                    stack.pop()
                expect_key = False
            elif ch == ":":
                expect_key = False
            elif ch == ",":
                expect_key = bool(stack) and stack[-1] == "{"
            out.append(ch)
        i += 1
    return "".join(out)


def _extract_json_obj(raw: str) -> Optional[Dict[str, Any]]:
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

    # Every candidate is tried as written before any repair is attempted.
    for fix in (lambda c: c, _repair_json):
        for cand in candidates:
            try:
                obj = json.loads(fix(cand))
                if isinstance(obj, dict):
                    return obj
            except (ValueError, TypeError):
                continue
    return None


_RETRY_WAIT_SECONDS = 3.0
_BAD_JSON_PROMPT = (
    "Your last reply was not valid JSON. Send the same content again as ONE valid JSON object and nothing else. "
    "Escape every double quote inside a string value."
)


def _is_transient(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout, ConnectionError, http.client.HTTPException)):
        return True
    return isinstance(exc, RuntimeError) and bool(
        re.search(r"LLM network error|LLM HTTP (?:429|5\d\d)\b", str(exc))
    )


def _call_lm(lm: LMCallable, messages: List[Message]) -> str:
    """Call the model, retrying once after a timeout or connection problem."""
    try:
        return lm(messages) or ""
    except Exception as exc:
        if not _is_transient(exc):
            raise
        print(f"[cross_doc_qa] {type(exc).__name__}: {exc}. Retrying once.", file=sys.stderr, flush=True)
        time.sleep(_RETRY_WAIT_SECONDS)
        return lm(messages) or ""


def _ask_for_json(lm: LMCallable, messages: List[Message]) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Return the reply and its JSON object, asking once for a corrected reply if it cannot be parsed."""
    raw = _call_lm(lm, messages)
    obj = _extract_json_obj(raw)
    if obj is not None:
        return raw, obj
    retry: List[Message] = list(messages)
    if raw.strip():
        retry.append({"role": "assistant", "content": raw})
    retry.append({"role": "user", "content": _BAD_JSON_PROMPT})
    try:
        fixed = _call_lm(lm, retry)
    except Exception:
        return raw, None  # keep the original reply for the error report
    obj = _extract_json_obj(fixed)
    return (fixed, obj) if obj is not None else (raw, None)


def _lost_finding(
    question: str, issue_id: str, summary: str, seen_doc_ids: Set[str], docs_by_id: Dict[str, DocRecord], error: str
) -> FindingRecord:
    """Record a check that could not be completed, and say so on stderr."""
    print(f"[cross_doc_qa] LOST TO ERROR ({error}): {question[:140]}", file=sys.stderr, flush=True)
    return FindingRecord(
        issue_id=issue_id,
        title=question[:100],
        status="unsubstantiated",
        category="Other",
        severity="Low",
        summary=summary.strip(),
        support_docs=sorted(d for d in seen_doc_ids if d in docs_by_id),
        error=error,
    )


def _clean_support(
    raw_docs: Any,
    seen_doc_ids: Set[str],
    docs_by_id: Dict[str, DocRecord],
) -> List[str]:
    """Deterministically restrict support_docs to doc_ids that exist AND were seen in retrieval."""
    if not isinstance(raw_docs, list):
        return []
    allowed = {d for d in seen_doc_ids if d in docs_by_id}
    by_basename: Dict[str, List[str]] = {}
    for did in allowed:
        base = did.rsplit("/", 1)[-1].lower()
        by_basename.setdefault(base, []).append(did)

    cleaned: List[str] = []
    seen_out: Set[str] = set()
    for item in raw_docs:
        if not isinstance(item, str):
            continue
        cand = item.strip()
        resolved: Optional[str] = None
        if cand in allowed:
            resolved = cand
        else:
            matches = by_basename.get(cand.rsplit("/", 1)[-1].lower(), [])
            if len(matches) == 1:
                resolved = matches[0]
        if resolved and resolved not in seen_out:
            seen_out.add(resolved)
            cleaned.append(resolved)
    return cleaned


def _verify_quotes(
    raw_quotes: Any,
    seen_doc_ids: Set[str],
    docs_by_id: Dict[str, DocRecord],
) -> List[Dict[str, str]]:
    if not isinstance(raw_quotes, list):
        return []
    allowed = {d for d in seen_doc_ids if d in docs_by_id}
    verified: List[Dict[str, str]] = []
    for item in raw_quotes:
        if not isinstance(item, dict):
            continue
        doc_id = str(item.get("doc_id") or "").strip()
        quote = str(item.get("quote") or "").strip()
        location = str(item.get("location") or "").strip()
        if not doc_id or not quote or doc_id not in allowed:
            continue
        if verify_quote_in_text(quote, docs_by_id[doc_id].text):
            verified.append({"doc_id": doc_id, "location": location, "quote": quote})
    return verified


def _parse_exposure_usd(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.replace("$", "").replace(",", "").strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _normalize_severity(raw: Any) -> str:
    s = str(raw or "Medium").strip().capitalize()
    return s if s in VALID_SEVERITIES else "Medium"


def _normalize_status(raw: Any) -> str:
    s = str(raw or "unsubstantiated").strip().lower()
    return s if s in VALID_STATUSES else "unsubstantiated"


_DOLLAR_RE = re.compile(
    r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(billion|bn|b|million|mm|mn|m|thousand|k)?\b",
    re.IGNORECASE,
)
_HIGH_SIGNAL_RE = re.compile(
    r"\b(?:"
    r"overstat\w*|understat\w*|discrepanc\w*|unreconcil\w*|add[- ]?back|"
    r"oibda|ebitda|bridge|trial\s+balance|success\s+fee|"
    r"change[- ]of[- ]control|anti[- ]assignment|novation|untransferred|"
    r"violation|penalt\w*|exclusion|gradual|unaccrued|unreserved|"
    r"breach|default|prepayment|erisa|nlrb|severance|indemnit\w*|vapor\s+intrusion"
    r")\b",
    re.IGNORECASE,
)


def _extract_max_dollar_amount(text: str) -> float:
    """Return the largest USD magnitude mentioned in text (0.0 if none)."""
    if not text:
        return 0.0
    best = 0.0
    for m in _DOLLAR_RE.finditer(text):
        raw_num = m.group(1).replace(",", "")
        unit = (m.group(2) or "").lower()
        try:
            val = float(raw_num)
        except ValueError:
            continue
        if unit in ("billion", "bn", "b"):
            val *= 1_000_000_000.0
        elif unit in ("million", "mm", "mn", "m"):
            val *= 1_000_000.0
        elif unit in ("thousand", "k"):
            val *= 1_000.0
        if val > best:
            best = val
    return best


def _score_triage_card(card: TriageCard, entity_doc_freq: Dict[str, int]) -> float:
    """Materiality score for ranking triage cards across large VDRs."""
    score = 2.5 if card.classification == "candidate_red_flag" else 1.5
    if card.quote_verified:
        score += 3.0
    blob = " ".join([card.title or "", card.reason or "", " ".join(card.numbers or [])])
    max_usd = _extract_max_dollar_amount(blob)
    if max_usd >= 100_000_000.0:
        score += 8.0
    elif max_usd >= 10_000_000.0:
        score += 6.0
    elif max_usd >= 1_000_000.0:
        score += 4.0
    elif max_usd >= 100_000.0:
        score += 2.0
    elif max_usd > 0.0:
        score += 0.5
    sig_hits = len({m.group(0).lower() for m in _HIGH_SIGNAL_RE.finditer(blob)})
    score += min(3.0, float(sig_hits))
    if any(entity_doc_freq.get(e.strip().lower(), 0) >= 2 for e in (card.entities or []) if e.strip()):
        score += 1.5
    return score


def _norm_title_tokens(text: str) -> Set[str]:
    stop = {"the", "and", "for", "with", "from", "that", "this", "issue", "risk", "flag", "potential"}
    toks = {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 3 and t not in stop}
    return toks


def build_verification_questions(
    baseline: DealBaselineCard,
    triage_cards: List[TriageCard],
    manifest: Dict[str, Any],
    *,
    max_questions: Optional[int] = None,
) -> List[str]:
    """Generate deduplicated, prioritized cross-document verification questions.

    Prioritizes `candidate_red_flag` cards ahead of `cross_check_needed`, deduplicates
    overlapping window cards by normalized title / token Jaccard overlap, and caps at
    `max_questions` (default 25, override via `DEALROOM_MAX_QA_QUESTIONS`).
    """
    if max_questions is None:
        raw_cap = os.environ.get("DEALROOM_MAX_QA_QUESTIONS", "25").strip()
        try:
            cap = int(raw_cap)
        except ValueError:
            cap = 25
    else:
        cap = int(max_questions)
    effective_cap = cap if cap > 0 else 10_000

    questions: List[str] = []
    seen_norm: Set[str] = set()
    seen_title_sets: List[Tuple[str, Set[str]]] = []

    def _is_near_dup(cat: str, title: str) -> bool:
        toks = _norm_title_tokens(title)
        if not toks:
            return False
        cat_low = (cat or "").strip().lower()
        for prev_cat, prev_toks in seen_title_sets:
            if prev_cat != cat_low:
                continue
            union = toks | prev_toks
            if union and (len(toks & prev_toks) / len(union)) >= 0.60:
                return True
        return False

    def _add(q: str, cat: str = "", title: str = "") -> bool:
        if len(questions) >= effective_cap:
            return False
        cleaned = re.sub(r"\s+", " ", q).strip()
        key = cleaned.lower()
        if not cleaned or key in seen_norm:
            return False
        if title and _is_near_dup(cat, title):
            return False
        seen_norm.add(key)
        if title:
            toks = _norm_title_tokens(title)
            if toks:
                seen_title_sets.append(((cat or "").strip().lower(), toks))
        questions.append(cleaned)
        return True

    def _interleave_ranked_by_doc(
        cards: List[TriageCard], scores: Dict[int, float]
    ) -> List[TriageCard]:
        """Sort each doc's cards by materiality score descending, then round-robin across docs."""
        buckets: Dict[str, List[Tuple[float, int, TriageCard]]] = {}
        for idx_c, card in enumerate(cards):
            key = card.doc_id or ""
            buckets.setdefault(key, []).append((scores[id(card)], idx_c, card))
        for doc_key in buckets:
            buckets[doc_key].sort(key=lambda t: (-t[0], t[1]))
        doc_order = sorted(
            buckets.keys(),
            key=lambda k: (-buckets[k][0][0], buckets[k][0][1]),
        )
        out: List[TriageCard] = []
        pos = 0
        while True:
            added_any = False
            for doc_key in doc_order:
                if pos < len(buckets[doc_key]):
                    out.append(buckets[doc_key][pos][2])
                    added_any = True
            if not added_any:
                break
            pos += 1
        return out

    # Reserve up to 5 slots for headline claims on larger caps so management claims are always checked.
    if effective_cap >= 10 and baseline.headline_claims:
        for claim in baseline.headline_claims[:5]:
            if len(questions) >= effective_cap:
                break
            _add(
                f"Cross-check headline management claim '{claim}' against underlying supporting "
                f"schedules, contracts, and summaries for discrepancies or omissions.",
                cat="headline_claim",
                title=claim,
            )

    actionable = [
        c for c in triage_cards if c.classification in ("candidate_red_flag", "cross_check_needed")
    ]

    # Count how many distinct documents mention each entity (cross-doc corroboration signal).
    entity_docs: Dict[str, Set[str]] = {}
    for card in actionable:
        did = card.doc_id or ""
        for ent in card.entities or []:
            low = ent.strip().lower()
            if len(low) >= 3:
                entity_docs.setdefault(low, set()).add(did)
    entity_doc_freq = {k: len(v) for k, v in entity_docs.items()}

    scores: Dict[int, float] = {id(c): _score_triage_card(c, entity_doc_freq) for c in actionable}

    # Group by risk_category, rank within each category (doc-diverse), then round-robin across categories.
    cat_buckets: Dict[str, List[TriageCard]] = {}
    for card in actionable:
        cat = (card.risk_category or "Other").strip() or "Other"
        cat_buckets.setdefault(cat, []).append(card)

    ranked_cat_streams: Dict[str, List[TriageCard]] = {
        cat: _interleave_ranked_by_doc(cards, scores) for cat, cards in cat_buckets.items()
    }
    cat_order = sorted(
        ranked_cat_streams.keys(),
        key=lambda cat: (
            0 if cat.lower().startswith("financial") else 1,
            -(scores[id(ranked_cat_streams[cat][0])] if ranked_cat_streams[cat] else 0.0),
            cat.lower(),
        ),
    )

    # On small rooms (<= 25 distinct docs with actionable cards), guarantee up to 2 top-scoring
    # cards per distinct document FIRST so zero-dollar HR/regulatory/environmental red flags
    # (e.g., NLRB petition, 401(k) safe harbor, stale Phase II ESA) are never crowded out by $M cards.
    prioritized_cards: List[TriageCard] = []
    guaranteed_ids: Set[int] = set()
    by_doc_all: Dict[str, List[TriageCard]] = {}
    for card in actionable:
        by_doc_all.setdefault(card.doc_id or "", []).append(card)
    if 1 < len(by_doc_all) <= 25:
        for d_key in sorted(by_doc_all.keys()):
            by_doc_all[d_key].sort(key=lambda c: -scores[id(c)])
        for pass_idx in range(2):
            for d_key in sorted(by_doc_all.keys()):
                if pass_idx < len(by_doc_all[d_key]):
                    c = by_doc_all[d_key][pass_idx]
                    prioritized_cards.append(c)
                    guaranteed_ids.add(id(c))

    pos = 0
    while True:
        added_any = False
        for cat in cat_order:
            stream = ranked_cat_streams[cat]
            if pos < len(stream):
                c = stream[pos]
                if id(c) not in guaranteed_ids:
                    prioritized_cards.append(c)
                added_any = True
        if not added_any:
            break
        pos += 1

    for card in prioritized_cards:
        if len(questions) >= effective_cap:
            break
        detail_bits: List[str] = []
        if card.title:
            detail_bits.append(card.title)
        if card.numbers:
            detail_bits.append("values: " + ", ".join(card.numbers[:4]))
        if card.entities:
            detail_bits.append("entities: " + ", ".join(card.entities[:3]))
        detail = "; ".join(detail_bits) or card.reason or card.risk_category
        _add(
            f"Verify '{detail}' flagged in {card.doc_id} ({card.risk_category}) against "
            f"governing deal documents, schedules, and related records to confirm whether it is a "
            f"material red flag or cleared non-issue.",
            cat=card.risk_category,
            title=card.title or detail,
        )

    for claim in baseline.headline_claims[:8]:
        if len(questions) >= effective_cap:
            break
        _add(
            f"Cross-check headline management claim '{claim}' against underlying supporting "
            f"schedules, contracts, and summaries for discrepancies or omissions.",
            cat="headline_claim",
            title=claim,
        )

    if not questions:
        gs = (manifest or {}).get("global_signals") or {}
        for ident in (gs.get("top_identifiers") or [])[:5]:
            raw_id = ident.get("id") if isinstance(ident, dict) else str(ident)
            if raw_id:
                _add(
                    f"Cross-check identifier {raw_id} across all data room documents for "
                    f"transfer, consent, expiration, or compliance issues."
                )

    return questions


def _file_label(doc_id: str, files: Optional[FileNumbers]) -> str:
    n = files.number(doc_id) if files is not None else None
    return f"doc_id={doc_id}" if n is None else f"File {n}: {doc_id}"


def _file_ref(obj: Dict[str, Any], files: FileNumbers) -> str:
    """The doc_id a reply means: `file` (a number) or `doc_id` (a path, or a name that only one file has)."""
    ref = obj.get("file") if obj.get("file") is not None else obj.get("doc_id")
    name = files.name(ref)
    same = files.named(name) if files.number(name) is None else []
    return files.paths[same[0]] if len(same) == 1 else name


def _format_search_results(hits: List[SearchResult], files: Optional[FileNumbers] = None) -> str:
    if not hits:
        return "Search returned 0 results."
    return "\n\n".join(
        f"{_file_label(h['doc_id'], files)} | start_line={h['start_line']} | score={h['score']:.2f}\n{h['snippet']}" for h in hits
    )


def _format_doc_window(win: DocWindow, files: Optional[FileNumbers] = None) -> str:
    return (
        f"{_file_label(win['doc_id'], files)} (lines {win['start_line']}-{win['end_line']} "
        f"of {win['total_lines']}):\n{win['text']}"
    )


def _refs_to_doc_ids(obj: Dict[str, Any], files: FileNumbers) -> Tuple[List[str], List[Dict[str, Any]]]:
    """`support_docs` and `quotes` of a reply with file numbers turned into doc_ids. A number that doesn't exist is dropped."""
    docs: List[str] = []
    for ref in obj.get("support_docs") if isinstance(obj.get("support_docs"), list) else []:
        try:
            docs.append(files.name(ref))
        except FileNotFoundError:
            pass
    quotes: List[Dict[str, Any]] = []
    for q in obj.get("quotes") if isinstance(obj.get("quotes"), list) else []:
        if isinstance(q, dict):
            try:
                quotes.append({**q, "doc_id": _file_ref(q, files)})
            except FileNotFoundError:
                pass
    return docs, quotes


def _build_finding_from_obj(
    obj: Dict[str, Any],
    *,
    issue_id: str,
    question: str,
    seen_doc_ids: Set[str],
    docs_by_id: Dict[str, DocRecord],
) -> FindingRecord:
    support_refs, quote_refs = _refs_to_doc_ids(obj, of_paths(docs_by_id))
    support = _clean_support(support_refs, seen_doc_ids, docs_by_id)
    verified_quotes = _verify_quotes(quote_refs, seen_doc_ids, docs_by_id)
    return FindingRecord(
        issue_id=issue_id,
        title=str(obj.get("title") or question[:100]).strip(),
        status=_normalize_status(obj.get("status")),
        category=str(obj.get("category") or "Other").strip(),
        severity=_normalize_severity(obj.get("severity")),
        summary=str(obj.get("summary") or "").strip(),
        financial_exposure=str(obj.get("financial_exposure") or "").strip(),
        exposure_usd=_parse_exposure_usd(obj.get("exposure_usd")),
        support_docs=support,
        verified_quotes=verified_quotes,
        recommended_action=str(obj.get("recommended_action") or "").strip(),
        open_questions=str(obj.get("open_questions") or "").strip(),
    )


def verify_cross_doc(
    question: str,
    search_fn: Callable[[str, int], List[SearchResult]],
    read_fn: Callable[[str, int], DocWindow],
    docs_by_id: Dict[str, DocRecord],
    lm: LMCallable,
    hop_budget: int = 3,
    issue_id: str = "RF-00",
    baseline_context: str = "",
    first_evidence: str = "",
    first_doc_ids: Sequence[str] = (),
) -> FindingRecord:
    """Run bounded multi-hop cross-document verification (default `hop_budget=3`).

    `first_evidence` is text already retrieved from `first_doc_ids`; it is shown in the first model call.

    Enforces:
      - At most `hop_budget` search/read tool steps
      - `support_docs` deterministically filtered to retrieved `doc_id`s in `docs_by_id`
      - Quotes verified via `verify_quote_in_text`
      - Never raises on malformed, empty, or truncated LM responses
    """
    budget = max(1, int(hop_budget))
    seen_doc_ids: Set[str] = set(first_doc_ids)
    files = of_paths(docs_by_id)
    named = [p for p in files.paths if p in question]  # questions made by code name files by path: give the numbers too
    named_line = "\nFile numbers: " + "; ".join(files.shown(p) for p in named) if named else ""
    hops_used = 0
    already_found = f"\n\nAlready retrieved for you:\n{first_evidence}\n\n" if first_evidence else "\n"

    # Place static Deal Baseline Card inside the system prompt so vLLM prefix caching
    # reuses the shared KV blocks across all cross-doc verification questions.
    excel = getattr(search_fn, "excel", None)  # set by excel_search.RoomSearch
    sys_content = _QA_SYSTEM_PROMPT
    if excel is not None:
        from dealroom_harness.pipelines.excel_search import ACTIONS

        sys_content += ACTIONS
    if baseline_context and baseline_context.strip():
        sys_content = f"{sys_content}\n\n## Deal Baseline Card\n{baseline_context.strip()}"

    no_think_planner = os.environ.get("DEALROOM_NO_THINK_PLANNER", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    planner_suffix = "\n/no_think" if no_think_planner else ""

    messages: List[Message] = [
        {"role": "system", "content": sys_content},
        {
            "role": "user",
            "content": (
                f"Verification question: {question}{named_line}{already_found}"
                f"You have a maximum of {budget} search/read hop(s) before concluding.{planner_suffix}"
            ),
        },
    ]

    def _lost(summary: str, error: str) -> FindingRecord:
        return _lost_finding(question, issue_id, summary, seen_doc_ids, docs_by_id, error)

    last_raw = ""
    while hops_used < budget:
        try:
            last_raw, obj = _ask_for_json(lm, messages)
        except OutputTruncated as exc:
            obj = _extract_json_obj(exc.text or "")
            if obj and str(obj.get("action") or "").lower() == "conclude":
                return _build_finding_from_obj(
                    obj,
                    issue_id=issue_id,
                    question=question,
                    seen_doc_ids=seen_doc_ids,
                    docs_by_id=docs_by_id,
                )
            return _lost(
                f"Verification output truncated before conclusion. {(exc.text or '')[:400]}", "reply cut off"
            )
        except Exception as exc:
            return _lost(f"Verification failed safely: {type(exc).__name__}: {exc}", f"{type(exc).__name__}: {exc}")

        if obj is None:
            return _lost(
                "Unable to parse structured verification response. " + last_raw.strip()[:400], "invalid JSON reply"
            )

        action = str(obj.get("action") or "").strip().lower()
        if action == "conclude" or (not action and "status" in obj):
            return _build_finding_from_obj(
                obj,
                issue_id=issue_id,
                question=question,
                seen_doc_ids=seen_doc_ids,
                docs_by_id=docs_by_id,
            )

        hops_used += 1
        messages.append({"role": "assistant", "content": last_raw})

        if action == "search":
            query = str(obj.get("query") or question).strip()
            try:
                hits = search_fn(query, 8)
                for h in hits:
                    did = h.get("doc_id")
                    if did:
                        seen_doc_ids.add(did)
                obs = _format_search_results(hits, files)
            except Exception as exc:
                obs = f"Search error: {type(exc).__name__}: {exc}"
        elif action == "read":
            doc_id = ""
            try:
                start_line = int(obj.get("start_line") or 1)
            except (ValueError, TypeError):
                start_line = 1
            try:
                doc_id = _file_ref(obj, files)
                win = read_fn(doc_id, start_line)
                if win.get("doc_id"):
                    seen_doc_ids.add(win["doc_id"])
                obs = _format_doc_window(win, files)
            except (LookupError, ValueError) as exc:
                obs = f"Read error for doc_id={doc_id!r}: {exc}"
            except Exception as exc:
                obs = f"Read error: {type(exc).__name__}: {exc}"
        elif action in ("sql", "audit") and excel is not None:
            obs, source = excel.run(action, obj)
            if source:
                seen_doc_ids.add(source)
        else:
            obs = f"Unknown action {action!r}. Respond with search, read, {'sql, audit, ' if excel is not None else ''}or conclude JSON."

        remaining = budget - hops_used
        if remaining > 0:
            messages.append(
                {
                    "role": "user",
                    "content": f"Observation:\n{obs}\n\nHops remaining: {remaining}.{planner_suffix}",
                }
            )
        else:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"Observation:\n{obs}\n\n"
                        "Hop budget exhausted (0 hops remaining). "
                        "You MUST now respond with {\"action\": \"conclude\", ...} JSON using ONLY retrieved evidence."
                    ),
                }
            )

    # Final forced conclude step after hop_budget search/read hops.
    error = "invalid JSON reply"
    try:
        raw, obj = _ask_for_json(lm, messages)
    except OutputTruncated as exc:
        raw = exc.text or ""
        obj = _extract_json_obj(raw)
        error = "reply cut off"
    except Exception as exc:
        return _lost(
            f"Final conclusion call failed safely: {type(exc).__name__}: {exc}", f"{type(exc).__name__}: {exc}"
        )

    if obj is not None:
        return _build_finding_from_obj(
            obj,
            issue_id=issue_id,
            question=question,
            seen_doc_ids=seen_doc_ids,
            docs_by_id=docs_by_id,
        )

    return _lost(
        f"Hop budget ({budget}) exhausted without parseable conclude JSON. " + raw.strip()[:400], error
    )
