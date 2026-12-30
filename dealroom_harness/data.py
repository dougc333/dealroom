"""Multi-format VDR corpus loader, strict task.json splitter, and deterministic quote verifier.

Security / Benchmark Integrity:
  `load_task_for_solver()` NEVER reads or exposes `criteria[]`.
  Only `load_eval_answer_key()` (used exclusively inside `dealroom_harness.eval`) loads `criteria[]`.
"""

from __future__ import annotations

import difflib
import email
import email.policy
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dealroom_harness.types import (
    CriterionSpec,
    DocRecord,
    EmailRecord,
    EvalAnswerKey,
    SolverTaskInput,
)
from tools.bm25_docs import _natural, extract_docx_lines, extract_pptx_lines
from tools.room_manifest import classify_document
from tools.xlsx_tools import NS, _col_name, list_sheets, parse_workbook

_SMART_TRANS = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u00a0": " ",
        "\u200b": "",
    }
)

_INNER_HEADER_PREFIXES = ("Received:", "From:", "To:", "Date:", "Subject:")
_WORD_RE = re.compile(r"\S+")


def _task_id_from_path(task_json_path: Path, raw: Dict[str, Any]) -> str:
    explicit = raw.get("task_id")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    parent = task_json_path.parent
    grand = parent.parent
    if grand.name and grand.name != "tasks":
        return f"{grand.name}/{parent.name}"
    return parent.name


def _normalize_deliverables(raw_deliv: Any) -> Dict[str, str]:
    if isinstance(raw_deliv, dict):
        return {str(k): str(v) for k, v in raw_deliv.items()}
    if isinstance(raw_deliv, list):
        return {str(item): str(item) for item in raw_deliv}
    return {}


def load_task_for_solver(task_json_path: str | Path) -> SolverTaskInput:
    """Load task metadata for solver pipelines/agents. NEVER includes `criteria`."""
    p = Path(task_json_path).expanduser().resolve()
    raw = json.loads(p.read_text(encoding="utf-8"))
    # Explicitly drop criteria immediately on load
    raw.pop("criteria", None)
    docs_dir = (p.parent / "documents").resolve()
    return SolverTaskInput(
        task_id=_task_id_from_path(p, raw),
        title=str(raw.get("title") or ""),
        work_type=str(raw.get("work_type") or ""),
        tags=[str(t) for t in (raw.get("tags") or [])],
        instructions=str(raw.get("instructions") or ""),
        deliverables=_normalize_deliverables(raw.get("deliverables")),
        documents_dir=str(docs_dir),
    )


def load_eval_answer_key(task_json_path: str | Path) -> EvalAnswerKey:
    """Load sealed grading rubric (ONLY for dealroom_harness.eval)."""
    p = Path(task_json_path).expanduser().resolve()
    raw = json.loads(p.read_text(encoding="utf-8"))
    criteria: List[CriterionSpec] = []
    for c in raw.get("criteria") or []:
        delivs = c.get("deliverables") or []
        if isinstance(delivs, str):
            delivs = [delivs]
        criteria.append(
            CriterionSpec(
                id=str(c.get("id") or ""),
                title=str(c.get("title") or ""),
                deliverables=[str(d) for d in delivs],
                match_criteria=str(c.get("match_criteria") or ""),
            )
        )
    return EvalAnswerKey(
        task_id=_task_id_from_path(p, raw),
        title=str(raw.get("title") or ""),
        deliverables=_normalize_deliverables(raw.get("deliverables")),
        criteria=criteria,
    )


def _norm_text(text: str) -> str:
    s = (text or "").translate(_SMART_TRANS).lower()
    return re.sub(r"\s+", " ", s).strip()


def same_numbers(quote: str, passage: str) -> bool:
    """Every number of the quote is in the passage. A loose match may forgive a typo, but never another amount or date."""
    numbers = lambda t: {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}
    return numbers(quote) <= numbers(passage)


def verify_quote_in_text(quote: str, source_text: str, threshold: float = 0.88) -> bool:
    """$0 deterministic quote verifier using normalization + word-window SequenceMatcher."""
    nq = _norm_text(quote).strip('"\' ')
    if len(nq) < 8:
        return False
    ns = _norm_text(source_text)
    if not ns:
        return False
    if len(nq) >= 12 and nq in ns:
        return True

    q_words = nq.split()
    s_words = ns.split()
    q_len = len(q_words)
    if not q_words or not s_words:
        return False

    # Fast exact check when a short (8-11 char) quote matches exactly on token boundaries.
    if q_len <= len(s_words) and nq in ns:
        if re.search(rf"(?<!\w){re.escape(nq)}(?!\w)", ns):
            return True

    # For large documents, anchor candidate windows on occurrences of informative query words
    # so fuzzy matching stays fast without losing recall.
    n_src = len(s_words)
    win_sizes = [q_len]
    if q_len >= 4:
        win_sizes.append(q_len + 1)
        win_sizes.append(q_len - 1)

    candidate_starts: List[int] = []
    if n_src <= 600:
        candidate_starts = list(range(0, n_src))
    else:
        q_set = sorted(set(q_words), key=len, reverse=True)
        # Pick up to 3 longest query words as anchors.
        anchors = [w for w in q_set[:3] if len(w) >= 3] or q_set[:2]
        seen_starts = set()
        for idx, sw in enumerate(s_words):
            if sw in anchors or (len(sw) >= 4 and any(a in sw or sw in a for a in anchors)):
                lo = max(0, idx - q_len)
                hi = min(n_src - 1, idx + 1)
                for st in range(lo, hi + 1):
                    if st not in seen_starts:
                        seen_starts.add(st)
                        candidate_starts.append(st)
                        if len(candidate_starts) >= 1200:
                            break
            if len(candidate_starts) >= 1200:
                break
        if not candidate_starts:
            return False

    sm = difflib.SequenceMatcher(None, nq, "")
    for st in candidate_starts:
        for wlen in win_sizes:
            end = st + wlen
            if end > n_src or wlen <= 0:
                continue
            cand = " ".join(s_words[st:end])
            # Quick length filter: ratio can't reach threshold if lengths differ too much.
            if abs(len(cand) - len(nq)) > max(4, int((1.0 - threshold) * len(nq) * 2.5)):
                continue
            sm.set_seq2(cand)
            if sm.real_quick_ratio() < threshold:
                continue
            if sm.quick_ratio() < threshold:
                continue
            ratio = sm.ratio()
            if ratio >= threshold and same_numbers(nq, cand):
                return True
    return False


def _fast_sheet_names(path: Path) -> List[str]:
    with zipfile.ZipFile(path) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
    sheets_el = wb.find(NS + "sheets")
    if sheets_el is None:
        return []
    return [sh.attrib.get("name", "") for sh in sheets_el.findall(NS + "sheet")]


def _format_cell_value(val: Any) -> str:
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, float):
        return f"{val:,.4f}".rstrip("0").rstrip(".")
    return re.sub(r"\s+", " ", str(val)).strip()


def _extract_xlsx(path: Path) -> Tuple[List[str], List[Dict[str, Any]]]:
    try:
        parsed = parse_workbook(str(path))
        meta = list_sheets(str(path))
        sheet_meta = meta.get("sheets") or []
    except Exception:
        try:
            names = _fast_sheet_names(path)
        except Exception:
            names = []
        lines = [f"[Sheet: {n}]" for n in names if n]
        return lines, [{"name": n} for n in names if n]

    lines: List[str] = []
    for s in parsed:
        hr = s.detect_header_row()
        hdrs = s.headers(hr)
        for r in range(1, s.maxr + 1):
            parts: List[str] = []
            for c in range(1, s.maxc + 1):
                val = s.get(r, c)
                formula = s.formulas.get((r, c))
                if (val is None or val == "") and not formula:
                    continue
                coord = f"{_col_name(c)}{r}"
                col_label = hdrs.get(c) or f"Col{_col_name(c)}"
                if val is not None and val != "":
                    val_str = _format_cell_value(val)
                    if r == hr:
                        entry = val_str
                    else:
                        entry = f"{col_label}: {val_str}"
                else:
                    entry = f"{col_label}: "
                if formula:
                    entry = f"{entry} [FORMULA {coord}={formula}]"
                parts.append(entry)
            if parts:
                lines.append(f"[Sheet: {s.name} | R{r}] " + " | ".join(parts))
    return lines, sheet_meta


def _split_addresses(raw: str) -> List[str]:
    if not raw:
        return []
    return [part.strip() for part in re.split(r"[,;]+", raw) if part.strip()]


def _extract_eml(path: Path, rel: str, email_idx: int) -> Tuple[List[str], EmailRecord]:
    raw = path.read_bytes()
    msg = email.message_from_bytes(raw, policy=email.policy.compat32)
    subj = re.sub(r"\s+", " ", str(msg.get("Subject", "") or "")).strip()
    sender = re.sub(r"\s+", " ", str(msg.get("From", "") or "")).strip()
    to_hdr = re.sub(r"\s+", " ", str(msg.get("To", "") or "")).strip()
    cc_hdr = re.sub(r"\s+", " ", str(msg.get("Cc", "") or "")).strip()
    date_hdr = re.sub(r"\s+", " ", str(msg.get("Date", "") or "")).strip()

    body_parts: List[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                if payload is not None:
                    charset = part.get_content_charset() or "utf-8"
                    body_parts.append(payload.decode(charset, errors="replace"))
    else:
        payload = msg.get_payload(decode=True)
        if payload is not None:
            charset = msg.get_content_charset() or "utf-8"
            body_parts.append(payload.decode(charset, errors="replace"))
        else:
            raw_payload = msg.get_payload()
            if isinstance(raw_payload, str):
                body_parts.append(raw_payload)

    body = "\n".join(body_parts).strip()
    lstripped = body.lstrip()
    if (not subj or not sender) and lstripped.startswith(_INNER_HEADER_PREFIXES):
        inner = email.message_from_string(lstripped, policy=email.policy.compat32)
        subj = subj or re.sub(r"\s+", " ", str(inner.get("Subject", "") or "")).strip()
        sender = sender or re.sub(r"\s+", " ", str(inner.get("From", "") or "")).strip()
        to_hdr = to_hdr or re.sub(r"\s+", " ", str(inner.get("To", "") or "")).strip()
        cc_hdr = cc_hdr or re.sub(r"\s+", " ", str(inner.get("Cc", "") or "")).strip()
        date_hdr = date_hdr or re.sub(r"\s+", " ", str(inner.get("Date", "") or "")).strip()
        inner_payload = inner.get_payload()
        if isinstance(inner_payload, str):
            body = inner_payload.strip()
        elif inner.is_multipart():
            inner_parts: List[str] = []
            for part in inner.walk():
                if part.get_content_type() == "text/plain":
                    pl = part.get_payload(decode=True)
                    if pl is not None:
                        inner_parts.append(pl.decode("utf-8", errors="replace"))
            if inner_parts:
                body = "\n".join(inner_parts).strip()

    headers_block = [
        f"From: {sender}" if sender else "",
        f"To: {to_hdr}" if to_hdr else "",
        f"Cc: {cc_hdr}" if cc_hdr else "",
        f"Date: {date_hdr}" if date_hdr else "",
        f"Subject: {subj}" if subj else "",
    ]
    lines = [ln for ln in headers_block if ln]
    for ln in body.splitlines():
        cleaned = ln.strip()
        if cleaned:
            lines.append(cleaned)

    rec = EmailRecord(
        id=f"eml-{email_idx:04d}",
        rel_path=rel,
        date=date_hdr,
        sender=sender,
        to=_split_addresses(to_hdr),
        cc=_split_addresses(cc_hdr),
        subject=subj,
        body=body,
    )
    return lines, rec


def _extract_text_lines(path: Path) -> List[str]:
    txt = path.read_text(encoding="utf-8", errors="replace")
    return [ln.strip() for ln in txt.splitlines() if ln.strip()]


def load_vdr_corpus(documents_dir: str | Path) -> Tuple[List[DocRecord], List[EmailRecord]]:
    """Walk `documents_dir` and extract all supported VDR documents into DocRecord + EmailRecord lists.

    Ignores hidden files (`.DS_Store`, `~$*`) and never reads `task.json`.
    """
    root = Path(documents_dir).expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Documents directory not found: {root}")

    files = sorted(
        (
            p
            for p in root.rglob("*")
            if p.is_file()
            and not p.name.startswith((".", "~$"))
            and p.name != "task.json"
        ),
        key=lambda p: _natural(str(p.relative_to(root))),
    )

    docs: List[DocRecord] = []
    emails: List[EmailRecord] = []

    for path in files:
        rel = path.relative_to(root).as_posix()
        ext = path.suffix.lower()
        doc_type, is_anchor = classify_document(rel, ext)
        sheets: Optional[List[Dict[str, Any]]] = None
        meta: Dict[str, Any] = {"size_bytes": path.stat().st_size}
        title = path.name

        try:
            if ext == ".docx":
                lines = extract_docx_lines(path)
            elif ext == ".pptx":
                lines = extract_pptx_lines(path)
            elif ext == ".xlsx":
                lines, sheets = _extract_xlsx(path)
                meta["sheet_count"] = len(sheets)
            elif ext == ".eml":
                lines, eml_rec = _extract_eml(path, rel, len(emails) + 1)
                emails.append(eml_rec)
                if eml_rec.subject:
                    title = eml_rec.subject
                meta["email_id"] = eml_rec.id
                meta["date"] = eml_rec.date
                meta["sender"] = eml_rec.sender
            else:
                lines = _extract_text_lines(path)
        except Exception as exc:
            lines = []
            meta["parse_error"] = f"{type(exc).__name__}: {exc}"

        text = "\n".join(lines)
        docs.append(
            DocRecord(
                doc_id=rel,
                rel_path=rel,
                title=title,
                ext=ext or "(none)",
                doc_type=doc_type,
                is_anchor=is_anchor,
                text=text,
                lines=lines,
                sheets=sheets,
                meta=meta,
            )
        )

    return docs, emails
