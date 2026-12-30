"""Pipeline 5: Deterministic verification & pure-stdlib OOXML/Markdown deliverable compiler.

Produces valid .docx (formal M&A red-flag memo), .xlsx (Red Flag Tracker), and .md
(Tier 2 VDR report) deliverables using Python stdlib only (no python-docx / openpyxl).
"""

from __future__ import annotations

import datetime as _dt
import difflib
import re
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from dealroom_harness.data import same_numbers
from dealroom_harness.types import DealBaselineCard, DocRecord, FindingRecord

CANONICAL_CATEGORIES: List[str] = [
    "Financial/Valuation",
    "Environmental/Regulatory",
    "Contractual/Commercial",
    "Employment/Labor",
    "Insurance",
    "Litigation",
]

EXTRA_CATEGORIES: List[str] = [
    "Corporate/Governance",
    "Tax",
    "IP/Technology",
    "Data Privacy/Cybersecurity",
    "Antitrust/Approvals",
]

SEVERITY_ORDER: Dict[str, int] = {
    "Critical": 0,
    "High": 1,
    "Medium": 2,
    "Low": 3,
}

TRACKER_HEADERS: List[str] = [
    "Issue Number",
    "Risk Category",
    "Description",
    "Severity",
    "Estimated Financial Exposure",
    "Source Document(s)",
    "Recommended Action",
    "Status",
    "Amount (USD)",
    "Open Questions",
]

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_WS_RE = re.compile(r"\s+")


def _xml_esc(text: object) -> str:
    s = "" if text is None else str(text)
    s = _CTRL_RE.sub("", s)
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _norm_text(text: str) -> str:
    return _WS_RE.sub(" ", text or "").strip().lower()


def _normalize_severity(raw: str) -> str:
    low = (raw or "").strip().lower()
    if "crit" in low:
        return "Critical"
    if "high" in low:
        return "High"
    if "med" in low or "mod" in low:
        return "Medium"
    if "low" in low or "minor" in low:
        return "Low"
    return "Medium"


def normalize_category(raw: str) -> str:
    """Map free-form category labels flexibly into canonical M&A risk buckets."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return "Contractual/Commercial"
    low = cleaned.lower()

    for cat in CANONICAL_CATEGORIES + EXTRA_CATEGORIES:
        if low == cat.lower():
            return cat

    # Preserve recognized Tier 2 domain buckets before broad keyword fallbacks
    if any(k in low for k in ("antitrust", "hsr", "cma", "competition", "cfius", "merger control")):
        return "Antitrust/Approvals"
    if any(k in low for k in ("privacy", "cyber", "gdpr", "ccpa", "hipaa", "security incident", "data breach")):
        return "Data Privacy/Cybersecurity"
    if any(k in low for k in ("intellectual property", "patent", "trademark", "copyright", "open source", "technology", "software")) or re.search(r"\bip\b", low):
        return "IP/Technology"
    if any(k in low for k in ("tax", "irs", "382", "withholding", "transfer pricing", "sales tax")):
        return "Tax"
    if any(k in low for k in ("corporate", "governance", "charter", "bylaw", "cap table", "board", "entity", "fiduciary")):
        return "Corporate/Governance"

    # Canonical 6 buckets
    if any(k in low for k in ("insur", "pll", "pollution liability", "coverage", "cgl", "umbrella", "policy exclusion")):
        return "Insurance"
    if any(k in low for k in ("litig", "lawsuit", "claim", "dispute", "arbitrat", "personal injury", "settlement", "docket")):
        return "Litigation"
    if any(k in low for k in ("environ", "regulat", "rcra", "cdphe", "deq", "epa", "esa", "permit", "remediat", "haz", "solvent", "asbestos")):
        return "Environmental/Regulatory"
    if any(k in low for k in ("employ", "labor", "labour", "benefit", "erisa", "401(k)", "401k", "union", "nlrb", "severance", "change of control", "executive", "hr", "pension")):
        return "Employment/Labor"
    if any(k in low for k in ("financ", "valuat", "ebitda", "qoe", "capex", "debt", "credit", "account", "revenue", "prepayment", "working capital", "fleet")):
        return "Financial/Valuation"
    if any(k in low for k in ("contract", "commerc", "customer", "vendor", "lease", "real property", "real estate", "doe", "government", "novation", "anti-assignment", "idiq")):
        return "Contractual/Commercial"

    return cleaned


def _resolve_doc_id(doc_ref: str, docs_by_id: Dict[str, DocRecord], basename_map: Dict[str, str]) -> Optional[str]:
    if not doc_ref:
        return None
    ref = doc_ref.strip()
    if ref in docs_by_id:
        return ref
    low = ref.lower()
    for did in docs_by_id:
        if did.lower() == low:
            return did
    base = Path(ref).name.lower()
    return basename_map.get(base)


def _quote_verified(quote: str, doc_norm: str, threshold: float = 0.88) -> bool:
    q_norm = _norm_text(quote)
    if not q_norm or not doc_norm:
        return False
    if q_norm in doc_norm:
        return True
    q_len = len(q_norm)
    if q_len < 12:
        return False

    # Candidate windows anchored by fragments of the quote for speed on large documents
    candidates: List[int] = []
    step = max(12, q_len // 4)
    for offset in range(0, max(1, q_len - 12), step):
        frag = q_norm[offset : offset + min(24, q_len - offset)]
        if len(frag) < 10:
            continue
        start = 0
        while True:
            idx = doc_norm.find(frag, start)
            if idx == -1:
                break
            candidates.append(max(0, idx - offset))
            if len(candidates) >= 24:
                break
            start = idx + 1
        if len(candidates) >= 24:
            break

    checked = set()
    for pos in candidates:
        bucket = pos // 8
        if bucket in checked:
            continue
        checked.add(bucket)
        lo = max(0, pos - 16)
        hi = min(len(doc_norm), pos + q_len + 16)
        window = doc_norm[lo:hi]
        ratio = difflib.SequenceMatcher(None, q_norm, window).ratio()
        if ratio >= threshold and same_numbers(q_norm, window):
            return True

    # Small document fallback scan
    if len(doc_norm) <= 4000 and not candidates:
        stride = max(8, q_len // 5)
        for pos in range(0, max(1, len(doc_norm) - q_len + 1), stride):
            window = doc_norm[pos : pos + q_len]
            if difflib.SequenceMatcher(None, q_norm, window).ratio() >= threshold and same_numbers(q_norm, window):
                return True
    return False


def _merge_unique(left: List[str], right: List[str]) -> List[str]:
    seen = set(left)
    out = list(left)
    for item in right:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _dedupe_findings(items: List[FindingRecord]) -> List[FindingRecord]:
    result: List[FindingRecord] = []
    norm_titles: List[str] = []
    for item in items:
        nt = _norm_text(item.title)
        merged = False
        for idx, existing_nt in enumerate(norm_titles):
            if nt and existing_nt and difflib.SequenceMatcher(None, nt, existing_nt).ratio() >= 0.86:
                cur = result[idx]
                best_sev = (
                    item.severity
                    if SEVERITY_ORDER.get(item.severity, 9) < SEVERITY_ORDER.get(cur.severity, 9)
                    else cur.severity
                )
                merged_quotes = list(cur.verified_quotes)
                seen_q = {(q.get("doc_id", ""), _norm_text(q.get("quote", ""))) for q in merged_quotes}
                for q in item.verified_quotes:
                    key = (q.get("doc_id", ""), _norm_text(q.get("quote", "")))
                    if key not in seen_q:
                        seen_q.add(key)
                        merged_quotes.append(q)
                result[idx] = replace(
                    cur,
                    severity=best_sev,
                    summary=cur.summary if len(cur.summary) >= len(item.summary) else item.summary,
                    financial_exposure=cur.financial_exposure or item.financial_exposure,
                    exposure_usd=cur.exposure_usd if cur.exposure_usd is not None else item.exposure_usd,
                    support_docs=_merge_unique(cur.support_docs, item.support_docs),
                    verified_quotes=merged_quotes,
                    recommended_action=cur.recommended_action or item.recommended_action,
                    open_questions=cur.open_questions or item.open_questions,
                )
                merged = True
                break
        if not merged:
            result.append(item)
            norm_titles.append(nt)
    return result


def verify_findings_register(
    findings: List[FindingRecord],
    docs_by_id: Dict[str, DocRecord],
) -> Tuple[List[FindingRecord], List[FindingRecord]]:
    """Verify citations & verbatim quotes, dedupe near-identical titles, sort by severity, and assign IDs."""
    basename_map: Dict[str, str] = {}
    doc_norms: Dict[str, str] = {}
    for did, rec in docs_by_id.items():
        base = Path(rec.rel_path or did).name.lower()
        basename_map.setdefault(base, did)
        doc_norms[did] = _norm_text(rec.text)

    red_flags: List[FindingRecord] = []
    cleared_items: List[FindingRecord] = []

    for f in findings:
        status = (f.status or "").strip().lower()
        if status == "unsubstantiated":
            continue
        if status not in ("confirmed_red_flag", "cleared_non_issue"):
            continue

        verified_docs: List[str] = []
        for ref in f.support_docs or []:
            resolved = _resolve_doc_id(ref, docs_by_id, basename_map)
            if resolved and resolved not in verified_docs:
                verified_docs.append(resolved)

        verified_quotes: List[Dict[str, str]] = []
        for q in f.verified_quotes or []:
            if not isinstance(q, dict):
                continue
            q_text = str(q.get("quote", "")).strip()
            q_doc_raw = str(q.get("doc_id", "")).strip()
            q_loc = str(q.get("location", "")).strip()
            resolved = _resolve_doc_id(q_doc_raw, docs_by_id, basename_map)
            if not resolved or not q_text:
                continue
            if _quote_verified(q_text, doc_norms[resolved]):
                verified_quotes.append(
                    {"doc_id": resolved, "location": q_loc, "quote": q_text}
                )
                if resolved not in verified_docs:
                    verified_docs.append(resolved)

        cleaned = replace(
            f,
            category=normalize_category(f.category),
            severity=_normalize_severity(f.severity),
            support_docs=verified_docs,
            verified_quotes=verified_quotes,
        )
        if status == "confirmed_red_flag":
            red_flags.append(cleaned)
        else:
            cleared_items.append(cleaned)

    red_flags = _dedupe_findings(red_flags)
    cleared_items = _dedupe_findings(cleared_items)

    red_flags.sort(
        key=lambda r: (
            SEVERITY_ORDER.get(r.severity, 9),
            -(r.exposure_usd if r.exposure_usd is not None else -1.0),
            r.category,
            r.title.lower(),
        )
    )
    cleared_items.sort(key=lambda r: (r.category, r.title.lower()))

    red_flags = [replace(r, issue_id=f"RF-{i:02d}") for i, r in enumerate(red_flags, start=1)]
    cleared_items = [replace(c, issue_id=f"CL-{i:02d}") for i, c in enumerate(cleared_items, start=1)]
    return red_flags, cleared_items


# ---------- Shared Presentation Helpers ----------


def _ordered_categories(red_flags: List[FindingRecord]) -> List[str]:
    cats = list(CANONICAL_CATEGORIES)
    present = {r.category for r in red_flags if r.category}
    for extra in EXTRA_CATEGORIES:
        if extra in present and extra not in cats:
            cats.append(extra)
    for other in sorted(present):
        if other not in cats:
            cats.append(other)
    return cats


def _format_source_docs(r: FindingRecord) -> str:
    return ", ".join(r.support_docs) if r.support_docs else "Not specified"


def _format_exposure(r: FindingRecord) -> str:
    if r.financial_exposure and r.financial_exposure.strip():
        return r.financial_exposure.strip()
    if r.exposure_usd is not None:
        return f"${r.exposure_usd:,.0f}"
    return "To be quantified / qualitative risk"


def _memo_header_fields(baseline: DealBaselineCard) -> List[Tuple[str, str]]:
    to_val = baseline.buyer_recipients or baseline.buyer or "Investment Committee / Deal Team"
    from_val = baseline.buyer_counsel or "M&A Due Diligence Counsel"
    date_val = _dt.date.today().strftime("%B %d, %Y")
    subject = baseline.deal_name or (
        f"{baseline.target} — M&A Due Diligence Red Flag Review"
        if baseline.target
        else "M&A Due Diligence Red Flag Review"
    )
    return [
        ("TO:", to_val),
        ("FROM:", from_val),
        ("DATE:", date_val),
        ("RE:", subject),
    ]


# ---------- Pure-Stdlib OOXML .docx Writer ----------


def _w_p(
    text: str = "",
    *,
    style: Optional[str] = None,
    bold_prefix: Optional[str] = None,
    bold: bool = False,
    italic: bool = False,
    size_half_pt: Optional[int] = None,
    color: Optional[str] = None,
    space_after: int = 100,
    space_before: int = 0,
    indent_left: int = 0,
) -> str:
    ppr_parts: List[str] = []
    if style:
        ppr_parts.append(f'<w:pStyle w:val="{_xml_esc(style)}"/>')
    if space_before or space_after is not None:
        ppr_parts.append(f'<w:spacing w:before="{space_before}" w:after="{space_after}"/>')
    if indent_left:
        ppr_parts.append(f'<w:ind w:left="{indent_left}"/>')
    ppr = f"<w:pPr>{''.join(ppr_parts)}</w:pPr>" if ppr_parts else ""

    def _run(chunk: str, is_bold: bool, is_italic: bool) -> str:
        if not chunk:
            return ""
        rpr: List[str] = []
        if is_bold:
            rpr.append("<w:b/>")
        if is_italic:
            rpr.append("<w:i/>")
        if color:
            rpr.append(f'<w:color w:val="{_xml_esc(color)}"/>')
        if size_half_pt:
            rpr.append(f'<w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/>')
        rpr_xml = f"<w:rPr>{''.join(rpr)}</w:rPr>" if rpr else ""
        return f'<w:r>{rpr_xml}<w:t xml:space="preserve">{_xml_esc(chunk)}</w:t></w:r>'

    runs = ""
    if bold_prefix:
        runs += _run(bold_prefix, True, False)
    if text:
        runs += _run(text, bold, italic)
    return f"<w:p>{ppr}{runs}</w:p>"


def _w_table(rows: List[List[str]], *, header_row: bool = True, col_widths: Optional[List[int]] = None) -> str:
    if not rows:
        return ""
    ncols = max(len(r) for r in rows)
    widths = col_widths or [int(9360 / max(1, ncols))] * ncols
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    tbl_pr = (
        '<w:tblPr>'
        '<w:tblW w:w="9360" w:type="dxa"/>'
        '<w:tblBorders>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="64748B"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '</w:tblBorders>'
        '</w:tblPr>'
    )
    tr_xmls: List[str] = []
    for r_idx, row in enumerate(rows):
        is_hdr = header_row and r_idx == 0
        cells_xml: List[str] = []
        for c_idx in range(ncols):
            val = row[c_idx] if c_idx < len(row) else ""
            w = widths[c_idx] if c_idx < len(widths) else widths[-1]
            shd = '<w:shd w:val="clear" w:color="auto" w:fill="1E3A5F"/>' if is_hdr else ""
            tc_pr = (
                f'<w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{shd}'
                '<w:tcMar><w:top w:w="60" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/>'
                '<w:left w:w="90" w:type="dxa"/><w:right w:w="90" w:type="dxa"/></w:tcMar></w:tcPr>'
            )
            p_xml = _w_p(
                val,
                bold=is_hdr,
                color="FFFFFF" if is_hdr else "1E293B",
                size_half_pt=18 if is_hdr else 17,
                space_after=0,
            )
            cells_xml.append(f"<w:tc>{tc_pr}{p_xml}</w:tc>")
        tr_pr = "<w:trPr><w:tblHeader/></w:trPr>" if is_hdr else ""
        tr_xmls.append(f"<w:tr>{tr_pr}{''.join(cells_xml)}</w:tr>")
    return f"<w:tbl>{tbl_pr}<w:tblGrid>{grid}</w:tblGrid>{''.join(tr_xmls)}</w:tbl>"


_DOCX_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""

_DOCX_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

_DOCX_DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

_DOCX_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="20"/><w:szCs w:val="20"/><w:color w:val="1E293B"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Title">
    <w:name w:val="Title"/>
    <w:basedOn w:val="Normal"/>
    <w:pPr><w:spacing w:before="0" w:after="160"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="36"/><w:szCs w:val="36"/><w:color w:val="0F172A"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:basedOn w:val="Normal"/>
    <w:pPr><w:keepNext/><w:spacing w:before="240" w:after="120"/><w:pBdr><w:bottom w:val="single" w:sz="8" w:space="4" w:color="1E3A5F"/></w:pBdr></w:pPr>
    <w:rPr><w:b/><w:sz w:val="28"/><w:szCs w:val="28"/><w:color w:val="1E3A5F"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
    <w:basedOn w:val="Normal"/>
    <w:pPr><w:keepNext/><w:spacing w:before="180" w:after="80"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="24"/><w:szCs w:val="24"/><w:color w:val="334155"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading3">
    <w:name w:val="heading 3"/>
    <w:basedOn w:val="Normal"/>
    <w:pPr><w:keepNext/><w:spacing w:before="120" w:after="40"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="21"/><w:szCs w:val="21"/><w:color w:val="0F172A"/></w:rPr>
  </w:style>
</w:styles>"""


def write_memo_docx(
    output_path: str | Path,
    baseline: DealBaselineCard,
    red_flags: List[FindingRecord],
    cleared_items: List[FindingRecord],
) -> Path:
    """Write a formal legal due-diligence memorandum as a valid OOXML .docx (stdlib only)."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    blocks: List[str] = []
    blocks.append(_w_p("CONFIDENTIAL LEGAL DUE DILIGENCE MEMORANDUM", style="Title", color="1E3A5F"))

    hdr_rows = [[k, v] for k, v in _memo_header_fields(baseline)]
    blocks.append(_w_table(hdr_rows, header_row=False, col_widths=[1600, 7760]))
    blocks.append(_w_p("", space_after=80))

    # 1. Executive Summary
    blocks.append(_w_p("1. Executive Summary", style="Heading1"))
    deal_overview = []
    if baseline.target:
        deal_overview.append(f"Target: {baseline.target}")
    if baseline.subsidiaries:
        deal_overview.append(f"Subsidiaries: {', '.join(baseline.subsidiaries)}")
    if baseline.structure:
        deal_overview.append(f"Structure: {baseline.structure}")
    if baseline.enterprise_value:
        deal_overview.append(f"Enterprise Value: {baseline.enterprise_value}")
    if baseline.valuation_multiple:
        deal_overview.append(f"Multiple: {baseline.valuation_multiple}")
    if deal_overview:
        blocks.append(_w_p(" | ".join(deal_overview), bold_prefix="Deal Overview: ", space_after=80))

    if baseline.raw_summary:
        blocks.append(_w_p(baseline.raw_summary, space_after=80))

    counts = {sev: sum(1 for r in red_flags if r.severity == sev) for sev in ("Critical", "High", "Medium", "Low")}
    blocks.append(
        _w_p(
            f"This review identifies {len(red_flags)} confirmed red flag(s) "
            f"(Critical: {counts['Critical']}, High: {counts['High']}, Medium: {counts['Medium']}, Low: {counts['Low']}) "
            f"and {len(cleared_items)} cleared / non-issue diligence item(s).",
            bold_prefix="Summary of Findings: ",
            space_after=80,
        )
    )

    if baseline.holdback_and_survival:
        blocks.append(
            _w_p(
                baseline.holdback_and_survival,
                bold_prefix="Holdback & Survival Framework: ",
                space_after=80,
            )
        )
    if baseline.net_debt_definition:
        blocks.append(
            _w_p(
                baseline.net_debt_definition,
                bold_prefix="Net Debt Definition Context: ",
                space_after=80,
            )
        )
    if baseline.transaction_expense_definition:
        blocks.append(
            _w_p(
                baseline.transaction_expense_definition,
                bold_prefix="Transaction Expense Definition Context: ",
                space_after=100,
            )
        )

    if baseline.headline_claims:
        blocks.append(
            _w_p(
                " | ".join(baseline.headline_claims[:10]),
                bold_prefix="Key Management & Financial Baseline Figures: ",
                space_after=80,
            )
        )

    blocks.append(_w_p("Top 5 Critical & High-Severity Findings Summary", style="Heading2"))
    top_five = red_flags[:5]
    if top_five:
        for rank, rf in enumerate(top_five, start=1):
            blocks.append(
                _w_p(
                    f"[{rf.issue_id}] ({rf.severity} | {rf.category}) {rf.title} — Exposure: {_format_exposure(rf)}",
                    bold_prefix=f"Top Finding #{rank}: ",
                    space_after=40,
                )
            )
    top_flags = red_flags[: max(5, min(len(red_flags), 10))]
    if top_flags:
        summary_rows = [["Issue ID", "Category", "Severity", "Finding", "Estimated Exposure"]]
        for rf in top_flags:
            summary_rows.append(
                [rf.issue_id, rf.category, rf.severity, rf.title, _format_exposure(rf)]
            )
        blocks.append(
            _w_table(summary_rows, header_row=True, col_widths=[900, 1900, 1000, 3560, 2000])
        )
    else:
        blocks.append(_w_p("No confirmed red flags were identified.", italic=True))

    # 2. Detailed Red Flag Analysis by Risk Category
    blocks.append(_w_p("2. Detailed Red Flag Analysis by Risk Category", style="Heading1"))
    by_cat: Dict[str, List[FindingRecord]] = {}
    for rf in red_flags:
        by_cat.setdefault(rf.category, []).append(rf)

    for cat in _ordered_categories(red_flags):
        blocks.append(_w_p(cat, style="Heading2"))
        cat_items = by_cat.get(cat, [])
        if not cat_items:
            blocks.append(
                _w_p(
                    f"No material red flags identified in {cat} based on the reviewed data room documents.",
                    italic=True,
                    color="64748B",
                )
            )
            continue
        for rf in cat_items:
            sev_color = {"Critical": "991B1B", "High": "B45309", "Medium": "1D4ED8", "Low": "334155"}.get(
                rf.severity, "334155"
            )
            blocks.append(_w_p(f"[{rf.issue_id}] {rf.title}", style="Heading3"))
            blocks.append(_w_p(rf.severity, bold_prefix="Severity: ", color=sev_color, bold=True, space_after=40))
            blocks.append(_w_p(_format_source_docs(rf), bold_prefix="Source Document(s): ", space_after=40))
            blocks.append(_w_p(_format_exposure(rf), bold_prefix="Estimated Financial Exposure: ", space_after=60))
            blocks.append(_w_p(rf.summary, bold_prefix="Analysis & Supporting Evidence: ", space_after=50))
            for q in rf.verified_quotes:
                loc = f" ({q['location']})" if q.get("location") else ""
                blocks.append(
                    _w_p(
                        f"\"{q['quote']}\" — {q['doc_id']}{loc}",
                        italic=True,
                        size_half_pt=18,
                        indent_left=360,
                        space_after=40,
                        color="334155",
                    )
                )
            if rf.recommended_action:
                blocks.append(
                    _w_p(
                        rf.recommended_action,
                        bold_prefix="Recommended Next Steps / Closing Conditions: ",
                        space_after=60,
                    )
                )
            if rf.open_questions:
                blocks.append(_w_p(rf.open_questions, bold_prefix="Open Questions: ", space_after=90))

    # 3. Non-Issues / Cleared Diligence Items
    blocks.append(_w_p("3. Non-Issues / Cleared Diligence Items", style="Heading1"))
    if cleared_items:
        blocks.append(
            _w_p(
                "The following items were reviewed during diligence and determined to be adequately addressed, "
                "standard market practice, or immaterial, and therefore do not constitute material red flags:",
                space_after=80,
            )
        )
        for ci in cleared_items:
            blocks.append(_w_p(f"[{ci.issue_id}] {ci.title}", style="Heading3"))
            blocks.append(_w_p(ci.category, bold_prefix="Category: ", space_after=40))
            blocks.append(_w_p(_format_source_docs(ci), bold_prefix="Source Document(s): ", space_after=40))
            blocks.append(_w_p(ci.summary, bold_prefix="Assessment: ", space_after=60))
            for q in ci.verified_quotes:
                loc = f" ({q['location']})" if q.get("location") else ""
                blocks.append(
                    _w_p(
                        f"\"{q['quote']}\" — {q['doc_id']}{loc}",
                        italic=True,
                        size_half_pt=18,
                        indent_left=360,
                        space_after=40,
                        color="475569",
                    )
                )
    else:
        blocks.append(
            _w_p("No cleared or non-issue items were recorded during this review.", italic=True, color="64748B")
        )

    sect_pr = (
        '<w:sectPr>'
        '<w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080" w:header="720" w:footer="720" w:gutter="0"/>'
        '</w:sectPr>'
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(blocks)}{sect_pr}</w:body>'
        '</w:document>'
    )

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _DOCX_CONTENT_TYPES)
        zf.writestr("_rels/.rels", _DOCX_RELS)
        zf.writestr("word/_rels/document.xml.rels", _DOCX_DOC_RELS)
        zf.writestr("word/styles.xml", _DOCX_STYLES)
        zf.writestr("word/document.xml", document_xml)
    return out


# ---------- Pure-Stdlib OOXML .xlsx Writer ----------


def _col_letter(idx_1: int) -> str:
    s = ""
    n = idx_1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _xlsx_cell_str(coord: str, text: object, style_idx: int = 0) -> str:
    return (
        f'<c r="{coord}" t="inlineStr" s="{style_idx}">'
        f'<is><t xml:space="preserve">{_xml_esc(text)}</t></is></c>'
    )


def _xlsx_cell_num(coord: str, value: float, style_idx: int = 0) -> str:
    val_str = str(int(value)) if float(value).is_integer() else f"{value:.2f}"
    return f'<c r="{coord}" t="n" s="{style_idx}"><v>{val_str}</v></c>'


_XLSX_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>"""

_XLSX_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

_XLSX_WB = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Red Flag Tracker" sheetId="1" r:id="rId1"/>
  </sheets>
</workbook>"""

_XLSX_WB_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

_XLSX_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="2">
    <font><sz val="10"/><name val="Calibri"/><color rgb="FF1E293B"/></font>
    <font><b/><sz val="10"/><name val="Calibri"/><color rgb="FFFFFFFF"/></font>
  </fonts>
  <fills count="3">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF1E3A5F"/></patternFill></fill>
  </fills>
  <borders count="2">
    <border><left/><right/><top/><bottom/><diagonal/></border>
    <border>
      <left style="thin"><color rgb="FFCBD5E1"/></left>
      <right style="thin"><color rgb="FFCBD5E1"/></right>
      <top style="thin"><color rgb="FFCBD5E1"/></top>
      <bottom style="thin"><color rgb="FFCBD5E1"/></bottom>
      <diagonal/>
    </border>
  </borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="3">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
    <xf numFmtId="3" fontId="0" fillId="0" borderId="1" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="top"/></xf>
  </cellXfs>
</styleSheet>"""


def write_tracker_xlsx(output_path: str | Path, red_flags: List[FindingRecord]) -> Path:
    """Write a valid OOXML .xlsx Red Flag Tracker workbook (stdlib only)."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    col_widths = [13, 24, 52, 12, 28, 34, 44, 14, 16, 30]
    cols_xml = "".join(
        f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(col_widths, start=1)
    )

    rows_xml: List[str] = []
    hdr_cells = "".join(
        _xlsx_cell_str(f"{_col_letter(c)}1", title, style_idx=1)
        for c, title in enumerate(TRACKER_HEADERS, start=1)
    )
    rows_xml.append(f'<row r="1" ht="24" customHeight="1">{hdr_cells}</row>')

    for idx, rf in enumerate(red_flags, start=2):
        desc = f"{rf.title}: {rf.summary}" if rf.summary else rf.title
        status_label = "Open" if rf.status == "confirmed_red_flag" else rf.status
        cells = [
            _xlsx_cell_str(f"A{idx}", rf.issue_id, 0),
            _xlsx_cell_str(f"B{idx}", rf.category, 0),
            _xlsx_cell_str(f"C{idx}", desc, 0),
            _xlsx_cell_str(f"D{idx}", rf.severity, 0),
            _xlsx_cell_str(f"E{idx}", _format_exposure(rf), 0),
            _xlsx_cell_str(f"F{idx}", _format_source_docs(rf), 0),
            _xlsx_cell_str(f"G{idx}", rf.recommended_action or "", 0),
            _xlsx_cell_str(f"H{idx}", status_label, 0),
        ]
        if rf.exposure_usd is not None:
            cells.append(_xlsx_cell_num(f"I{idx}", float(rf.exposure_usd), 2))
        else:
            cells.append(_xlsx_cell_str(f"I{idx}", "", 0))
        cells.append(_xlsx_cell_str(f"J{idx}", rf.open_questions or "", 0))
        rows_xml.append(f'<row r="{idx}">{"".join(cells)}</row>')

    last_col = _col_letter(len(TRACKER_HEADERS))
    last_row = max(1, len(red_flags) + 1)
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="A1:{last_col}{last_row}"/>'
        f'<cols>{cols_xml}</cols>'
        f'<sheetData>{"".join(rows_xml)}</sheetData>'
        f'<autoFilter ref="A1:{last_col}{last_row}"/>'
        '</worksheet>'
    )

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _XLSX_CONTENT_TYPES)
        zf.writestr("_rels/.rels", _XLSX_RELS)
        zf.writestr("xl/workbook.xml", _XLSX_WB)
        zf.writestr("xl/_rels/workbook.xml.rels", _XLSX_WB_RELS)
        zf.writestr("xl/styles.xml", _XLSX_STYLES)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return out


# ---------- Markdown Report Writer ----------


def write_report_md(
    output_path: str | Path,
    baseline: DealBaselineCard,
    red_flags: List[FindingRecord],
    cleared_items: List[FindingRecord],
) -> Path:
    """Write a structured Markdown diligence report (used for Tier 2 VDR tasks)."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    lines: List[str] = ["# M&A Due Diligence Red Flags Report", ""]
    for k, v in _memo_header_fields(baseline):
        lines.append(f"- **{k}** {v}")
    lines.append("")

    lines.append("## 1. Executive Summary")
    lines.append("")
    if baseline.target:
        lines.append(f"- **Target:** {baseline.target}")
    if baseline.subsidiaries:
        lines.append(f"- **Subsidiaries:** {', '.join(baseline.subsidiaries)}")
    if baseline.structure:
        lines.append(f"- **Transaction Structure:** {baseline.structure}")
    if baseline.enterprise_value:
        lines.append(f"- **Enterprise Value:** {baseline.enterprise_value}")
    if baseline.valuation_multiple:
        lines.append(f"- **Valuation Multiple:** {baseline.valuation_multiple}")
    if baseline.holdback_and_survival:
        lines.append(f"- **Holdback & Survival Framework:** {baseline.holdback_and_survival}")
    if baseline.net_debt_definition:
        lines.append(f"- **Net Debt Definition:** {baseline.net_debt_definition}")
    if baseline.transaction_expense_definition:
        lines.append(f"- **Transaction Expense Definition:** {baseline.transaction_expense_definition}")
    lines.append("")
    if baseline.raw_summary:
        lines.append(baseline.raw_summary)
        lines.append("")

    counts = {sev: sum(1 for r in red_flags if r.severity == sev) for sev in ("Critical", "High", "Medium", "Low")}
    lines.append(
        f"Total confirmed red flags: **{len(red_flags)}** "
        f"(Critical: {counts['Critical']}, High: {counts['High']}, Medium: {counts['Medium']}, Low: {counts['Low']}). "
        f"Cleared / non-issue items reviewed: **{len(cleared_items)}**."
    )
    lines.append("")

    lines.append("### Summary Table")
    lines.append("")
    lines.append("| Issue ID | Risk Category | Severity | Title | Estimated Exposure | Source Document(s) |")
    lines.append("|---|---|---|---|---|---|")
    for rf in red_flags:
        lines.append(
            f"| {rf.issue_id} | {rf.category} | {rf.severity} | {rf.title} | "
            f"{_format_exposure(rf)} | {_format_source_docs(rf)} |"
        )
    if not red_flags:
        lines.append("| — | — | — | No confirmed red flags | — | — |")
    lines.append("")

    lines.append("## 2. Detailed Red Flag Analysis by Risk Category")
    lines.append("")
    by_cat: Dict[str, List[FindingRecord]] = {}
    for rf in red_flags:
        by_cat.setdefault(rf.category, []).append(rf)

    for cat in _ordered_categories(red_flags):
        lines.append(f"### {cat}")
        lines.append("")
        items = by_cat.get(cat, [])
        if not items:
            lines.append(f"*No material red flags identified in {cat} based on reviewed materials.*")
            lines.append("")
            continue
        for rf in items:
            lines.append(f"#### [{rf.issue_id}] {rf.title}")
            lines.append(f"- **Severity:** {rf.severity}")
            lines.append(f"- **Source Document(s):** {_format_source_docs(rf)}")
            lines.append(f"- **Estimated Financial Exposure:** {_format_exposure(rf)}")
            lines.append(f"- **Analysis & Supporting Evidence:** {rf.summary}")
            for q in rf.verified_quotes:
                loc = f" ({q['location']})" if q.get("location") else ""
                lines.append(f"  > \"{q['quote']}\" — `{q['doc_id']}`{loc}")
            if rf.recommended_action:
                lines.append(f"- **Recommended Action / Remedies:** {rf.recommended_action}")
            if rf.open_questions:
                lines.append(f"- **Open Questions:** {rf.open_questions}")
            lines.append("")

    lines.append("## 3. Non-Issues / Cleared Diligence Items")
    lines.append("")
    if cleared_items:
        for ci in cleared_items:
            lines.append(f"#### [{ci.issue_id}] {ci.title}")
            lines.append(f"- **Category:** {ci.category}")
            lines.append(f"- **Source Document(s):** {_format_source_docs(ci)}")
            lines.append(f"- **Assessment:** {ci.summary}")
            for q in ci.verified_quotes:
                loc = f" ({q['location']})" if q.get("location") else ""
                lines.append(f"  > \"{q['quote']}\" — `{q['doc_id']}`{loc}")
            lines.append("")
    else:
        lines.append("*No cleared or non-issue items recorded.*")
        lines.append("")

    out.write_text("\n".join(lines), encoding="utf-8")
    return out


# ---------- Top-Level Compiler ----------


def compile_deliverables(
    deliverables: Dict[str, str],
    output_dir: str | Path,
    baseline: DealBaselineCard,
    findings: List[FindingRecord],
    docs_by_id: Dict[str, DocRecord],
) -> Dict[str, str]:
    """Verify findings once, then write every requested deliverable (.docx, .xlsx, .md)."""
    red_flags, cleared_items = verify_findings_register(findings, docs_by_id)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    written: Dict[str, str] = {}
    for logical_name, rel_filename in deliverables.items():
        target = out_dir / rel_filename
        suffix = target.suffix.lower()
        if suffix == ".docx":
            write_memo_docx(target, baseline, red_flags, cleared_items)
        elif suffix == ".xlsx":
            write_tracker_xlsx(target, red_flags)
        elif suffix == ".md":
            write_report_md(target, baseline, red_flags, cleared_items)
        else:
            raise ValueError(f"Unsupported deliverable format {suffix!r} for {logical_name!r} ({rel_filename})")
        written[logical_name] = str(target)
    return written
