"""Beam Search stage 3, `beamsearch_review`: an agent checks the digest against the data room.

This is the Part 2 confirmatory agent, told what the digest could not settle: conflicts, amounts counted twice,
and files no finding relies on. It can add, update or clear findings. An update replaces a finding's record, and
the agent's tool has no field for quotes, so evidence it leaves out is put back here. If the agent fails, the
digest's findings are used as they are.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import json
from pathlib import Path
import shutil
import tempfile
import time
from typing import Any, Dict, List, Optional, Sequence

from dealroom_harness.pipelines.beamsearch_digest import BeamsearchDigest, _join
from dealroom_harness.types import AgentConfig, FindingRecord, LMCallable, ToolSpec

REVIEW_PROMPT = """You are the final reviewer of an M&A due diligence red-flag register. Other reviewers wrote the findings, and a digest step has merged them.

Your job, in this order:
1. Settle each conflict listed under OPEN POINTS by checking the source files.
2. Open each file listed under FILES NO FINDING RELIES ON and look for problems that were missed.
3. Record a missed or corrected red flag with `upsert_finding`. To correct a finding, pass its issue_id and its full summary. Record a non-issue with `record_cleared_item`.
4. Use ONLY exact filenames from the DATA ROOM MANIFEST.
5. When finished, reply with a short summary of what you checked and changed."""


@dataclass
class BeamsearchReview:
    findings: List[FindingRecord]
    transcript: List[Dict[str, Any]] = field(default_factory=list)
    changes: List[Dict[str, Any]] = field(default_factory=list)  # what the agent added, updated or cleared
    status: str = ""
    error: str = ""
    prompt: str = ""
    seconds: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _number(findings: Sequence[FindingRecord]) -> List[FindingRecord]:
    counts: Dict[str, int] = {}
    out: List[FindingRecord] = []
    for f in findings:
        prefix = "CL" if f.status == "cleared_non_issue" else "RF"
        counts[prefix] = counts.get(prefix, 0) + 1
        out.append(replace(f, issue_id=f"{prefix}-{counts[prefix]:02d}"))
    return out


def _format_findings(findings: Sequence[FindingRecord]) -> str:
    room = max(300, 24_000 // max(1, len(findings)))  # keeps a long register inside the model's context window
    return "\n\n".join(
        f"[{f.issue_id}] ({f.status} | {f.severity} | {f.category}) {f.title}\nSummary: {f.summary[:room]}\n"
        f"Exposure: {f.financial_exposure[:200]}\nFiles: {', '.join(f.support_docs)}\nOpen questions: {f.open_questions[:room]}"
        for f in findings
    )


def build_review_prompt(
    digest: BeamsearchDigest,
    findings: Sequence[FindingRecord],
    *,
    instructions: str = "",
    manifest_markdown: str = "",
    baseline_context: str = "",
) -> str:
    # The digest names findings F1, F2...; its notes already name them by title in each finding's open questions.
    points = [f"- {c['issue']}" for c in digest.contradictions]
    points += [f"- ${d['amount_usd']:,} is counted in more than one finding. {d['reason']}".rstrip() for d in digest.double_counted]
    return "\n\n".join([
        REVIEW_PROMPT,
        f"TASK INSTRUCTIONS:\n{instructions}",
        f"DATA ROOM MANIFEST:\n{manifest_markdown[:12_000]}",
        f"DEAL BASELINE CARD:\n{baseline_context}",
        f"FINDINGS ({len(findings)}):\n{_format_findings(findings)}",
        "OPEN POINTS:\n" + ("\n".join(points) or "(none)"),
        "FILES NO FINDING RELIES ON:\n" + ("\n".join(f"- {d}" for d in digest.uncited_files[:40]) or "(none)"),
    ])


def _restore_evidence(before: FindingRecord, after: FindingRecord) -> FindingRecord:
    quotes = list(after.verified_quotes) + [q for q in before.verified_quotes if q not in after.verified_quotes]
    return replace(
        after,
        summary=after.summary or before.summary,
        financial_exposure=after.financial_exposure or before.financial_exposure,
        exposure_usd=after.exposure_usd if after.exposure_usd is not None else before.exposure_usd,
        support_docs=list(dict.fromkeys([*after.support_docs, *before.support_docs])),
        verified_quotes=quotes,
        recommended_action=after.recommended_action or before.recommended_action,
        open_questions=_join(after.open_questions, "") or before.open_questions,
    )


def review_beamsearch_findings(
    digest: BeamsearchDigest,
    documents_dir: str | Path,
    lm: LMCallable,
    *,
    aux_lm: Optional[LMCallable] = None,
    instructions: str = "",
    manifest_markdown: str = "",
    baseline_context: str = "",
    max_turns: int = 15,
    tools: Optional[List[ToolSpec]] = None,
) -> BeamsearchReview:
    """Run the reviewing agent over the digest's findings and return the corrected register."""
    from dealroom_harness.adapters import _seed_findings_store
    from dealroom_harness.agent.memory import FindingsStore
    from dealroom_harness.agent.tools import MemorySession

    start = _number([f for f in digest.findings if f.status != "unsubstantiated" and f.title.strip()])
    out = BeamsearchReview(findings=start)
    out.prompt = build_review_prompt(
        digest, start, instructions=instructions, manifest_markdown=manifest_markdown, baseline_context=baseline_context
    )
    tmp_root = Path(tempfile.mkdtemp(prefix="beamsearch-review-"))
    workspace: Optional[Path] = None
    session: Any = None
    began = time.monotonic()
    try:
        try:
            from dealroom_harness.sandbox import make_workspace

            workspace = make_workspace(Path(documents_dir))
        except Exception:
            workspace = tmp_root / "workspace"
            workspace.mkdir(parents=True, exist_ok=True)
        memory_dir = tmp_root / "memory"
        _seed_findings_store(FindingsStore(memory_dir), start)
        session = MemorySession(
            lm=lm,
            tools=tools,
            config=AgentConfig(
                max_turns=max_turns,
                workspace=workspace,
                documents_dir=Path(documents_dir),
                memory_dir=memory_dir,
                aux_lm=aux_lm or lm,
            ),
        )
        out.status = str(session.send(out.prompt).status)
    except Exception as exc:
        out.status, out.error = "error", f"{type(exc).__name__}: {exc}"
    finally:
        out.seconds = round(time.monotonic() - began, 1)
        for path in (workspace, tmp_root):
            if path is not None:
                shutil.rmtree(path, ignore_errors=True)
    if session is None:
        return out

    out.transcript = list(session.transcript)
    before = {f.issue_id: f for f in start}
    result: List[FindingRecord] = []
    for f in session.findings_store.list_all():
        old = before.get(f.issue_id)
        if old is None:
            kind = "cleared" if f.status == "cleared_non_issue" else "added"
        elif f == old:
            result.append(old)
            continue
        else:
            kind = "cleared" if f.status == "cleared_non_issue" and old.status != f.status else "updated"
            f = _restore_evidence(old, f)
        out.changes.append({"kind": kind, "issue_id": f.issue_id, "title": f.title, "summary": f.summary, "support_docs": f.support_docs})
        result.append(f)
    out.findings = result or start
    return out


def export_beamsearch_review(review: BeamsearchReview, output_path: Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(review.to_dict(), indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return path
