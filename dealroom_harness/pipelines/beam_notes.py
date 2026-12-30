"""Beam Search that starts from the notes (`DEALROOM_STRATEGY=beam_notes`).

Plain `beam_search` starts from a fixed list of questions. In media-recap that made 17 lines of search, which saw 79 of 2,600
files. Here the notes about the whole room are put together by matter (notes_report.py), and each matter is one line:

  start   the notes of up to 16 files about the matter, the page around the most important one, and a search
  steps   up to 5 more searches, readings or SQL queries of its own
  end     what the problem is, how much money it is about, and what the buyer should do

A repeated finding is merged, not dropped. Nothing is lost silently: `ledger` says what happened to every finding.

Settings: DEALROOM_BEAM_WIDTH (lines, 300), DEALROOM_BEAM_STEPS (5), DEALROOM_REPORT_CHARS (140000)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from dealroom_harness.llm import BudgetExceeded, ScriptedLM
from dealroom_harness.pipelines.beam_explorer import BeamState, score_beam_candidate
from dealroom_harness.pipelines.beamsearch_cover import CoverResult, _collect
from dealroom_harness.pipelines.beamsearch_digest import BeamsearchDigest, build_beamsearch_digest
from dealroom_harness.pipelines.beamsearch_qa import answer_beamsearch_qa
from dealroom_harness.pipelines.cross_doc_qa import _file_label
from dealroom_harness.pipelines.notes_report import Group, group_notes, rank, usable
from dealroom_harness.types import DealBaselineCard, DocRecord, DocWindow, FindingRecord, LMCallable, Message, SearchResult, TriageCard
from tools.file_numbers import FileNumbers, of_paths

NOTES = Path(__file__).resolve().parents[2] / "runs" / "notes"
SMALL_ROOM = 50  # files; a small room gets its notes on the spot

QUESTION = (
    "What is the problem for the buyer in this matter: {title}? The notes below were taken from different files. Compare them: "
    "figures or dates that differ, a cost or duty that one file states and another leaves out, a consent or reserve that is missing. "
    "Check what is still open with a search, a reading or SQL. Then conclude: the title says what is wrong, not only the topic. "
    "The summary has at most 90 words, says why it is a problem, and gives the exact names, dates and amounts of both sides, and the "
    "difference between them if you can work it out. The recommended action has at most 30 words."
)


def _number(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw.isdigit() and int(raw) > 0 else default


@dataclass
class NotesConfig:
    lines: int = 300
    steps: int = 5
    max_findings: int = 300
    max_workers: Optional[int] = None

    @classmethod
    def from_env(cls, max_workers: Optional[int] = None) -> "NotesConfig":
        return cls(lines=_number("DEALROOM_BEAM_WIDTH", cls.lines), steps=_number("DEALROOM_BEAM_STEPS", cls.steps), max_workers=max_workers)


def notes_file(documents_dir: str | Path) -> Path:
    parts = Path(documents_dir).resolve().parts
    return NOTES / "__".join(parts[-3:-1]) / "notes.json"


def get_notes(documents_dir: str | Path, docs: Sequence[DocRecord], baseline: DealBaselineCard, lm: LMCallable) -> List[TriageCard]:
    """The saved notes of a room. A small room without any gets them now; a large one says so, because that costs money."""
    path = notes_file(documents_dir)
    if path.is_file():
        known = {d.doc_id for d in docs}
        return [n for n in (TriageCard(**x) for x in json.loads(path.read_text(encoding="utf-8"))) if n.doc_id in known]
    if len(docs) > SMALL_ROOM:
        raise FileNotFoundError(f"beam_notes needs the notes of this room, and there are none: {path}")
    from dealroom_harness.pipelines.doc_triage import triage_room

    return triage_room(list(docs), baseline, lm)


def _line_of(quote: str, doc: Optional[DocRecord]) -> int:
    """The line a quote starts in (1-based), or 0."""
    if doc is None:
        return 0
    start = " ".join(quote.split())[:50].lower()
    if start:
        for i, line in enumerate(doc.text.split("\n"), 1):
            if start in " ".join(line.split()).lower():
                return i
    return 0


def evidence(group: Group, files: FileNumbers) -> str:
    out = []
    for n in group.notes:
        quote = " ".join(n.verbatim_quote.split())[:500]
        out.append(f"{_file_label(n.doc_id, files)}{' | ' + n.location if n.location else ''}\n{n.title}. {n.reason}\nQuote: \"{quote}\"")
    return "NOTES ABOUT THIS MATTER:\n\n" + "\n\n".join(out)


def run_beam_notes(
    notes: Sequence[TriageCard],
    docs_by_id: Dict[str, DocRecord],
    search_fn: Callable[..., List[SearchResult]],
    read_fn: Callable[..., DocWindow],
    lm: LMCallable,
    *,
    config: Optional[NotesConfig] = None,
    baseline_context: str = "",
) -> CoverResult:
    cfg = config or NotesConfig.from_env()
    groups = rank(group_notes(usable(notes)))
    chosen, files = groups[: cfg.lines], of_paths(docs_by_id)
    workers = 1 if isinstance(lm, ScriptedLM) else max(1, cfg.max_workers or _number("DEALROOM_CONCURRENCY", 6))
    stopped = False

    def follow(job: Tuple[int, Group]) -> Tuple[BeamState, FindingRecord, Dict[str, Any]]:
        n, g = job
        head = g.notes[0]
        beam = BeamState(beam_id=f"n{n}", parent_id=None, depth=0, title=head.title[:100], question=QUESTION.format(title=head.title), risk_category=head.risk_category)
        context: Dict[str, Any] = {"beam_id": beam.beam_id, "question": beam.title, "messages": []}

        def ask(messages: List[Message]) -> str:
            nonlocal stopped
            if stopped:
                raise BudgetExceeded("budget used up")
            context["messages"] = [dict(m) for m in messages]
            try:
                return lm(messages)
            except BudgetExceeded:
                stopped = True
                raise

        line = _line_of(head.verbatim_quote, docs_by_id.get(head.doc_id))
        finding = answer_beamsearch_qa(
            beam.question, search_fn, read_fn, docs_by_id, ask, query=f"{head.title} {' '.join(head.entities[:3])}",
            doc_id=head.doc_id if line else "", start_line=max(1, line - 5), hop_budget=cfg.steps, baseline_context=baseline_context,
            given=evidence(g, files), given_doc_ids=g.files,
        )
        beam.step_score = beam.cumulative_score = score_beam_candidate(finding)
        beam.error, beam.exposure_usd = finding.error, finding.exposure_usd
        beam.status = "error" if finding.error else finding.status
        beam.support_docs, beam.finding_title = list(finding.support_docs), finding.title
        return beam, finding, context

    jobs = list(enumerate(chosen, 1))
    if workers == 1 or len(jobs) < 2:
        done = [follow(j) for j in jobs]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            done = list(pool.map(follow, jobs))
    findings, ledger = _collect([(b.beam_id, f) for b, f, _ in done if not f.error], cfg.max_findings)
    seen = {d for g in chosen for d in g.files}
    return CoverResult(
        findings=findings, frontier_history=[[b.to_dict() for b, _, _ in done]], depths_completed=1, beams_evaluated=len(done),
        budget_stopped=stopped, contexts=[c for _, _, c in done], ledger=ledger,
        coverage={"notes": len(notes), "matters": len(groups), "followed": len(chosen), "files_in_notes": len(seen), "findings_reported": len(ledger), "findings_kept": len(findings)},
    )


def digest_in_parts(findings: Sequence[FindingRecord], docs_by_id: Dict[str, DocRecord], lm: LMCallable, size: int = 40) -> BeamsearchDigest:
    """The digest reads all findings in one call. That is too many here, so it goes by category, `size` at a time."""
    if len(findings) <= size:
        return build_beamsearch_digest(findings, docs_by_id, lm)
    order = sorted(findings, key=lambda f: (f.category, sorted(f.support_docs)[:1], f.title))
    out = BeamsearchDigest(findings=[])
    errors = []
    for i in range(0, len(order), size):
        part = build_beamsearch_digest(order[i : i + size], docs_by_id, lm)
        for name in ("findings", "merged", "double_counted", "contradictions", "rejected"):
            getattr(out, name).extend(getattr(part, name))
        out.seconds = round(out.seconds + part.seconds, 1)
        if part.error:
            errors.append(f"findings {i + 1} to {i + size}: {part.error}")
    cited = {d for f in out.findings for d in f.support_docs}
    out.uncited_files = sorted(d for d in docs_by_id if d not in cited)
    out.error = "; ".join(errors)
    return out


def _cut(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


def _entry(f: FindingRecord) -> str:
    names = [d.rsplit("/", 1)[-1] for d in f.support_docs]
    lines = [f"### [{f.issue_id}] {f.title}", f"{f.severity} | {f.category}. {_cut(f.summary, 900)}"]
    if f.financial_exposure:
        lines.append(f"- Exposure: {_cut(f.financial_exposure, 250)}")
    if f.recommended_action:
        lines.append(f"- Action: {_cut(f.recommended_action, 250)}")
    if names:
        lines.append(f"- Files: {', '.join(names[:4])}" + (f" and {len(names) - 4} more" if len(names) > 4 else ""))
    return "\n".join(lines)


def short_report(red_flags: Sequence[FindingRecord], cleared: Sequence[FindingRecord], max_chars: int = 0) -> str:
    """The most serious findings that fit in a length someone (and the judge) reads completely."""
    room = max_chars or _number("DEALROOM_REPORT_CHARS", 140_000)
    entries, used = [], 700
    small = [f"- {f.title}: {_cut(f.summary, 220)}" for f in cleared]
    kept_small: List[str] = []
    for s in small:  # at most a tenth of the report
        if sum(map(len, kept_small)) + len(s) > room // 10:
            break
        kept_small.append(s)
    used += sum(len(s) + 1 for s in kept_small)
    for f in red_flags:
        e = _entry(f)
        if used + len(e) + 2 > room:
            break
        entries.append(e)
        used += len(e) + 2
    left = len(red_flags) - len(entries)
    head = f"# M&A Due Diligence Red Flags Report\n\n{len(red_flags)} red flags, most serious first." + (f" The first {len(entries)} are in this report; the other {left} are in the full version." if left else "")
    return head + "\n\n## Red flags\n\n" + "\n\n".join(entries) + ("\n\n## Checked, not a problem\n\n" + "\n".join(kept_small) if kept_small else "") + "\n"


def shorten(written: Dict[str, str], red_flags: Sequence[FindingRecord], cleared: Sequence[FindingRecord]) -> List[str]:
    """Replace each Markdown report that is too long by the short one. The long one stays beside it as NAME-full.md."""
    room, done = _number("DEALROOM_REPORT_CHARS", 140_000), []
    for path in {Path(p) for p in written.values() if str(p).endswith(".md")}:
        text = path.read_text(encoding="utf-8")
        if len(text) > room:
            path.with_name(path.stem + "-full.md").write_text(text, encoding="utf-8")
            path.write_text(short_report(red_flags, cleared, room), encoding="utf-8")
            done.append(path.name)
    return done
