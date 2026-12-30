"""Persistent Findings Register for M&A due-diligence sessions."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from dealroom_harness.types import FindingRecord, ToolSpec

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _norm_key(title: str) -> str:
    return re.sub(r"\s+", " ", (title or "").strip()).lower()


class FindingsStore:
    """Stores confirmed red flags and cleared diligence items isolated per `memory_dir`."""

    def __init__(self, memory_dir: Optional[Path] = None) -> None:
        self.memory_dir = Path(memory_dir).resolve() if memory_dir is not None else None
        self._path: Optional[Path] = (self.memory_dir / "findings.json") if self.memory_dir else None
        self._items: List[FindingRecord] = []
        if self._path and self._path.is_file():
            self._load()

    def _load(self) -> None:
        assert self._path is not None
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self._items = [
                    FindingRecord(
                        issue_id=str(row.get("issue_id", "")),
                        title=str(row.get("title", "")),
                        status=str(row.get("status", "confirmed_red_flag")),
                        category=str(row.get("category", "Contractual/Commercial")),
                        severity=str(row.get("severity", "Medium")),
                        summary=str(row.get("summary", "")),
                        financial_exposure=str(row.get("financial_exposure", "")),
                        exposure_usd=row.get("exposure_usd"),
                        support_docs=list(row.get("support_docs") or []),
                        verified_quotes=list(row.get("verified_quotes") or []),
                        recommended_action=str(row.get("recommended_action", "")),
                        open_questions=str(row.get("open_questions", "")),
                    )
                    for row in raw
                    if isinstance(row, dict)
                ]
        except Exception:
            self._items = []

    def _save(self) -> None:
        if self._path is None or self.memory_dir is None:
            return
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        payload = json.dumps([asdict(x) for x in self._items], indent=2, ensure_ascii=False)
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(self._path)

    def _next_id(self, status: str) -> str:
        prefix = "CL" if status == "cleared_non_issue" else "RF"
        used = {x.issue_id for x in self._items}
        n = 1
        while f"{prefix}-{n:02d}" in used:
            n += 1
        return f"{prefix}-{n:02d}"

    def upsert_finding(
        self,
        title: str,
        category: str,
        severity: str,
        summary: str,
        financial_exposure: str = "",
        exposure_usd: Optional[float] = None,
        support_docs: Optional[List[str]] = None,
        verified_quotes: Optional[List[Dict[str, str]]] = None,
        recommended_action: str = "",
        open_questions: str = "",
        issue_id: str = "",
        status: str = "confirmed_red_flag",
    ) -> str:
        """Insert or update a finding in the persistent register."""
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("title must be non-empty")
        clean_status = status if status in ("confirmed_red_flag", "cleared_non_issue", "unsubstantiated") else "confirmed_red_flag"
        t_key = _norm_key(clean_title)

        existing_idx: Optional[int] = None
        for idx, rec in enumerate(self._items):
            if (issue_id and rec.issue_id == issue_id) or (_norm_key(rec.title) == t_key and rec.status == clean_status):
                existing_idx = idx
                break

        assigned_id = (
            self._items[existing_idx].issue_id
            if existing_idx is not None
            else (issue_id.strip() or self._next_id(clean_status))
        )
        record = FindingRecord(
            issue_id=assigned_id,
            title=clean_title,
            status=clean_status,
            category=category.strip() or "Contractual/Commercial",
            severity=severity.strip() or "Medium",
            summary=summary.strip(),
            financial_exposure=financial_exposure.strip(),
            exposure_usd=float(exposure_usd) if exposure_usd is not None else None,
            support_docs=list(support_docs or []),
            verified_quotes=list(verified_quotes or []),
            recommended_action=recommended_action.strip(),
            open_questions=open_questions.strip(),
        )
        if existing_idx is not None:
            self._items[existing_idx] = record
            verb = "Updated"
        else:
            self._items.append(record)
            verb = "Saved"
        self._save()
        return f"{verb} {record.status} [{record.issue_id}]: {record.title} ({record.severity}, {record.category})"

    def record_cleared_item(
        self,
        title: str,
        category: str,
        summary: str,
        support_docs: Optional[List[str]] = None,
        verified_quotes: Optional[List[Dict[str, str]]] = None,
        open_questions: str = "",
        issue_id: str = "",
    ) -> str:
        """Record a reviewed diligence item that is NOT a material red flag."""
        return self.upsert_finding(
            title=title,
            category=category,
            severity="Low",
            summary=summary,
            support_docs=support_docs,
            verified_quotes=verified_quotes,
            open_questions=open_questions,
            issue_id=issue_id,
            status="cleared_non_issue",
        )

    def list_all(self) -> List[FindingRecord]:
        return list(self._items)

    def recall(self, query: str) -> str:
        """Search saved findings by lexical overlap; never returns an empty string."""
        if not self._items:
            return "No saved findings yet."
        q = (query or "").strip().lower()
        q_terms = set(_TOKEN_RE.findall(q))
        scored: List[tuple[int, int, FindingRecord]] = []
        for idx, rec in enumerate(self._items):
            if not q or q == "*":
                scored.append((1, -idx, rec))
                continue
            blob = " ".join(
                [
                    rec.issue_id,
                    rec.title,
                    rec.category,
                    rec.severity,
                    rec.status,
                    rec.summary,
                    rec.financial_exposure,
                    " ".join(rec.support_docs),
                    rec.recommended_action,
                    rec.open_questions,
                ]
            ).lower()
            blob_terms = set(_TOKEN_RE.findall(blob))
            overlap = len(q_terms & blob_terms)
            if q in blob:
                overlap += 3
            if overlap > 0:
                scored.append((overlap, -idx, rec))
        if not scored:
            return f"No saved findings matched {query!r} (total saved: {len(self._items)})."
        scored.sort(key=lambda t: (-t[0], t[1]))
        lines: List[str] = []
        for _, _, rec in scored[:15]:
            docs = ", ".join(rec.support_docs) if rec.support_docs else "none"
            exp = f" | Exposure: {rec.financial_exposure}" if rec.financial_exposure else ""
            lines.append(
                f"[{rec.issue_id}] ({rec.status} | {rec.severity} | {rec.category}) {rec.title}{exp}\n"
                f"  Summary: {rec.summary}\n"
                f"  Docs: {docs}"
            )
        return "\n".join(lines)

    def load_memory_prompt(self) -> str:
        """Render a concise summary of saved findings for system-prompt grounding."""
        if not self._items:
            return ""
        reds = [r for r in self._items if r.status == "confirmed_red_flag"]
        cleared = [r for r in self._items if r.status == "cleared_non_issue"]
        lines = [
            f"Saved Findings Register ({len(reds)} confirmed red flag(s), {len(cleared)} cleared item(s)):"
        ]
        for r in reds[:25]:
            exp = f" [{r.financial_exposure}]" if r.financial_exposure else ""
            lines.append(f"- [{r.issue_id}] {r.severity} | {r.category}: {r.title}{exp}")
        for c in cleared[:15]:
            lines.append(f"- [{c.issue_id}] CLEARED | {c.category}: {c.title}")
        return "\n".join(lines)


def make_memory_tools(store: FindingsStore, documents_dir: Optional[Path] = None, files_dir: Optional[Path] = None) -> List[ToolSpec]:
    """Return ToolSpecs for reading/writing the FindingsStore (read_only=True so never blocked).

    With `documents_dir`, a red flag is only saved when its quotes are word for word in the files (see proof.py).
    With `files_dir` (or `documents_dir`), files can be given by number.
    """
    room = files_dir or documents_dir

    def _names(docs: Any) -> List[str]:
        if room is None:
            return [str(d) for d in docs or []]
        from tools.file_numbers import of_folder

        numbers = of_folder(room)
        return [numbers.name(d) for d in docs or []]

    file_ref = {"type": ["integer", "string"], "description": "File number, for example 177"}
    quotes_schema = {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {"file": file_ref, "quote": {"type": "string"}},
            "required": ["file", "quote"],
        },
    }

    def _proven(quotes: Any, support_docs: Optional[List[str]]) -> tuple[List[Dict[str, str]], List[str]]:
        from dealroom_harness.agent.proof import check_quotes

        assert documents_dir is not None
        found = check_quotes(quotes, documents_dir)
        named = {Path(str(d)).name.lower() for d in support_docs or []}
        return found, list(support_docs or []) + [q["doc_id"] for q in found if Path(q["doc_id"]).name.lower() not in named]

    def _upsert(
        title: str,
        category: str,
        severity: str,
        summary: str,
        financial_exposure: str = "",
        exposure_usd: Optional[float] = None,
        support_docs: Optional[List[str]] = None,
        verified_quotes: Optional[List[Dict[str, str]]] = None,
        recommended_action: str = "",
        open_questions: str = "",
        issue_id: str = "",
        quotes: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        support_docs = _names(support_docs)
        if documents_dir is not None:
            verified_quotes, support_docs = _proven(quotes, support_docs)
        return store.upsert_finding(
            title=title,
            category=category,
            severity=severity,
            summary=summary,
            financial_exposure=financial_exposure,
            exposure_usd=exposure_usd,
            support_docs=support_docs,
            verified_quotes=verified_quotes,
            recommended_action=recommended_action,
            open_questions=open_questions,
            issue_id=issue_id,
            status="confirmed_red_flag",
        )

    def _record_cleared(
        title: str,
        category: str,
        summary: str,
        support_docs: Optional[List[str]] = None,
        open_questions: str = "",
        issue_id: str = "",
        quotes: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        support_docs = _names(support_docs)
        verified_quotes: Optional[List[Dict[str, str]]] = None
        if documents_dir is not None and quotes:  # optional here, but a wrong quote is refused all the same
            verified_quotes, support_docs = _proven(quotes, support_docs)
        return store.record_cleared_item(
            title=title,
            category=category,
            summary=summary,
            support_docs=support_docs,
            verified_quotes=verified_quotes,
            open_questions=open_questions,
            issue_id=issue_id,
        )

    def _recall(query: str = "") -> str:
        return store.recall(query)

    return [
        ToolSpec(
            name="upsert_finding",
            description="Save or update a confirmed M&A due-diligence red flag in the persistent Findings Register."
            + (" Needs quotes copied word for word from the files; the code checks them and refuses the finding if one is not there." if documents_dir is not None else ""),
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "category": {"type": "string"},
                    "severity": {"type": "string", "enum": ["Critical", "High", "Medium", "Low"]},
                    "summary": {"type": "string"},
                    "financial_exposure": {"type": "string"},
                    "exposure_usd": {"type": "number"},
                    "support_docs": {"type": "array", "items": file_ref},
                    "recommended_action": {"type": "string"},
                    "open_questions": {"type": "string"},
                    "issue_id": {"type": "string"},
                    **({"quotes": quotes_schema} if documents_dir is not None else {}),
                },
                "required": ["title", "category", "severity", "summary", *(["quotes"] if documents_dir is not None else [])],
            },
            fn=_upsert,
            read_only=True,
        ),
        ToolSpec(
            name="record_cleared_item",
            description="Record a reviewed diligence item determined to be adequately addressed or standard practice (not a material red flag).",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "category": {"type": "string"},
                    "summary": {"type": "string"},
                    "support_docs": {"type": "array", "items": file_ref},
                    "open_questions": {"type": "string"},
                    "issue_id": {"type": "string"},
                    **({"quotes": quotes_schema} if documents_dir is not None else {}),
                },
                "required": ["title", "category", "summary"],
            },
            fn=_record_cleared,
            read_only=True,
        ),
        ToolSpec(
            name="recall_findings",
            description="Search saved red flags and cleared items in the Findings Register by keyword (empty query lists all).",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                },
                "required": [],
            },
            fn=_recall,
            read_only=True,
        ),
    ]
