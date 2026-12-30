"""Beam Search with full coverage (`DEALROOM_STRATEGY=beam_cover`).

Plain `beam_search` starts from a fixed list of questions, so a passage no question points at is never read. Here:

  Round 1, cover:   every section of every file is one beam. Nothing goes unread. A beam reports every problem it
                    sees, and names what should be checked elsewhere.
  Round 2, connect: each section is paired with the section of another file it shares the most distinctive words,
                    names and numbers with. Passages found for the round 1 look-ups are added. The beam gets both
                    sides at once, so it does not have to find the second half itself.

The run reports its own gaps in `coverage`: sections that could not be read (possible retrieval errors) and links
that were not examined (possible context assembly errors). Every finding's fate is recorded in `ledger`.
"""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import math
import os
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from dealroom_harness.llm import BudgetExceeded, OutputTruncated, ScriptedLM
from dealroom_harness.pipelines.beam_explorer import (
    BeamResult,
    BeamState,
    _jaccard,
    _norm_tokens,
    score_beam_candidate,
)
from dealroom_harness.pipelines.cross_doc_qa import _ask_for_json, _build_finding_from_obj, _file_label, _format_doc_window
from tools.file_numbers import FileNumbers, of_paths
from dealroom_harness.types import DocRecord, FindingRecord, LMCallable, Message, SearchResult

_HEADING_RE = re.compile(
    r"^(?:#+\s|[IVXLC]+(?:\.[A-Z0-9]+)*\s*[.\u2014\u2013-]\s*\S|[IVXLC]+\.[A-Z]\b|\d+(?:\.\d+)*[.)]?\s+[A-Z]"
    r"|(?:ARTICLE|SECTION|APPENDIX|EXHIBIT|SCHEDULE|Article|Section|Appendix|Exhibit|Schedule)\s+[\dIVXA-Z]+\b)"
)
_SHEET_RE = re.compile(r"^\[Sheet: (.*?) \| R\d+\]")
_WORD_RE = re.compile(r"[a-z][a-z'()-]{2,}|\$?\d[\d,.]*\d|[a-z]{2,}[-\d][\w-]+")
_STOP = set(
    "the and for with from that this are was were has have had not its their such any all may will shall which other "
    "per under than into each been also company inc llc".split()
)
_SEVERITY = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}

_FINDING_SCHEMA = """{"title": "Concise finding title", "status": "confirmed_red_flag" | "cleared_non_issue",
     "category": "Financial/Valuation" | "Environmental/Regulatory" | "Contractual/Commercial" | "Employment/Labor" | "Insurance" | "Litigation" | "Corporate/Governance" | "IP/Technology" | "Tax" | "Other",
     "severity": "Critical" | "High" | "Medium" | "Low",
     "summary": "What the files say, with exact names, dates, amounts and reference numbers",
     "financial_exposure": "Dollar amount or range, and how it affects the price", "exposure_usd": null,
     "support_docs": [177], "quotes": [{"file": 177, "location": "Section or row", "quote": "exact words"}],
     "recommended_action": "What the buyer should ask for", "open_questions": ""}"""

_RULES = """Rules:
- Every file has a number, shown as "File 177: path". In `support_docs` and `quotes` use the number; in the summary write the name.
- Use ONLY the text you are given. Copy quotes, names and numbers exactly.
- Read footnotes, notes and table rows as carefully as the main text.
- Report a problem even if you are missing part of the picture, and say what is missing in open_questions.
- Use "cleared_non_issue" for something that looks like a problem but is standard practice or already dealt with. Do not report routine facts.
- Keep each summary under 80 words."""

COVER_PROMPT = f"""You are an M&A due diligence attorney. You are reading ONE part of a data room; colleagues are reading the rest.

Reply with ONLY one valid JSON object:
{{
  "findings": [
    {_FINDING_SCHEMA}
  ],
  "look_up": ["short search phrase"]
}}

- findings: every problem for the buyer in this part. Use [] if there are none.
- look_up: up to 3 short search phrases for what another file should confirm, contradict or explain. For example, a definition this part relies on, or a claim made elsewhere that this part calls into question.

{_RULES}"""

CONNECT_PROMPT = f"""You are an M&A due diligence attorney. You are given passages from different places in a data room that may be related.

Reply with ONLY one valid JSON object:
{{
  "findings": [
    {_FINDING_SCHEMA}
  ]
}}

Report ONLY problems that need more than one of these passages:
- the same figure, date or fact stated differently
- something one passage discloses and another leaves out or denies
- a duty, cost or restriction in one passage that a definition, policy or plan in another does not cover
- two problems that share a cause, a place or a party
Use [] if the passages do not combine into a problem.

{_RULES}"""


@dataclass
class Section:
    section_id: str
    doc_id: str
    start: int  # first line, 0-based
    end: int  # one past the last line
    headings: List[str]
    text: str
    total_lines: int

    @property
    def label(self) -> str:
        return f"{self.doc_id}, lines {self.start + 1}-{self.end}" + (f" ({self.headings[0][:60]})" if self.headings else "")

    def shown(self, files: Optional[FileNumbers] = None) -> str:
        # Same layout as a read_doc result, so quotes and the evidence checker treat it the same way.
        return _format_doc_window({
            "doc_id": self.doc_id, "start_line": self.start + 1, "end_line": self.end, "total_lines": self.total_lines, "text": self.text,
        }, files)


@dataclass
class CoverConfig:
    section_chars: int = 12_000  # about 3,000 tokens
    max_sections: int = 150
    max_links: int = 80
    max_findings: int = 40
    lookups: int = 3  # look-up phrases used per section
    max_workers: Optional[int] = None

    @classmethod
    def from_env(cls, **overrides: Any) -> "CoverConfig":
        cfg = cls()
        for name, key in (("max_sections", "DEALROOM_BEAM_MAX_SECTIONS"), ("max_links", "DEALROOM_BEAM_MAX_LINKS")):
            raw = os.environ.get(key, "").strip()
            if raw.isdigit() and int(raw) > 0:
                setattr(cfg, name, int(raw))
        for k, v in overrides.items():
            if hasattr(cfg, k) and v is not None:
                setattr(cfg, k, v)
        return cfg


@dataclass
class CoverResult(BeamResult):
    coverage: Dict[str, Any] = field(default_factory=dict)
    ledger: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {**super().to_dict(), "coverage": self.coverage, "ledger": self.ledger}


def split_sections(doc: DocRecord, max_chars: int = 12_000) -> List[Section]:
    """Split a file at its headings (or sheets), grouping small neighbours up to `max_chars`. No line is dropped."""
    lines = doc.text.split("\n")
    marks: List[Tuple[int, str]] = []
    sheet: Optional[str] = None
    for i, line in enumerate(lines):
        m = _SHEET_RE.match(line)
        if m:
            if m.group(1) != sheet:
                sheet = m.group(1)
                marks.append((i, sheet))
        elif len(line) < 120 and _HEADING_RE.match(line) and not line.rstrip().endswith((";", ",")):
            marks.append((i, line.strip("# ").strip()))
    if not marks or marks[0][0] > 0:
        marks.insert(0, (0, ""))
    groups: List[List[Any]] = []  # [start, end, headings, size]
    for (start, heading), nxt in zip(marks, marks[1:] + [(len(lines), "")]):
        i = start
        while i < nxt[0]:
            j, size = i, 0
            while j < nxt[0] and (j == i or size + len(lines[j]) + 1 <= max_chars):
                size += len(lines[j]) + 1
                j += 1
            names = [heading] if heading else []
            if groups and groups[-1][3] + size <= max_chars:
                groups[-1][1] = j
                groups[-1][2] += names if i == start else []
                groups[-1][3] += size
            else:
                groups.append([i, j, names, size])
            i = j
    return [
        Section(f"{doc.doc_id}#{n}", doc.doc_id, a, b, heads, "\n".join(lines[a:b]), len(lines))
        for n, (a, b, heads, _) in enumerate(groups, 1)
        if "\n".join(lines[a:b]).strip()
    ]


def _terms(text: str) -> List[str]:
    words = [w for w in _WORD_RE.findall(text.lower()) if w not in _STOP]
    return words + [f"{a} {b}" for a, b in zip(words, words[1:])]


def link_sections(sections: Sequence[Section]) -> List[Tuple[float, int, int]]:
    """Pair each section with its closest section in another file, by shared distinctive words. Best links first."""
    n = len(sections)
    counts = [Counter(_terms(s.text)) for s in sections]
    df = Counter(t for c in counts for t in c)
    vectors: List[Dict[str, float]] = []
    for c in counts:
        v = {t: (1 + math.log(k)) * math.log(n / df[t]) for t, k in c.items() if 1 < df[t] <= max(2, n * 0.4)}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vectors.append({t: x / norm for t, x in v.items()})
    links: Dict[Tuple[int, int], float] = {}
    for i in range(n):
        best: Tuple[float, int] = (0.0, -1)
        for j in range(n):
            if sections[i].doc_id == sections[j].doc_id:
                continue
            small, large = sorted((vectors[i], vectors[j]), key=len)
            best = max(best, (sum(x * large.get(t, 0.0) for t, x in small.items()), j))
        if best[1] >= 0:
            links[(min(i, best[1]), max(i, best[1]))] = best[0]
    return sorted(((score, i, j) for (i, j), score in links.items()), key=lambda x: (-x[0], x[1], x[2]))


def _spread(sections: List[Section], limit: int) -> Tuple[List[Section], List[Section]]:
    """Take sections in turn from every file, so a limit never drops a whole file before the others."""
    by_doc: Dict[str, List[Section]] = {}
    for s in sections:
        by_doc.setdefault(s.doc_id, []).append(s)
    order = [s for i in range(max(map(len, by_doc.values()), default=0)) for ss in by_doc.values() if i < len(ss) for s in [ss[i]]]
    keep = {s.section_id for s in order[:limit]}
    return [s for s in sections if s.section_id in keep], [s for s in sections if s.section_id not in keep]


class _Reader:
    def __init__(self, docs_by_id: Dict[str, DocRecord], lm: LMCallable, baseline_context: str) -> None:
        self.docs_by_id, self.lm = docs_by_id, lm
        self.card = f"\n\n## Deal Baseline Card\n{baseline_context.strip()}" if baseline_context.strip() else ""
        self.budget_stopped = False

    def ask(self, prompt: str, body: str, doc_ids: Set[str], title: str) -> Tuple[List[FindingRecord], List[str], str, List[Message]]:
        messages: List[Message] = [
            {"role": "system", "content": prompt + self.card},
            {"role": "user", "content": body + ("" if os.environ.get("DEALROOM_NO_THINK_PLANNER", "1").strip().lower() in ("0", "false", "no", "off") else "\n\n/no_think")},
        ]
        if self.budget_stopped:
            return [], [], "budget used up", messages
        try:
            _, obj = _ask_for_json(self.lm, messages)
        except BudgetExceeded:
            self.budget_stopped = True
            return [], [], "budget used up", messages
        except OutputTruncated:
            return [], [], "reply cut off", messages
        except Exception as exc:
            return [], [], f"{type(exc).__name__}: {exc}", messages
        if obj is None or not isinstance(obj.get("findings", []), list):
            return [], [], "invalid JSON reply", messages
        findings = [
            _build_finding_from_obj(f, issue_id="RF-00", question=title, seen_doc_ids=doc_ids, docs_by_id=self.docs_by_id)
            for f in obj.get("findings", [])
            if isinstance(f, dict) and str(f.get("title") or "").strip()
        ]
        raw = obj.get("look_up")
        return findings, [str(x).strip() for x in raw if str(x).strip()] if isinstance(raw, list) else [], "", messages


def _halves(s: Section) -> List[Section]:
    lines = s.text.split("\n")
    if len(lines) < 2:
        return [s]
    mid = len(lines) // 2
    return [
        Section(f"{s.section_id}a", s.doc_id, s.start, s.start + mid, s.headings, "\n".join(lines[:mid]), s.total_lines),
        Section(f"{s.section_id}b", s.doc_id, s.start + mid, s.end, s.headings, "\n".join(lines[mid:]), s.total_lines),
    ]


def _collect(found: List[Tuple[str, FindingRecord]], limit: int) -> Tuple[List[FindingRecord], List[Dict[str, Any]]]:
    """Merge repeats and apply the limit, writing down what happened to every finding."""
    kept: List[List[Any]] = []  # [finding, tokens, ledger row]
    ledger: List[Dict[str, Any]] = []
    order = sorted(found, key=lambda x: (_SEVERITY.get(x[1].severity, 9), -(x[1].exposure_usd or 0.0)))
    for beam_id, f in order:
        row = {"beam_id": beam_id, "title": f.title, "status": f.status, "fate": "kept"}
        ledger.append(row)
        if f.status == "unsubstantiated":
            row["fate"] = "left out: not proven"
            continue
        toks = _norm_tokens(f.title)
        same = next((k for k in kept if k[0].status == f.status and _jaccard(toks, k[1]) >= 0.6), None)
        if same is None:
            kept.append([f, toks, row])
            continue
        old: FindingRecord = same[0]
        old.support_docs = list(dict.fromkeys([*old.support_docs, *f.support_docs]))
        old.verified_quotes = [*old.verified_quotes, *(q for q in f.verified_quotes if q not in old.verified_quotes)]
        if len(f.summary) > len(old.summary):
            old.summary = f.summary
        old.financial_exposure = old.financial_exposure or f.financial_exposure
        old.exposure_usd = old.exposure_usd if old.exposure_usd is not None else f.exposure_usd
        row["fate"] = f"merged into: {old.title}"
    for f, _, row in kept[limit:]:
        row["fate"] = f"left out: over the limit of {limit} findings"
    return [k[0] for k in kept[:limit]], ledger


def run_beamsearch_cover(
    docs_by_id: Dict[str, DocRecord],
    search_fn: Callable[..., List[SearchResult]],
    lm: LMCallable,
    *,
    config: Optional[CoverConfig] = None,
    baseline_context: str = "",
) -> CoverResult:
    cfg = config or CoverConfig.from_env()
    everything = [s for d in docs_by_id.values() for s in split_sections(d, cfg.section_chars)]
    sections, skipped = _spread(everything, cfg.max_sections)
    reader = _Reader(docs_by_id, lm, baseline_context)
    files = of_paths(docs_by_id)
    workers = 1 if isinstance(lm, ScriptedLM) else max(1, cfg.max_workers or int(os.environ.get("DEALROOM_CONCURRENCY", "6") or 6))
    contexts: List[Dict[str, Any]] = []
    history: List[List[Dict[str, Any]]] = []
    found: List[Tuple[str, FindingRecord]] = []

    def run_all(jobs: List[Any], work: Callable[[Any], Any]) -> List[Any]:
        if workers == 1 or len(jobs) < 2:
            return [work(j) for j in jobs]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(work, jobs))

    def record(level: List[Dict[str, Any]], beam_id: str, parent: Optional[str], depth: int, title: str, messages: List[Message], findings: List[FindingRecord], error: str) -> None:
        contexts.append({"beam_id": beam_id, "question": title, "messages": messages, "titles": [f.title for f in findings]})
        found.extend((beam_id, f) for f in findings)
        score = round(sum(score_beam_candidate(f) for f in findings), 4)
        worst = "confirmed_red_flag" if any(f.status == "confirmed_red_flag" for f in findings) else "cleared_non_issue"
        level.append(BeamState(
            beam_id=beam_id, parent_id=parent, depth=depth, title=title[:100], question=title, step_score=score, cumulative_score=score,
            status="error" if error else worst if findings else "nothing_found", error=error,
            support_docs=sorted({d for f in findings for d in f.support_docs}), finding_title="; ".join(f.title for f in findings)[:300],
        ).to_dict())

    # Round 1: read every section. A section whose reply fails is read again in two halves.
    def read(s: Section) -> List[Tuple[Section, Any]]:
        res = reader.ask(COVER_PROMPT, f"PART: {s.label}\n\n{s.shown(files)}", {s.doc_id}, s.label)
        parts = _halves(s) if res[2] and not reader.budget_stopped else [s]
        if len(parts) == 1:
            return [(s, res)]
        return [(p, reader.ask(COVER_PROMPT, f"PART: {p.label}\n\n{p.shown(files)}", {p.doc_id}, p.label)) for p in parts]

    level: List[Dict[str, Any]] = []
    unread: List[str] = [s.label for s in skipped]
    lookups: Dict[str, List[str]] = {}
    round1 = run_all(sections, read)
    for i, (s, results) in enumerate(zip(sections, round1), 1):
        for part, (findings, look_up, error, messages) in results:
            suffix = part.section_id[len(s.section_id):]
            record(level, f"s{i}{suffix}", None, 0, part.label, messages, findings, error)
            lookups.setdefault(s.section_id, []).extend(look_up[: cfg.lookups])
            if error:
                unread.append(part.label)
    history.append(level)

    # Round 2: read each link with both sides in one call.
    links = link_sections(sections)
    chosen, dropped = links[: cfg.max_links], links[cfg.max_links:]

    def connect(link: Tuple[float, int, int]) -> Any:
        pair = [sections[link[1]], sections[link[2]]]
        body = "\n\n".join(s.shown(files) for s in pair)
        doc_ids = {s.doc_id for s in pair}
        extra: List[str] = []
        have: Set[Tuple[str, int]] = set()
        for phrase in dict.fromkeys(p for s in pair for p in lookups.get(s.section_id, [])[: cfg.lookups]):
            try:
                hits = search_fn(phrase, 4)
            except Exception:
                continue
            fresh = next((h for h in hits if (h["doc_id"], h["start_line"]) not in have and not any(
                h["doc_id"] == s.doc_id and s.start < h["start_line"] <= s.end for s in pair)), None)
            if fresh:
                have.add((fresh["doc_id"], fresh["start_line"]))
                doc_ids.add(fresh["doc_id"])
                extra.append(f"{_file_label(fresh['doc_id'], files)} | start_line={fresh['start_line']} | score={fresh['score']:.2f}\n{fresh['snippet']}")
        if extra:
            body += "\n\nLOOKED UP FOR THESE PASSAGES:\n\n" + "\n\n".join(extra)
        title = f"{pair[0].label} + {pair[1].label}"
        return title, reader.ask(CONNECT_PROMPT, body, doc_ids, title)

    level = []
    unexamined = [f"{sections[i].label} + {sections[j].label}" for _, i, j in dropped]
    ids = {s.section_id: f"s{n}" for n, s in enumerate(sections, 1)}
    for n, (link, (title, (findings, _, error, messages))) in enumerate(zip(chosen, run_all(chosen, connect)), 1):
        record(level, f"p{n}", ids[sections[link[1]].section_id], 1, title, messages, findings, error)
        if error:
            unexamined.append(title)
    history.append(level)

    findings, ledger = _collect(found, cfg.max_findings)
    return CoverResult(
        findings=findings,
        frontier_history=history,
        depths_completed=2,
        beams_evaluated=sum(map(len, history)),
        budget_stopped=reader.budget_stopped,
        contexts=contexts,
        coverage={
            "sections": len(everything), "unread": unread, "links": len(links), "unexamined": unexamined,
            "findings_reported": len(ledger), "findings_kept": len(findings),
        },
        ledger=ledger,
    )
