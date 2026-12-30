"""Pipeline module: Exhaustive Document Triage + Cross-Document QA (`flat_exhaustive`).

Designed for small-to-compact Virtual Data Rooms (e.g., Project Ridgeline, <= 50
documents) where reading 100% of documents and running parallel 3-hop
cross-document verification achieves maximum recall at low token cost.

Exposes both:
  - `run_flat_exhaustive(...)` -> `FlatExhaustiveResult`
  - `make_flat_exhaustive_tool(...)` -> `ToolSpec` (`flat_exhaustive_search`)

Pure Python 3.9+ stdlib. Zero rubric/criteria leakage.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from dealroom_harness.llm import BudgetExceeded, ScriptedLM
from dealroom_harness.pipelines.cross_doc_qa import (
    build_verification_questions,
    verify_cross_doc,
)
from dealroom_harness.pipelines.doc_triage import triage_room
from dealroom_harness.types import (
    DealBaselineCard,
    DocRecord,
    DocWindow,
    FindingRecord,
    LMCallable,
    SearchResult,
    ToolSpec,
    TriageCard,
)

SearchFn = Callable[..., List[SearchResult]]
ReadFn = Callable[..., DocWindow]


@dataclass
class FlatExhaustiveConfig:
    """Hyperparameters and guardrails for `flat_exhaustive` VDR search."""

    max_qa_questions: Optional[int] = None
    hop_budget: int = 3
    max_workers: int = 6

    @classmethod
    def from_env(cls, *, doc_count: int = 0, **overrides: Any) -> "FlatExhaustiveConfig":
        raw_max_q = os.environ.get("DEALROOM_MAX_QA_QUESTIONS", "").strip()
        max_q: Optional[int] = None
        if raw_max_q:
            try:
                max_q = max(1, int(raw_max_q))
            except ValueError:
                max_q = None
        elif doc_count > 0:
            max_q = 55 if doc_count <= 50 else 60

        raw_workers = os.environ.get("DEALROOM_CONCURRENCY", "6").strip()
        try:
            workers = max(1, int(raw_workers))
        except ValueError:
            workers = 6

        cfg = cls(max_qa_questions=max_q, max_workers=workers)
        for k, v in overrides.items():
            if hasattr(cfg, k) and v is not None:
                setattr(cfg, k, v)
        return cfg


@dataclass
class FlatExhaustiveResult:
    """Output of a `flat_exhaustive` VDR exploration run."""

    findings: List[FindingRecord] = field(default_factory=list)
    triage_cards: List[TriageCard] = field(default_factory=list)
    questions: List[str] = field(default_factory=list)
    workers_used: int = 1
    budget_stopped: bool = False

    @property
    def lost_to_errors(self) -> int:
        return sum(1 for x in self.findings if x.error)

    def to_dict(self) -> Dict[str, Any]:
        red_flags = [f for f in self.findings if f.status == "confirmed_red_flag"]
        cleared = [f for f in self.findings if f.status == "cleared_non_issue"]
        return {
            "strategy": "flat_exhaustive",
            "triage_count": len(self.triage_cards),
            "questions_evaluated": len(self.questions),
            "findings_total": len(self.findings),
            "confirmed_red_flags": len(red_flags),
            "cleared_non_issues": len(cleared),
            "workers_used": self.workers_used,
            "budget_stopped": self.budget_stopped,
            "lost_to_errors": self.lost_to_errors,
            "questions": list(self.questions),
            "findings": [asdict(f) for f in self.findings],
        }


def run_flat_exhaustive(
    docs: Sequence[DocRecord],
    baseline: DealBaselineCard,
    manifest: Dict[str, Any],
    search_fn: SearchFn,
    read_fn: ReadFn,
    lm: LMCallable,
    *,
    triage_cards: Optional[Sequence[TriageCard]] = None,
    config: Optional[FlatExhaustiveConfig] = None,
    baseline_context: str = "",
    focus_filter: Optional[str] = None,
) -> FlatExhaustiveResult:
    """Run exhaustive document triage + bounded multi-hop Cross-Doc QA."""
    docs_list = list(docs)
    docs_by_id: Dict[str, DocRecord] = {d.doc_id: d for d in docs_list}
    cfg = config or FlatExhaustiveConfig.from_env(doc_count=len(docs_list))

    budget_stopped = False
    if triage_cards is not None:
        cards = list(triage_cards)
    else:
        try:
            cards = triage_room(docs_list, baseline, lm)
        except BudgetExceeded:
            return FlatExhaustiveResult(budget_stopped=True)

    questions = build_verification_questions(
        baseline,
        cards,
        manifest,
        max_questions=cfg.max_qa_questions,
    )
    if focus_filter and focus_filter.strip():
        needle = focus_filter.strip().lower()
        filtered = [q for q in questions if needle in q.lower()]
        if filtered:
            questions = filtered

    if not questions:
        return FlatExhaustiveResult(
            findings=[],
            triage_cards=cards,
            questions=[],
            workers_used=1,
        )

    workers = 1 if isinstance(lm, ScriptedLM) else max(1, min(cfg.max_workers, len(questions)))
    findings: List[FindingRecord] = []

    def _verify_one(q: str) -> FindingRecord:
        return verify_cross_doc(
            q,
            search_fn,
            read_fn,
            docs_by_id,
            lm,
            hop_budget=cfg.hop_budget,
            baseline_context=baseline_context,
        )

    if workers <= 1 or len(questions) <= 1:
        for q in questions:
            try:
                findings.append(_verify_one(q))
            except BudgetExceeded:
                budget_stopped = True
                break
    else:
        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                findings = list(pool.map(_verify_one, questions))
        except BudgetExceeded:
            budget_stopped = True

    return FlatExhaustiveResult(
        findings=findings,
        triage_cards=cards,
        questions=questions,
        workers_used=workers,
        budget_stopped=budget_stopped,
    )


def export_flat_trace(result: FlatExhaustiveResult, output_path: Path) -> Path:
    """Persist an inspectable `flat_exhaustive_trace.json` artifact."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    return output_path


def make_flat_exhaustive_tool(
    docs: Sequence[DocRecord],
    baseline: DealBaselineCard,
    manifest: Dict[str, Any],
    search_fn: SearchFn,
    read_fn: ReadFn,
    lm: LMCallable,
    *,
    triage_cards: Optional[Sequence[TriageCard]] = None,
    config: Optional[FlatExhaustiveConfig] = None,
    baseline_context: str = "",
) -> ToolSpec:
    """Wrap `flat_exhaustive` as a standalone read-only `ToolSpec` for agent or harness invocation."""
    docs_list = list(docs)
    base_cfg = config or FlatExhaustiveConfig.from_env(doc_count=len(docs_list))

    def _fn(
        max_qa_questions: Optional[int] = None,
        hop_budget: Optional[int] = None,
        focus_filter: Optional[str] = None,
    ) -> Dict[str, Any]:
        run_cfg = FlatExhaustiveConfig(
            max_qa_questions=max_qa_questions if max_qa_questions is not None else base_cfg.max_qa_questions,
            hop_budget=hop_budget if hop_budget is not None else base_cfg.hop_budget,
            max_workers=base_cfg.max_workers,
        )
        res = run_flat_exhaustive(
            docs_list,
            baseline,
            manifest,
            search_fn,
            read_fn,
            lm,
            triage_cards=triage_cards,
            config=run_cfg,
            baseline_context=baseline_context,
            focus_filter=focus_filter,
        )
        return res.to_dict()

    return ToolSpec(
        name="flat_exhaustive_search",
        description=(
            "Run exhaustive document triage and parallel multi-hop cross-document QA "
            "across the VDR (optimal for compact data rooms <= 50 documents)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "max_qa_questions": {
                    "type": "integer",
                    "description": "Maximum number of cross-document verification questions to evaluate.",
                },
                "hop_budget": {
                    "type": "integer",
                    "description": "Maximum search/read hops per verification question (default 3).",
                },
                "focus_filter": {
                    "type": "string",
                    "description": "Optional substring filter to restrict QA questions to a topic or entity.",
                },
            },
        },
        fn=_fn,
        read_only=True,
    )
