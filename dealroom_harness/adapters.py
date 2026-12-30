"""Single clean boundary connecting dealroom_harness pipelines, agent, and evaluation."""

from __future__ import annotations

import json as _json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dealroom_harness.types import (
    AgentConfig,
    DealBaselineCard,
    DocRecord,
    DocWindow,
    FindingRecord,
    LMCallable,
    ParsedResponse,
    SearchResult,
    SolverTaskInput,
    ToolCall,
    ToolSpec,
    TriageCard,
)


# ---------- Part 1: Workflow Pipelines ----------


def run_bm25_build(docs: List[str]) -> Any:
    from dealroom_harness.pipelines.bm25 import build_bm25

    return build_bm25(docs)


def run_bm25_search(index: Any, query: str, k: int = 8) -> List[Tuple[int, float]]:
    from dealroom_harness.pipelines.bm25 import search_bm25

    return search_bm25(index, query, k=k)


def run_build_room_index(docs: List[DocRecord]) -> Any:
    from dealroom_harness.pipelines.room_index import build_room_index

    return build_room_index(docs)


def run_search_room(
    index: Any,
    query: str,
    k: int = 8,
    folder: Optional[str] = None,
) -> List[SearchResult]:
    from dealroom_harness.pipelines.room_index import search_room

    return search_room(index, query, k=k, folder=folder)


def run_read_doc(index: Any, doc_id: str, start_line: int = 1) -> DocWindow:
    from dealroom_harness.pipelines.room_index import read_doc

    return read_doc(index, doc_id, start_line=start_line)


def run_anchor_digest(
    docs: List[DocRecord],
    manifest: Dict[str, Any],
    lm: LMCallable,
    task_instructions: str = "",
) -> DealBaselineCard:
    from dealroom_harness.pipelines.anchor_digest import build_anchor_digest

    return build_anchor_digest(docs, manifest, lm, task_instructions=task_instructions)


def run_doc_triage(
    docs: List[DocRecord],
    baseline: DealBaselineCard,
    lm: LMCallable,
) -> List[TriageCard]:
    from dealroom_harness.pipelines.doc_triage import triage_room

    return triage_room(docs, baseline, lm)


def run_cross_doc_qa(
    question: str,
    search_fn: Any,
    read_fn: Any,
    docs_by_id: Dict[str, DocRecord],
    lm: LMCallable,
    hop_budget: int = 3,
    baseline_context: str = "",
) -> FindingRecord:
    from dealroom_harness.pipelines.cross_doc_qa import verify_cross_doc

    return verify_cross_doc(
        question,
        search_fn,
        read_fn,
        docs_by_id,
        lm,
        hop_budget=hop_budget,
        baseline_context=baseline_context,
    )


def run_compile_deliverables(
    deliverables: Dict[str, str],
    output_dir: str | Path,
    baseline: DealBaselineCard,
    findings: List[FindingRecord],
    docs_by_id: Dict[str, DocRecord],
) -> Dict[str, str]:
    from dealroom_harness.pipelines.deliverable_compiler import compile_deliverables

    return compile_deliverables(deliverables, output_dir, baseline, findings, docs_by_id)


def run_flat_exhaustive_search(
    docs: List[DocRecord],
    baseline: DealBaselineCard,
    manifest: Dict[str, Any],
    search_fn: Any,
    read_fn: Any,
    lm: LMCallable,
    *,
    triage_cards: Optional[List[TriageCard]] = None,
    config: Any = None,
    baseline_context: str = "",
) -> Any:
    from dealroom_harness.pipelines.flat_exhaustive import run_flat_exhaustive

    return run_flat_exhaustive(
        docs,
        baseline,
        manifest,
        search_fn,
        read_fn,
        lm,
        triage_cards=triage_cards,
        config=config,
        baseline_context=baseline_context,
    )


def run_beam_search(
    baseline: DealBaselineCard,
    docs_by_id: Dict[str, DocRecord],
    search_fn: Any,
    read_fn: Any,
    lm: LMCallable,
    *,
    triage_cards: Optional[List[TriageCard]] = None,
    config: Any = None,
    baseline_context: str = "",
    seed_queries: Optional[List[str]] = None,
) -> Any:
    from dealroom_harness.pipelines.beam_explorer import run_beam_exploration

    return run_beam_exploration(
        baseline,
        docs_by_id,
        search_fn,
        read_fn,
        lm,
        triage_cards=triage_cards or (),
        config=config,
        baseline_context=baseline_context,
        seed_queries=seed_queries or (),
    )


def run_beamsearch_qa(
    question: str,
    search_fn: Any,
    read_fn: Any,
    docs_by_id: Dict[str, DocRecord],
    lm: LMCallable,
    **options: Any,
) -> FindingRecord:
    from dealroom_harness.pipelines.beamsearch_qa import answer_beamsearch_qa

    return answer_beamsearch_qa(question, search_fn, read_fn, docs_by_id, lm, **options)


def run_beamsearch_cover(
    docs_by_id: Dict[str, DocRecord],
    search_fn: Any,
    lm: LMCallable,
    **options: Any,
) -> Any:
    from dealroom_harness.pipelines.beamsearch_cover import run_beamsearch_cover as cover

    return cover(docs_by_id, search_fn, lm, **options)


def run_beamsearch_digest(
    findings: List[FindingRecord],
    docs_by_id: Dict[str, DocRecord],
    lm: LMCallable,
) -> Any:
    from dealroom_harness.pipelines.beamsearch_digest import build_beamsearch_digest

    return build_beamsearch_digest(findings, docs_by_id, lm)


def run_beamsearch_review(
    digest: Any,
    documents_dir: str | Path,
    lm: LMCallable,
    **options: Any,
) -> Any:
    from dealroom_harness.pipelines.beamsearch_review import review_beamsearch_findings

    return review_beamsearch_findings(digest, documents_dir, lm, **options)


def run_mcts_search(
    baseline: DealBaselineCard,
    docs_by_id: Dict[str, DocRecord],
    search_fn: Any,
    read_fn: Any,
    lm: LMCallable,
    *,
    triage_cards: Optional[List[TriageCard]] = None,
    config: Any = None,
    baseline_context: str = "",
    focus_query: Optional[str] = None,
) -> Any:
    from dealroom_harness.pipelines.mcts_explorer import run_mcts_exploration

    return run_mcts_exploration(
        baseline,
        docs_by_id,
        search_fn,
        read_fn,
        lm,
        triage_cards=triage_cards or (),
        config=config,
        baseline_context=baseline_context,
        focus_query=focus_query,
    )


def make_search_pipeline_tools(
    docs: List[DocRecord],
    baseline: DealBaselineCard,
    manifest: Dict[str, Any],
    search_fn: Any,
    read_fn: Any,
    lm: LMCallable,
    *,
    triage_cards: Optional[List[TriageCard]] = None,
    baseline_context: str = "",
) -> List[ToolSpec]:
    """Return individual `ToolSpec` wrappers for `flat_exhaustive`, `beam_search`, and `mcts`."""
    from dealroom_harness.pipelines.beam_explorer import make_beam_search_tool
    from dealroom_harness.pipelines.flat_exhaustive import make_flat_exhaustive_tool
    from dealroom_harness.pipelines.mcts_explorer import make_mcts_tool

    docs_by_id = {d.doc_id: d for d in docs}
    cards = triage_cards or []
    return [
        make_flat_exhaustive_tool(
            docs,
            baseline,
            manifest,
            search_fn,
            read_fn,
            lm,
            triage_cards=triage_cards,
            baseline_context=baseline_context,
        ),
        make_beam_search_tool(
            baseline,
            docs_by_id,
            search_fn,
            read_fn,
            lm,
            triage_cards=cards,
            baseline_context=baseline_context,
        ),
        make_mcts_tool(
            baseline,
            docs_by_id,
            search_fn,
            read_fn,
            lm,
            triage_cards=cards,
            baseline_context=baseline_context,
        ),
    ]


# ---------- Part 2: Agent Harness ----------


def run_tool_registry(tools: List[ToolSpec]) -> Any:
    from dealroom_harness.agent.tools import ToolRegistry

    return ToolRegistry(tools)


def run_render_tools(schemas: List[Dict[str, Any]]) -> str:
    from dealroom_harness.agent.tools import render_tools

    return render_tools(schemas)


def run_parse_response(text: str) -> ParsedResponse:
    from dealroom_harness.agent.tools import parse_response

    return parse_response(text)


def run_format_tool_call(text: str, call: ToolCall) -> str:
    from dealroom_harness.agent.tools import format_tool_call

    return format_tool_call(text, call)


def run_agent_session(
    lm: LMCallable,
    tools: Optional[List[ToolSpec]],
    config: AgentConfig,
) -> Any:
    from dealroom_harness.agent.tools import MemorySession

    return MemorySession(lm, tools, config)


# ---------- End-to-End Zero-Leakage Task Solver ----------


def _seed_findings_store(store: Any, findings: List[FindingRecord]) -> None:
    """Populate a FindingsStore with initial Part 1 findings.

    Clears placeholder default IDs (`""`, `"RF-00"`, `"CL-00"`) so FindingsStore
    auto-assigns sequential IDs (`RF-01`, `RF-02`, ..., `CL-01`, `CL-02`, ...)
    instead of overwriting the same `"RF-00"` slot on every upsert.
    """
    for f in findings:
        if f.status == "unsubstantiated" or not (f.title or "").strip():
            continue
        raw_id = (f.issue_id or "").strip()
        seed_id = "" if raw_id in ("", "RF-00", "CL-00") else raw_id
        store.upsert_finding(
            title=f.title,
            category=f.category,
            severity=f.severity,
            summary=f.summary,
            financial_exposure=f.financial_exposure,
            exposure_usd=f.exposure_usd,
            support_docs=f.support_docs,
            verified_quotes=f.verified_quotes,
            recommended_action=f.recommended_action,
            open_questions=f.open_questions,
            issue_id=seed_id,
            status=f.status,
        )


def _format_baseline_brief(baseline: DealBaselineCard) -> str:
    lines = [
        f"Deal: {baseline.deal_name}",
        f"Buyer: {baseline.buyer} | Recipients: {baseline.buyer_recipients} | Counsel: {baseline.buyer_counsel}",
        f"Target: {baseline.target} | Subsidiaries: {', '.join(baseline.subsidiaries)}",
        f"Structure: {baseline.structure} | EV: {baseline.enterprise_value} | Multiple: {baseline.valuation_multiple}",
        f"Net Debt Definition: {baseline.net_debt_definition}",
        f"Transaction Expenses Definition: {baseline.transaction_expense_definition}",
        f"Holdback & Survival: {baseline.holdback_and_survival}",
    ]
    if baseline.headline_claims:
        lines.append("Headline Claims: " + " | ".join(baseline.headline_claims[:12]))
    return "\n".join(lines)


def _format_findings_brief(findings: List[FindingRecord]) -> str:
    if not findings:
        return "(none yet)"
    lines = []
    for f in findings:
        lines.append(
            f"- [{f.issue_id}] ({f.status} | {f.severity} | {f.category}) {f.title} "
            f"| Exposure: {f.financial_exposure} | Docs: {', '.join(f.support_docs)}"
        )
    return "\n".join(lines)


class _StageLog(List[Dict[str, Any]]):
    """The steps of a run. Adds to each one when it ended and what the model calls since the step before it cost."""

    def __init__(self, *lms: Any) -> None:
        super().__init__()
        self._dirs = {getattr(lm, "cache_dir", None) for lm in lms} - {None}
        self._spent = self._total()

    def _total(self) -> float:
        from dealroom_harness.llm import ledger_total_usd

        return sum(ledger_total_usd(d) for d in self._dirs)

    def append(self, event: Dict[str, Any]) -> None:
        import time

        now = self._total()
        event.setdefault("at", round(time.time(), 3))
        event.setdefault("cost_usd", round(now - self._spent, 6))
        self._spent = now
        super().append(event)


def run_solve_task(
    task_input: SolverTaskInput,
    output_dir: str | Path,
    lm: LMCallable,
    aux_lm: Optional[LMCallable] = None,
    use_confirmatory_agent: bool = True,
    max_agent_turns: int = 15,
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Orchestrate the full workflow-first pipeline strictly from SolverTaskInput."""
    from dealroom_harness.data import load_vdr_corpus
    from dealroom_harness.pipelines.cross_doc_qa import build_verification_questions
    from dealroom_harness.pipelines.deliverable_compiler import verify_findings_register
    from tools.room_manifest import get_room_manifest

    helper_lm = aux_lm if aux_lm is not None else lm
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    def _emit(stage: str, status: str, detail: str = "", duration_ms: float = 0.0) -> None:
        if on_progress is not None:
            try:
                on_progress({"stage": stage, "status": status, "detail": detail, "duration_ms": round(duration_ms, 1)})
            except Exception:
                pass

    # 1. Turn-0 Data Room Manifest
    import time as _time
    stage_events: List[Dict[str, Any]] = _StageLog(lm, helper_lm)
    _emit("manifest", "running", "Loading Turn-0 Data Room Manifest...")
    t_st = _time.perf_counter()
    manifest = get_room_manifest(task_input.documents_dir)
    _d_ms = (_time.perf_counter() - t_st) * 1000.0
    _m_det = f"Loaded Turn-0 manifest ({manifest.get('file_count', 0)} files, {manifest.get('estimated_tokens', 0)} tokens, mode={manifest.get('mode')})"
    stage_events.append({"stage": "manifest", "duration_ms": _d_ms, "detail": _m_det})
    _emit("manifest", "done", _m_det, _d_ms)

    # 2. Load corpus and open/build persistent SQLite BM25 index (fast cache reuse on large VDRs)
    import os as _os_idx
    from dealroom_harness.pipelines.room_index import build_or_open_vdr_index

    _emit("room_index", "running", "Opening/building persistent SQLite BM25 index...")
    t_st = _time.perf_counter()
    use_sqlite_idx = _os_idx.environ.get("DEALROOM_USE_SQLITE_INDEX", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    if use_sqlite_idx:
        room_index = build_or_open_vdr_index(task_input.documents_dir)
        docs = room_index.load_docs()
        idx_detail = f"Loaded {len(docs)} documents via persistent SQLite BM25 index ({room_index.db_path.name})"
    else:
        docs, _emails = load_vdr_corpus(task_input.documents_dir)
        room_index = run_build_room_index(docs)
        idx_detail = f"Indexed {len(docs)} documents in memory for BM25 search & read_doc"
    docs_by_id: Dict[str, DocRecord] = {d.doc_id: d for d in docs}
    _d_ms = (_time.perf_counter() - t_st) * 1000.0
    stage_events.append({"stage": "room_index", "duration_ms": _d_ms, "detail": idx_detail})
    _emit("room_index", "done", idx_detail, _d_ms)

    # 3. Pipeline 2: Anchor Digest -> DealBaselineCard
    _emit("anchor_digest", "running", "Extracting Deal Baseline Card from anchor documents...")
    t_st = _time.perf_counter()
    baseline = run_anchor_digest(
        docs,
        manifest,
        helper_lm,
        task_instructions=task_input.instructions,
    )
    _d_ms = (_time.perf_counter() - t_st) * 1000.0
    _a_det = f"Deal={baseline.deal_name or task_input.title} | Buyer={baseline.buyer} | Target={baseline.target} | EV={baseline.enterprise_value}"
    stage_events.append({"stage": "anchor_digest", "duration_ms": _d_ms, "detail": _a_det})
    _emit("anchor_digest", "done", _a_det, _d_ms)

    # 4. Strategy Router -> select flat_exhaustive vs. beam_search vs. mcts vs. matter_dossier_audit
    import os as _os
    from dealroom_harness.llm import ScriptedLM as _ScriptedLM, _resolve_budget_usd
    from dealroom_harness.pipelines.strategy_router import profile_vdr_corpus, recommend_strategy

    def _search_fn(query: str, k: int = 8, folder: Optional[str] = None) -> List[SearchResult]:
        return run_search_room(room_index, query, k=k, folder=folder)

    # Excel for every strategy: sheets among the search results, SQL and a formula check in the loop.
    if _os.environ.get("DEALROOM_EXCEL_SEARCH", "1").strip().lower() not in ("0", "false", "no", "off") and any(d.lower().endswith(".xlsx") for d in docs_by_id):
        from dealroom_harness.pipelines.excel_search import ExcelTools, RoomSearch

        _search_fn = RoomSearch(_search_fn, ExcelTools(task_input.documents_dir, docs_by_id))  # type: ignore[assignment]

    def _read_fn(doc_id: str, start_line: int = 1) -> DocWindow:
        return run_read_doc(room_index, doc_id, start_line=start_line)

    baseline_brief = _format_baseline_brief(baseline)
    try:
        qa_workers = 1 if isinstance(helper_lm, _ScriptedLM) else max(1, int(_os.environ.get("DEALROOM_CONCURRENCY", "6")))
    except ValueError:
        qa_workers = 6

    explicit_strategy = _os.environ.get("DEALROOM_STRATEGY", "auto").strip().lower()
    if explicit_strategy in ("flat_exhaustive", "beam_search", "beam_cover", "beam_notes", "mcts", "matter_dossier_audit"):
        chosen_strategy = explicit_strategy
        router_detail = f"Explicit DEALROOM_STRATEGY={chosen_strategy}"
    else:
        prof = profile_vdr_corpus(task_input.documents_dir)
        rec = recommend_strategy(prof, budget_usd=_resolve_budget_usd(), concurrency=qa_workers)
        chosen_strategy = rec.strategy
        router_detail = f"Auto-routed to {chosen_strategy} (conf={rec.confidence:.2f}, docs={prof.doc_count}, gini={prof.folder_gini:.2f})"
    stage_events.append({
        "stage": "strategy_router",
        "duration_ms": 0.0,
        "detail": router_detail,
    })
    _emit("strategy_router", "done", router_detail, 0.0)
    stage_name = "beamsearch_qa" if chosen_strategy in ("beam_search", "beam_cover", "beam_notes") else chosen_strategy
    _emit(stage_name, "running", f"Running {chosen_strategy} exploration...")

    triage_cards: List[TriageCard] = []
    findings: List[FindingRecord] = []
    lost_to_errors = 0

    if chosen_strategy == "flat_exhaustive":
        from dealroom_harness.pipelines.flat_exhaustive import (
            FlatExhaustiveConfig,
            export_flat_trace,
        )

        t_st = _time.perf_counter()
        flat_cfg = FlatExhaustiveConfig.from_env(doc_count=len(docs), max_workers=qa_workers)
        flat_res = run_flat_exhaustive_search(
            docs,
            baseline,
            manifest,
            _search_fn,
            _read_fn,
            helper_lm,
            config=flat_cfg,
            baseline_context=baseline_brief,
        )
        export_flat_trace(flat_res, out_path / "flat_exhaustive_trace.json")
        triage_cards = list(flat_res.triage_cards)
        findings = list(flat_res.findings)
        lost_to_errors = flat_res.lost_to_errors
        stage_events.append({
            "stage": "flat_exhaustive",
            "duration_ms": (_time.perf_counter() - t_st) * 1000.0,
            "detail": (
                f"Flat Exhaustive: {len(triage_cards)} triage cards, "
                f"{len(flat_res.questions)} cross-doc questions (workers={flat_res.workers_used}) -> {len(findings)} findings"
            ),
        })
    elif chosen_strategy == "beam_search":
        from dealroom_harness.pipelines.beam_explorer import (
            BeamConfig,
            export_beam_trace,
        )

        t_st = _time.perf_counter()
        beam_cfg = BeamConfig.from_env(max_workers=qa_workers)
        beam_res = run_beam_search(
            baseline,
            docs_by_id,
            _search_fn,
            _read_fn,
            helper_lm,
            triage_cards=triage_cards,
            config=beam_cfg,
            baseline_context=baseline_brief,
        )
        export_beam_trace(beam_res, out_path / "beam_trace.json")
        (out_path / "beamsearch_qa.json").write_text(
            _json.dumps(beam_res.contexts, indent=1, ensure_ascii=False), encoding="utf-8"
        )
        findings = list(beam_res.findings)
        lost_to_errors = beam_res.lost_to_errors
        stage_events.append({
            "stage": "beamsearch_qa",
            "duration_ms": (_time.perf_counter() - t_st) * 1000.0,
            "detail": f"Diverse Beam Search: {beam_res.beams_evaluated} beams across {beam_res.depths_completed} depths -> {len(findings)} findings",
        })
    elif chosen_strategy == "beam_cover":
        t_st = _time.perf_counter()
        cover = run_beamsearch_cover(docs_by_id, _search_fn, helper_lm, baseline_context=baseline_brief)
        (out_path / "beam_trace.json").write_text(_json.dumps(cover.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        (out_path / "beamsearch_qa.json").write_text(_json.dumps(cover.contexts, indent=1, ensure_ascii=False), encoding="utf-8")
        findings = list(cover.findings)
        lost_to_errors = cover.lost_to_errors
        cov = cover.coverage
        stage_events.append({
            "stage": "beamsearch_qa",
            "duration_ms": (_time.perf_counter() - t_st) * 1000.0,
            "detail": (
                f"Beam Search with full coverage: {cov['sections']} sections ({len(cov['unread'])} not read), "
                f"{cov['links']} links ({len(cov['unexamined'])} not examined), "
                f"{cov['findings_reported']} findings reported -> {cov['findings_kept']} kept"
            ),
        })
    elif chosen_strategy == "beam_notes":
        from dealroom_harness.pipelines.beam_notes import NotesConfig, get_notes, run_beam_notes

        t_st = _time.perf_counter()
        triage_cards = get_notes(task_input.documents_dir, docs, baseline, helper_lm)
        started_from = run_beam_notes(triage_cards, docs_by_id, _search_fn, _read_fn, helper_lm, config=NotesConfig.from_env(max_workers=qa_workers), baseline_context=baseline_brief)
        (out_path / "beam_trace.json").write_text(_json.dumps(started_from.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        (out_path / "beamsearch_qa.json").write_text(_json.dumps(started_from.contexts, indent=1, ensure_ascii=False), encoding="utf-8")
        findings = list(started_from.findings)
        lost_to_errors = started_from.lost_to_errors
        cov = started_from.coverage
        stage_events.append({
            "stage": "beamsearch_qa",
            "duration_ms": (_time.perf_counter() - t_st) * 1000.0,
            "detail": f"Beam Search from notes: {cov['notes']} notes, {cov['matters']} matters, {cov['followed']} followed ({cov['files_in_notes']} files) -> {len(findings)} findings",
        })
    elif chosen_strategy == "matter_dossier_audit":
        from dealroom_harness.pipelines.matter_dossier_audit import (
            MatterDossierConfig,
            run_matter_dossier_audit,
        )

        t_st = _time.perf_counter()
        md_cfg = MatterDossierConfig.from_env(max_workers=qa_workers)
        md_res = run_matter_dossier_audit(
            baseline,
            docs,
            extract_lm=helper_lm,
            verify_lm=lm,
            documents_dir=task_input.documents_dir,
            config=md_cfg,
            output_dir=out_path,
            baseline_context=baseline_brief,
        )
        findings = list(md_res.findings)
        stage_events.append({
            "stage": "matter_dossier_audit",
            "duration_ms": (_time.perf_counter() - t_st) * 1000.0,
            "detail": (
                f"Matter Dossier Audit: {len(md_res.phase1.spine.disclosure_schedule_index)} schedules, "
                f"{md_res.breadcrumb_docs_count} breadcrumbs -> {len(md_res.phase1.breadcrumb_leads)} leads -> "
                f"{md_res.total_subfolders} subfolders -> {md_res.canonical_matters_count} canonical matters -> "
                f"{len(findings)} findings"
            ),
        })
    else:  # mcts
        from dealroom_harness.pipelines.mcts_explorer import (
            MCTSConfig,
            export_mcts_tree,
            run_mcts_exploration,
        )

        t_st = _time.perf_counter()
        mcts_cfg = MCTSConfig.from_env()
        mcts_res = run_mcts_exploration(
            baseline,
            docs_by_id,
            _search_fn,
            _read_fn,
            helper_lm,
            triage_cards=triage_cards,
            config=mcts_cfg,
            baseline_context=baseline_brief,
        )
        export_mcts_tree(mcts_res, out_path / "mcts_tree.json")
        findings = list(mcts_res.findings)
        lost_to_errors = mcts_res.lost_to_errors
        stage_events.append({
            "stage": "mcts_exploration",
            "duration_ms": (_time.perf_counter() - t_st) * 1000.0,
            "detail": f"MCTS: {mcts_res.rollouts_completed} rollouts across {len(mcts_res.nodes)} nodes -> {len(findings)} findings",
        })

    lost_note = f"; WARNING: {lost_to_errors} check(s) lost to errors" if lost_to_errors else ""
    if lost_note:
        stage_events[-1]["detail"] += lost_note
    _emit(stage_name, "done", f"{chosen_strategy} complete -> {len(findings)} findings{lost_note}")

    # Beam Search has two more stages of its own: a digest of all findings, then an agent review of the digest.
    beam_digest: Any = None
    if chosen_strategy in ("beam_search", "beam_cover", "beam_notes"):
        from dealroom_harness.pipelines.beamsearch_digest import BeamsearchDigest, export_beamsearch_digest

        digest_on = _os.environ.get("DEALROOM_BEAMSEARCH_DIGEST", "1").strip().lower() not in ("0", "false", "no", "off")
        if digest_on:
            _emit("beamsearch_digest", "running", f"Reading {len(findings)} findings together...")
            before = len(findings)
            if chosen_strategy == "beam_notes":
                from dealroom_harness.pipelines.beam_notes import digest_in_parts

                beam_digest = digest_in_parts(findings, docs_by_id, helper_lm)
            else:
                beam_digest = run_beamsearch_digest(findings, docs_by_id, helper_lm)
            export_beamsearch_digest(beam_digest, out_path / "beamsearch_digest.json")
            findings = list(beam_digest.findings)
            detail = (
                f"{before} -> {len(findings)} findings, {len(beam_digest.contradictions)} conflicts, "
                f"{len(beam_digest.double_counted)} amounts counted twice, {len(beam_digest.uncited_files)} files uncited"
            )
            if beam_digest.error:
                detail = f"FAILED, findings left unchanged: {beam_digest.error}"
            stage_events.append({
                "stage": "beamsearch_digest",
                "duration_ms": beam_digest.seconds * 1000.0,
                "detail": detail,
                "is_error": bool(beam_digest.error),
            })
            _emit("beamsearch_digest", "done", detail, beam_digest.seconds * 1000.0)
        else:
            beam_digest = BeamsearchDigest(findings=list(findings))
    elif use_confirmatory_agent:
        _emit("part2_agent", "running", "Running Part 2 confirmatory agent...")

    final_findings = list(findings)
    transcript: List[Dict[str, Any]] = []

    # 6. Optional Part 2 Confirmatory Agent
    if chosen_strategy == "beam_notes":
        pass  # every line had steps of its own to check its matter; the reviewing agent can't hold hundreds of findings
    elif beam_digest is not None and use_confirmatory_agent and max_agent_turns > 0:
        from dealroom_harness.pipelines.beamsearch_review import export_beamsearch_review

        _emit("beamsearch_review", "running", "Agent is checking the findings against the files...")
        review = run_beamsearch_review(
            beam_digest,
            task_input.documents_dir,
            lm,
            aux_lm=helper_lm,
            instructions=task_input.instructions,
            manifest_markdown=str(manifest.get("compact_markdown", "")),
            baseline_context=baseline_brief,
            max_turns=max_agent_turns,
        )
        export_beamsearch_review(review, out_path / "beamsearch_review.json")
        final_findings = list(review.findings)
        transcript = list(review.transcript)
        kinds = [c["kind"] for c in review.changes]
        detail = f"{kinds.count('added')} added, {kinds.count('updated')} updated, {kinds.count('cleared')} cleared -> {len(final_findings)} findings"
        if review.error:
            detail = f"STOPPED EARLY ({review.error}); {detail}"
        stage_events.append({
            "stage": "beamsearch_review",
            "duration_ms": review.seconds * 1000.0,
            "detail": detail,
            "is_error": bool(review.error),
        })
        _emit("beamsearch_review", "done", detail, review.seconds * 1000.0)
    elif use_confirmatory_agent and max_agent_turns > 0:
        from dealroom_harness.agent.memory import FindingsStore
        from dealroom_harness.agent.tools import MemorySession

        tmp_root = Path(tempfile.mkdtemp(prefix="dealroom-agent-"))
        workspace_dir: Optional[Path] = None
        try:
            memory_dir = tmp_root / "memory"
            memory_dir.mkdir(parents=True, exist_ok=True)
            try:
                from dealroom_harness.sandbox import make_workspace

                workspace_dir = make_workspace(Path(task_input.documents_dir))
            except Exception:
                workspace_dir = tmp_root / "workspace"
                workspace_dir.mkdir(parents=True, exist_ok=True)

            store = FindingsStore(memory_dir)
            _seed_findings_store(store, findings)

            config = AgentConfig(
                max_turns=max_agent_turns,
                workspace=workspace_dir,
                documents_dir=Path(task_input.documents_dir),
                memory_dir=memory_dir,
                aux_lm=helper_lm,
            )
            session = MemorySession(lm=lm, tools=None, config=config)
            compact_manifest = str(manifest.get("compact_markdown", ""))[:12_000]
            prompt = (
                "You are performing confirmatory M&A due diligence on the attached Virtual Data Room.\n"
                "An automated Part 1 workflow pipeline has already built a Deal Baseline Card and preliminary Findings Register.\n"
                "Your job:\n"
                "1. Review the preliminary findings for gaps, missing cross-references, unverified spreadsheet math, or omitted red flags.\n"
                "2. Run targeted confirmatory checks (spreadsheets, contracts, permits, litigation, benefits, leases, debt terms).\n"
                "3. Use ONLY exact filenames from DATA ROOM MANIFEST (never guess or invent filenames).\n"
                "4. Record any missing or updated red flags via `upsert_finding` and any non-issue distractors via `record_cleared_item`.\n"
                "5. When satisfied, reply with a concise completion summary.\n\n"
                f"TASK INSTRUCTIONS:\n{task_input.instructions}\n\n"
                f"DATA ROOM MANIFEST:\n{compact_manifest}\n\n"
                f"DEAL BASELINE CARD:\n{_format_baseline_brief(baseline)}\n\n"
                f"CURRENT FINDINGS REGISTER ({len(findings)} items):\n{_format_findings_brief(findings)}"
            )
            t_st = _time.perf_counter()
            agent_result = session.send(prompt)
            transcript = list(getattr(agent_result, "transcript", []) or [])
            stage_events.append({
                "stage": "part2_agent",
                "duration_ms": (_time.perf_counter() - t_st) * 1000.0,
                "detail": f"Agent ended with status {agent_result.status} after {sum(e.get('event') == 'tool_result' for e in transcript)} tool calls",
                "is_error": agent_result.status == "malformed",
            })

            active_store = getattr(session, "findings_store", None) or store
            if hasattr(active_store, "list_all"):
                loaded = active_store.list_all()
                if loaded:
                    final_findings = list(loaded)
        finally:
            if workspace_dir is not None and workspace_dir != tmp_root / "workspace":
                shutil.rmtree(workspace_dir, ignore_errors=True)
            shutil.rmtree(tmp_root, ignore_errors=True)

    # 7. Pipeline 5: Verify & Compile Deliverables (preserving both red flags and cleared items!)
    verified = verify_findings_register(final_findings, docs_by_id)
    if isinstance(verified, tuple) and len(verified) == 2:
        red_flags_out, cleared_out = verified
        final_findings = list(red_flags_out) + list(cleared_out)
    elif isinstance(verified, list):
        final_findings = verified

    written_files = run_compile_deliverables(
        task_input.deliverables,
        out_path,
        baseline,
        final_findings,
        docs_by_id,
    )
    if chosen_strategy == "beam_notes" and isinstance(verified, tuple):
        from dealroom_harness.pipelines.beam_notes import shorten

        shorten(written_files, red_flags_out, cleared_out)
    stage_events.append({
        "stage": "deliverable_compiler",
        "duration_ms": 0.0,
        "detail": f"Compiled {len(written_files)} deliverable(s): {', '.join(written_files.keys())} from {len(final_findings)} verified findings",
    })

    trajectory_info: Dict[str, Any] = {}
    try:
        from dealroom_harness.trajectory import export_unified_trajectory

        traj = export_unified_trajectory(
            label=task_input.task_id,
            transcript=transcript,
            stage_events=stage_events,
            client_name="dealroom_harness.run_solve_task",
        )
        trajectory_info = {
            "trajectory_run_id": traj["run_id"],
            "trajectory_file": traj["trajectory_file"],
        }
    except Exception:
        pass

    return {
        "written_files": written_files,
        "baseline": baseline,
        "triage_count": len(triage_cards),
        "findings_count": len(final_findings),
        "lost_to_errors": lost_to_errors,
        "strategy": chosen_strategy,
        "transcript": transcript,
        **trajectory_info,
    }
