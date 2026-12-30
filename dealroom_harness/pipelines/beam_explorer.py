"""Pipeline module: Diverse Beam Search VDR multi-hop evidence explorer.

Provides a low-variance, parallelizable search counterpart to MCTS
(`mcts_explorer.py`) for A/B benchmarking on large Virtual Data Rooms:
  Depth 0: Seed beams from DealBaselineCard headline claims, triage cards, and BM25 probes
  Depth d -> d+1:
    1. Evaluate active beams in parallel (ThreadPoolExecutor for real LMs; 1 worker for ScriptedLM)
    2. Score each beam with a deterministic, zero-leakage materiality + corroboration reward
    3. Prune with Diverse Beam Search (folder/category group penalty prevents beam collapse)
    4. Expand top-B surviving beams into deeper cross-folder follow-up hypotheses

Pure Python 3.9+ stdlib. Zero rubric/criteria leakage.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from dealroom_harness.llm import BudgetExceeded, ScriptedLM
from dealroom_harness.pipelines.beamsearch_qa import answer_beamsearch_qa
from dealroom_harness.types import (
    DealBaselineCard,
    DocRecord,
    DocWindow,
    FindingRecord,
    LMCallable,
    Message,
    SearchResult,
    ToolSpec,
    TriageCard,
)

SearchFn = Callable[..., List[SearchResult]]
ReadFn = Callable[..., DocWindow]

_DOLLAR_RE = re.compile(
    r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(billion|bn|b|million|mm|mn|m|thousand|k)?\b",
    re.IGNORECASE,
)


@dataclass
class BeamConfig:
    """Hyperparameters and guardrails for Diverse Beam Search VDR exploration."""

    beam_width: int = 10
    max_depth: int = 3
    branch_factor: int = 1
    hop_budget: int = 2
    max_findings: int = 40
    diversity_penalty: float = 0.25
    dedup_jaccard: float = 0.60
    max_workers: Optional[int] = None
    search_first: bool = True  # beamsearch_qa: retrieve evidence before the first model call

    @classmethod
    def from_env(cls, **overrides: Any) -> "BeamConfig":
        def _env_int(name: str, default: int) -> int:
            raw = os.environ.get(name, "").strip()
            if not raw:
                return default
            try:
                return max(1, int(raw))
            except ValueError:
                return default

        cfg = cls(
            beam_width=_env_int("DEALROOM_BEAM_WIDTH", cls.beam_width),
            max_depth=_env_int("DEALROOM_BEAM_DEPTH", cls.max_depth),
            branch_factor=_env_int("DEALROOM_BEAM_BRANCH", cls.branch_factor),
            search_first=os.environ.get("DEALROOM_BEAMSEARCH_SEARCH_FIRST", "1").strip().lower() not in ("0", "false", "no", "off"),
        )
        for k, v in overrides.items():
            if hasattr(cfg, k) and v is not None:
                setattr(cfg, k, v)
        return cfg


@dataclass
class BeamState:
    """One investigative hypothesis beam at a given search depth."""

    beam_id: str
    parent_id: Optional[str]
    depth: int
    title: str
    question: str
    folder: Optional[str] = None
    risk_category: str = "Other"
    prior: float = 0.5
    step_score: float = 0.0
    cumulative_score: float = 0.0
    status: str = ""
    exposure_usd: Optional[float] = None
    support_docs: List[str] = field(default_factory=list)
    finding_title: str = ""
    error: str = ""
    query: str = ""  # search words for the first look; the question is used if empty
    doc_id: str = ""  # file and line that produced this lead, if any
    start_line: int = 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "beam_id": self.beam_id,
            "parent_id": self.parent_id,
            "depth": self.depth,
            "title": self.title,
            "question": self.question,
            "folder": self.folder,
            "risk_category": self.risk_category,
            "prior": round(self.prior, 4),
            "step_score": round(self.step_score, 4),
            "cumulative_score": round(self.cumulative_score, 4),
            "status": self.status,
            "exposure_usd": self.exposure_usd,
            "support_docs": list(self.support_docs),
            "finding_title": self.finding_title,
            "error": self.error,
        }


@dataclass
class BeamResult:
    """Final output of a Diverse Beam Search VDR exploration run."""

    findings: List[FindingRecord]
    frontier_history: List[List[Dict[str, Any]]]
    depths_completed: int
    beams_evaluated: int
    budget_stopped: bool = False
    contexts: List[Dict[str, Any]] = field(default_factory=list)  # what each beam's last model call was sent

    @property
    def lost_to_errors(self) -> int:
        return sum(1 for depth in self.frontier_history for b in depth if b.get("error"))

    def to_dict(self) -> Dict[str, Any]:
        confirmed = sum(1 for f in self.findings if f.status == "confirmed_red_flag")
        cleared = sum(1 for f in self.findings if f.status == "cleared_non_issue")
        return {
            "depths_completed": self.depths_completed,
            "beams_evaluated": self.beams_evaluated,
            "budget_stopped": self.budget_stopped,
            "lost_to_errors": self.lost_to_errors,
            "findings_count": len(self.findings),
            "confirmed_red_flags": confirmed,
            "cleared_non_issues": cleared,
            "frontier_history": self.frontier_history,
            "findings": [asdict(f) for f in self.findings],
        }


def _norm_tokens(text: str) -> Set[str]:
    stop = {"the", "and", "for", "with", "from", "that", "this", "issue", "risk", "flag", "potential"}
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 3 and t not in stop}


def _jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _top_folder(doc_id: str) -> str:
    if not doc_id or "/" not in doc_id:
        return "root"
    return doc_id.split("/", 1)[0].strip() or "root"


def _max_dollar(text: str) -> float:
    best = 0.0
    for m in _DOLLAR_RE.finditer(text or ""):
        try:
            val = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        unit = (m.group(2) or "").lower()
        if unit in ("billion", "bn", "b"):
            val *= 1_000_000_000.0
        elif unit in ("million", "mm", "mn", "m"):
            val *= 1_000_000.0
        elif unit in ("thousand", "k"):
            val *= 1_000.0
        if val > best:
            best = val
    return best


def score_beam_candidate(finding: FindingRecord, *, is_duplicate: bool = False) -> float:
    """Deterministic zero-leakage score for a single beam evaluation step."""
    if is_duplicate:
        return -0.25
    status = (finding.status or "unsubstantiated").strip().lower()
    if status == "confirmed_red_flag":
        score = 1.0
        if finding.exposure_usd is not None and finding.exposure_usd > 0:
            score += min(0.8, 0.10 * math.log10(max(1.0, float(finding.exposure_usd))))
        if finding.verified_quotes:
            score += 0.25
        if len(finding.support_docs) >= 2:
            score += 0.20
        return round(score, 4)
    if status == "cleared_non_issue":
        return 0.35
    return -0.20


def prune_diverse_beams(
    candidates: Sequence[BeamState],
    *,
    beam_width: int,
    diversity_penalty: float = 0.25,
) -> List[BeamState]:
    """Select top-B beams using Diverse Beam Search (penalizing repeated folder/category)."""
    if beam_width <= 0 or not candidates:
        return []
    remaining = list(candidates)
    selected: List[BeamState] = []
    folder_counts: Dict[str, int] = {}
    cat_counts: Dict[str, int] = {}

    while remaining and len(selected) < beam_width:
        best_idx = 0
        best_eff = -float("inf")
        for i, cand in enumerate(remaining):
            f_key = (cand.folder or cand.risk_category or "root").lower()
            c_key = (cand.risk_category or "Other").lower()
            penalty = diversity_penalty * (folder_counts.get(f_key, 0) + 0.5 * cat_counts.get(c_key, 0))
            eff = cand.cumulative_score - penalty
            if eff > best_eff:
                best_eff = eff
                best_idx = i
        chosen = remaining.pop(best_idx)
        selected.append(chosen)
        f_key = (chosen.folder or chosen.risk_category or "root").lower()
        c_key = (chosen.risk_category or "Other").lower()
        folder_counts[f_key] = folder_counts.get(f_key, 0) + 1
        cat_counts[c_key] = cat_counts.get(c_key, 0) + 1
    return selected


class BeamExplorer:
    """Diverse Beam Search multi-hop evidence explorer over a Virtual Data Room."""

    def __init__(
        self,
        *,
        baseline: DealBaselineCard,
        docs_by_id: Dict[str, DocRecord],
        search_fn: SearchFn,
        read_fn: ReadFn,
        lm: LMCallable,
        triage_cards: Sequence[TriageCard] = (),
        config: Optional[BeamConfig] = None,
        baseline_context: str = "",
        seed_queries: Sequence[str] = (),
    ) -> None:
        self.baseline = baseline
        self.docs_by_id = docs_by_id
        self.search_fn = search_fn
        self.read_fn = read_fn
        self.lm = lm
        self.triage_cards = list(triage_cards)
        self.config = config or BeamConfig.from_env()
        self.baseline_context = baseline_context
        self.seed_queries = [q.strip() for q in seed_queries if q and q.strip()]

        self._next_id = 0
        self.findings: List[FindingRecord] = []
        self.contexts: List[Dict[str, Any]] = []
        self._seen_title_tokens: List[Set[str]] = []
        self._seen_questions: Set[str] = set()

    def _new_beam_id(self, depth: int) -> str:
        bid = f"d{depth}_b{self._next_id}"
        self._next_id += 1
        return bid

    def _resolve_workers(self) -> int:
        if isinstance(self.lm, ScriptedLM):
            return 1
        if self.config.max_workers is not None:
            return max(1, int(self.config.max_workers))
        raw = os.environ.get("DEALROOM_CONCURRENCY", "6").strip()
        try:
            return max(1, int(raw))
        except ValueError:
            return 6

    def _is_duplicate_title(self, title: str) -> bool:
        toks = _norm_tokens(title)
        if not toks:
            return False
        return any(_jaccard(toks, prev) >= self.config.dedup_jaccard for prev in self._seen_title_tokens)

    def _record_title(self, title: str) -> None:
        toks = _norm_tokens(title)
        if toks:
            self._seen_title_tokens.append(toks)

    def seed_initial_beams(self) -> List[BeamState]:
        """Create Depth-0 candidate beams from explicit seed queries, headline claims, triage cards, and BM25 probes."""
        candidates: List[BeamState] = []

        # 0. Explicit caller / tool seed queries (highest priority)
        for sq in self.seed_queries[: self.config.beam_width]:
            if sq.lower() in self._seen_questions:
                continue
            self._seen_questions.add(sq.lower())
            candidates.append(
                BeamState(
                    beam_id=self._new_beam_id(0),
                    parent_id=None,
                    depth=0,
                    title=sq[:100],
                    question=sq,
                    folder=None,
                    risk_category="Other",
                    prior=1.0,
                    cumulative_score=1.0,
                )
            )

        # 1. Headline management claims from DealBaselineCard
        for claim in (self.baseline.headline_claims or [])[: min(4, self.config.beam_width)]:
            q = (
                f"Cross-check headline management claim '{claim}' against underlying supporting "
                f"schedules, trial balances, and contracts for discrepancies or omissions."
            )
            if q.lower() in self._seen_questions:
                continue
            self._seen_questions.add(q.lower())
            candidates.append(
                BeamState(
                    beam_id=self._new_beam_id(0),
                    parent_id=None,
                    depth=0,
                    title=claim[:100],
                    question=q,
                    query=claim,
                    folder=None,
                    risk_category="Financial/Valuation",
                    prior=0.90,
                    cumulative_score=0.90,
                )
            )

        # 2. Actionable triage cards ranked by dollar materiality & quote verification
        actionable = [
            c for c in self.triage_cards if c.classification in ("candidate_red_flag", "cross_check_needed")
        ]

        def _card_prior(card: TriageCard) -> float:
            p = 0.55 if card.classification == "candidate_red_flag" else 0.45
            if card.quote_verified:
                p += 0.20
            usd = _max_dollar(" ".join([card.title, card.reason, " ".join(card.numbers or [])]))
            if usd >= 10_000_000.0:
                p += 0.35
            elif usd >= 1_000_000.0:
                p += 0.25
            elif usd >= 100_000.0:
                p += 0.15
            return round(min(1.2, p), 4)

        actionable.sort(key=lambda c: (-_card_prior(c), c.doc_id))
        for card in actionable:
            if len(candidates) >= self.config.beam_width * 3:
                break
            detail_bits = [x for x in (card.title, ", ".join(card.numbers[:3]), ", ".join(card.entities[:2])) if x]
            detail = "; ".join(detail_bits) or card.reason or card.risk_category
            q = (
                f"Verify '{detail}' flagged in {card.doc_id} ({card.risk_category}) against "
                f"governing deal documents, schedules, and related records."
            )
            if q.lower() in self._seen_questions:
                continue
            self._seen_questions.add(q.lower())
            fld = _top_folder(card.doc_id)
            pr = _card_prior(card)
            candidates.append(
                BeamState(
                    beam_id=self._new_beam_id(0),
                    parent_id=None,
                    depth=0,
                    title=(card.title or detail)[:100],
                    question=q,
                    folder=None if fld == "root" else fld,
                    risk_category=card.risk_category or "Other",
                    prior=pr,
                    cumulative_score=pr,
                    query=detail,
                    doc_id=card.doc_id,
                )
            )

        # 3. Folder-scoped multi-angle BM25 probes when no triage cards were provided (fast zero-triage mode)
        if not actionable:
            folder_query_angles: Dict[str, List[Tuple[str, str, float]]] = {
                "financ": [
                    ("adjusted EBITDA OIBDA bridge overstatement normalization add-back", "Financial/Valuation", 0.95),
                    ("trial balance accrued reserve contingency legal settlement fee", "Financial/Valuation", 0.92),
                    ("KPI paid subscribers revenue recognition deferred churn redemption", "Financial/Valuation", 0.88),
                    ("retention pool severance change of control transaction expense", "Financial/Valuation", 0.88),
                ],
                "account": [
                    ("adjusted EBITDA OIBDA bridge overstatement normalization add-back", "Financial/Valuation", 0.95),
                    ("trial balance accrued reserve contingency legal settlement fee", "Financial/Valuation", 0.92),
                ],
                "transact": [
                    ("success fee engagement letter advisor contingent fee add-back", "Contractual/Commercial", 0.92),
                    ("merger agreement indemnity cap escrow holdback net debt definition", "Contractual/Commercial", 0.88),
                ],
                "commerc": [
                    ("change of control anti-assignment consent termination notice renewal", "Contractual/Commercial", 0.85),
                    ("customer redemption refund pricing credit rebate dispute", "Contractual/Commercial", 0.82),
                ],
                "litig": [
                    ("litigation complaint damages demand settlement reserve accrual uncapped", "Litigation", 0.85),
                ],
                "legal": [
                    ("litigation complaint damages demand settlement reserve accrual uncapped", "Litigation", 0.85),
                ],
                "regulat": [
                    ("notice of violation permit untransferred penalty enforcement inquiry", "Environmental/Regulatory", 0.82),
                ],
                "tax": [
                    ("tax audit deficiency nexus unreserved liability indemnity", "Tax", 0.78),
                ],
                "insur": [
                    ("key exclusion gradual contamination tail policy coverage gap", "Insurance", 0.78),
                ],
                "employ": [
                    ("retention pool severance change of control union NLRB ERISA", "Employment/Labor", 0.84),
                ],
                "labor": [
                    ("retention pool severance change of control union NLRB ERISA", "Employment/Labor", 0.84),
                ],
                "ip": [
                    ("open source license infringement ownership assignment dispute", "IP/Technology", 0.75),
                ],
                "tech": [
                    ("open source license infringement ownership assignment dispute", "IP/Technology", 0.75),
                ],
            }
            top_folders = sorted({_top_folder(did) for did in self.docs_by_id})
            non_root_folders = [f for f in top_folders if f != "root"]

            if non_root_folders:
                probe_specs: List[Tuple[str, Optional[str], List[Tuple[str, str, float]]]] = []
                for fld in non_root_folders:
                    fld_low = fld.lower()
                    angles: List[Tuple[str, str, float]] = []
                    for key, key_angles in folder_query_angles.items():
                        if key in fld_low:
                            angles = key_angles
                            break
                    if not angles:
                        angles = [("discrepancy overstatement violation change of control unaccrued liability", "Other", 0.62)]
                    probe_specs.append((fld, fld, angles))
            else:
                # Flat single-folder VDR (e.g., Project Ridgeline): infer active domains from filenames
                joined_names = " ".join(self.docs_by_id.keys()).lower()
                flat_domain_map: List[Tuple[str, str, List[Tuple[str, str, float]]]] = [
                    ("Financial/QoE", r"qoe|financ|ebitda|credit|debt", folder_query_angles["financ"]),
                    ("Environmental/Permits", r"environ|permit|esa|phase-ii", [
                        ("permit untransferred pending transfer hazardous waste phase II remediation accrual", "Environmental/Regulatory", 0.92),
                    ]),
                    ("Commercial/Contracts", r"customer|contract|vendor|supplier", folder_query_angles["commerc"]),
                    ("Litigation/Regulatory", r"litig|regulat|dispute|violation", [
                        ("notice of violation penalty litigation settlement accrual reserve", "Litigation", 0.90),
                    ]),
                    ("Insurance", r"insur|pll|policy", folder_query_angles["insur"]),
                    ("Employment/Benefits", r"employ|benefit|labor", folder_query_angles["employ"]),
                    ("Corporate/Structure", r"org-chart|equity|lease|loi|cim", folder_query_angles["transact"]),
                ]
                probe_specs = [
                    (label, None, angs)
                    for label, pat, angs in flat_domain_map
                    if re.search(pat, joined_names)
                ] or [("root", None, [("discrepancy overstatement violation change of control unaccrued liability", "Other", 0.62)])]

            for fld_label, fld_filter, angles in probe_specs:
                seen_doc_in_fld: Set[str] = set()
                for q_terms, cat, prior in angles:
                    try:
                        hits = self.search_fn(q_terms, k=6, folder=fld_filter)
                    except TypeError:
                        hits = self.search_fn(q_terms, k=6)
                    if cat == "Financial/Valuation":
                        hits = sorted(
                            hits,
                            key=lambda h: (0 if str(h.get("doc_id", "")).lower().endswith(".xlsx") else 1),
                        )
                    added_for_angle = 0
                    for h in hits:
                        if h["doc_id"] in seen_doc_in_fld:
                            continue
                        seen_doc_in_fld.add(h["doc_id"])
                        q = (
                            f"Audit {h['doc_id']} (around line {h['start_line']}) in '{fld_label}' "
                            f"regarding {q_terms}. Quantify exact dollar discrepancies, unaccrued "
                            f"liabilities, overstatements, or contractual triggers, and cross-check "
                            f"against governing deal agreements and trial balances."
                        )
                        if q.lower() in self._seen_questions:
                            continue
                        self._seen_questions.add(q.lower())
                        candidates.append(
                            BeamState(
                                beam_id=self._new_beam_id(0),
                                parent_id=None,
                                depth=0,
                                title=f"{fld_label}: {h['doc_id'].rsplit('/', 1)[-1]}"[:100],
                                question=q,
                                folder=fld_filter,
                                risk_category=cat,
                                prior=prior,
                                cumulative_score=prior,
                                query=q_terms,
                                doc_id=h["doc_id"],
                                start_line=int(h["start_line"]),
                            )
                        )
                        added_for_angle += 1
                        if added_for_angle >= 2:
                            break

        return prune_diverse_beams(
            candidates,
            beam_width=self.config.beam_width,
            diversity_penalty=self.config.diversity_penalty,
        )

    def _evaluate_one(self, beam: BeamState) -> Tuple[BeamState, Optional[FindingRecord], bool]:
        budget_hit = False
        context: Dict[str, Any] = {"beam_id": beam.beam_id, "question": beam.question, "messages": []}
        self.contexts.append(context)

        def _guarded_lm(msgs: List[Message]) -> str:
            nonlocal budget_hit
            context["messages"] = [dict(m) for m in msgs]
            try:
                return self.lm(msgs)
            except BudgetExceeded:
                budget_hit = True
                raise

        finding = answer_beamsearch_qa(
            beam.question,
            self.search_fn,
            self.read_fn,
            self.docs_by_id,
            _guarded_lm,
            hop_budget=self.config.hop_budget,
            baseline_context=self.baseline_context,
            query=beam.query,
            doc_id=beam.doc_id,
            start_line=beam.start_line,
            search_first=self.config.search_first,
        )
        return beam, finding, budget_hit

    def expand_beam(self, beam: BeamState, finding: FindingRecord) -> List[BeamState]:
        """Generate up to `branch_factor` deeper cross-document follow-up beams from a confirmed finding."""
        if beam.depth + 1 >= self.config.max_depth:
            return []
        if finding.status != "confirmed_red_flag" or not finding.title:
            return []

        followups = [
            (
                f"Reserve/Indemnity Check: {finding.title[:70]}",
                (
                    f"Cross-check governing transaction agreements, balance-sheet accruals/reserves, "
                    f"and escrow/indemnity caps for '{finding.title}'."
                ),
            ),
            (
                f"Insurance/Downstream Impact: {finding.title[:70]}",
                (
                    f"Check insurance policies, exclusions, and related commercial/debt covenants "
                    f"for unmitigated exposure related to '{finding.title}'."
                ),
            ),
        ]

        children: List[BeamState] = []
        for title, q in followups[: self.config.branch_factor]:
            if q.lower() in self._seen_questions:
                continue
            self._seen_questions.add(q.lower())
            children.append(
                BeamState(
                    beam_id=self._new_beam_id(beam.depth + 1),
                    parent_id=beam.beam_id,
                    depth=beam.depth + 1,
                    title=title,
                    question=q,
                    folder=None,  # allow cross-folder verification on deeper hops
                    risk_category=finding.category or beam.risk_category,
                    prior=0.75,
                    cumulative_score=beam.cumulative_score,
                    query=finding.title,
                )
            )
        return children

    def run(self) -> BeamResult:
        """Execute Diverse Beam Search across depths `0 .. max_depth - 1`."""
        frontier = self.seed_initial_beams()
        frontier_history: List[List[Dict[str, Any]]] = []
        depths_completed = 0
        beams_evaluated = 0
        budget_stopped = False
        workers = self._resolve_workers()

        for _depth in range(self.config.max_depth):
            if not frontier or len(self.findings) >= self.config.max_findings:
                break

            if workers <= 1 or len(frontier) <= 1:
                eval_results: List[Tuple[BeamState, Optional[FindingRecord], bool]] = []
                for b in frontier:
                    res = self._evaluate_one(b)
                    eval_results.append(res)
                    if res[2]:
                        budget_stopped = True
                        break
            else:
                with ThreadPoolExecutor(max_workers=min(workers, len(frontier))) as pool:
                    eval_results = list(pool.map(self._evaluate_one, frontier))

            scored_beams: List[Tuple[BeamState, FindingRecord]] = []
            for beam, finding, hit_budget in eval_results:
                if hit_budget:
                    budget_stopped = True
                    continue
                if finding is None:
                    continue
                beams_evaluated += 1
                is_dup = bool(finding.title) and self._is_duplicate_title(finding.title)
                step_score = score_beam_candidate(finding, is_duplicate=is_dup)

                beam.step_score = step_score
                beam.cumulative_score = round(beam.cumulative_score + step_score, 4)
                beam.error = finding.error
                beam.status = "error" if finding.error else ("duplicate" if is_dup else finding.status)
                beam.exposure_usd = finding.exposure_usd
                beam.support_docs = list(finding.support_docs)
                beam.finding_title = finding.title

                if not is_dup and finding.status in ("confirmed_red_flag", "cleared_non_issue"):
                    self._record_title(finding.title)
                    if len(self.findings) < self.config.max_findings:
                        self.findings.append(finding)
                scored_beams.append((beam, finding))

            frontier_history.append([b.to_dict() for b, _ in scored_beams])
            depths_completed += 1

            if budget_stopped or len(self.findings) >= self.config.max_findings:
                break

            # Diverse-prune surviving beams and expand into next depth
            finding_by_id = {b.beam_id: f for b, f in scored_beams}
            surviving = prune_diverse_beams(
                [b for b, _ in scored_beams if b.step_score > 0],
                beam_width=self.config.beam_width,
                diversity_penalty=self.config.diversity_penalty,
            )
            next_candidates: List[BeamState] = []
            for b in surviving:
                next_candidates.extend(self.expand_beam(b, finding_by_id[b.beam_id]))
            frontier = prune_diverse_beams(
                next_candidates,
                beam_width=self.config.beam_width,
                diversity_penalty=self.config.diversity_penalty,
            )

        return BeamResult(
            findings=list(self.findings),
            frontier_history=frontier_history,
            depths_completed=depths_completed,
            beams_evaluated=beams_evaluated,
            budget_stopped=budget_stopped,
            contexts=list(self.contexts),
        )


def run_beam_exploration(
    baseline: DealBaselineCard,
    docs_by_id: Dict[str, DocRecord],
    search_fn: SearchFn,
    read_fn: ReadFn,
    lm: LMCallable,
    *,
    triage_cards: Sequence[TriageCard] = (),
    config: Optional[BeamConfig] = None,
    baseline_context: str = "",
    seed_queries: Sequence[str] = (),
) -> BeamResult:
    """Convenience entry point to run Diverse Beam Search over a VDR."""
    explorer = BeamExplorer(
        baseline=baseline,
        docs_by_id=docs_by_id,
        search_fn=search_fn,
        read_fn=read_fn,
        lm=lm,
        triage_cards=triage_cards,
        config=config,
        baseline_context=baseline_context,
        seed_queries=seed_queries,
    )
    return explorer.run()


def export_beam_trace(result: BeamResult, output_path: Path) -> Path:
    """Persist an inspectable `beam_trace.json` artifact for UI visualization."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    return output_path


def make_beam_search_tool(
    baseline: DealBaselineCard,
    docs_by_id: Dict[str, DocRecord],
    search_fn: SearchFn,
    read_fn: ReadFn,
    lm: LMCallable,
    *,
    triage_cards: Sequence[TriageCard] = (),
    config: Optional[BeamConfig] = None,
    baseline_context: str = "",
) -> ToolSpec:
    """Wrap Diverse Beam Search as a standalone read-only `ToolSpec` (`beam_search`)."""
    base_cfg = config or BeamConfig.from_env()

    def _fn(
        seed_query: Optional[str] = None,
        beam_width: Optional[int] = None,
        max_depth: Optional[int] = None,
        branch_factor: Optional[int] = None,
        hop_budget: Optional[int] = None,
    ) -> Dict[str, Any]:
        run_cfg = BeamConfig(
            beam_width=beam_width if beam_width is not None else base_cfg.beam_width,
            max_depth=max_depth if max_depth is not None else base_cfg.max_depth,
            branch_factor=branch_factor if branch_factor is not None else base_cfg.branch_factor,
            hop_budget=hop_budget if hop_budget is not None else base_cfg.hop_budget,
            max_findings=base_cfg.max_findings,
            diversity_penalty=base_cfg.diversity_penalty,
            dedup_jaccard=base_cfg.dedup_jaccard,
            max_workers=base_cfg.max_workers,
        )
        seeds = [seed_query] if (seed_query and seed_query.strip()) else []
        res = run_beam_exploration(
            baseline,
            docs_by_id,
            search_fn,
            read_fn,
            lm,
            triage_cards=triage_cards,
            config=run_cfg,
            baseline_context=baseline_context,
            seed_queries=seeds,
        )
        return res.to_dict()

    return ToolSpec(
        name="beam_search",
        description=(
            "Run Diverse Beam Search multi-hop evidence exploration across VDR folders/domains, "
            "pruning duplicate categories and expanding confirmed red flags into deeper reserve/insurance checks."
        ),
        parameters={
            "type": "object",
            "properties": {
                "seed_query": {
                    "type": "string",
                    "description": "Optional initial cross-document hypothesis or discrepancy question to seed Depth 0.",
                },
                "beam_width": {
                    "type": "integer",
                    "description": "Number of diverse beams to retain per depth (default 10).",
                },
                "max_depth": {
                    "type": "integer",
                    "description": "Maximum beam expansion depth (default 3).",
                },
                "branch_factor": {
                    "type": "integer",
                    "description": "Follow-up hypotheses spawned per confirmed finding (default 1).",
                },
                "hop_budget": {
                    "type": "integer",
                    "description": "Maximum search/read hops per beam evaluation (default 2).",
                },
            },
        },
        fn=_fn,
        read_only=True,
    )
