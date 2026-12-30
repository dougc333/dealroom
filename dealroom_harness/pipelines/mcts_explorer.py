"""Pipeline module: Monte Carlo Tree Search (MCTS) VDR evidence explorer.

Performs bounded, budget-capped UCB1 tree search over a Virtual Data Room's
folder and hypothesis graph:
  Root (DealBaselineCard + Manifest)
    └── Folder / Domain Nodes (e.g. 4.0 Financial, 13.0 Litigation, ...)
          └── Hypothesis Nodes (cross-doc discrepancies, unaccrued liabilities, ...)
                └── Follow-up Cross-Doc Hypotheses (entity / clause chains)

Each MCTS iteration executes:
  1. Selection (UCB1 with materiality prior)
  2. Expansion (triage cards + BM25 folder probes + optional LM query proposal)
  3. Simulation (bounded verify_cross_doc rollout)
  4. Backpropagation (zero-leakage composite reward up to root)

Pure Python 3.9+ stdlib. Zero rubric/criteria leakage.
"""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from dealroom_harness.llm import BudgetExceeded, OutputTruncated, split_thinking
from dealroom_harness.pipelines.cross_doc_qa import verify_cross_doc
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

_EXPAND_SYSTEM_PROMPT = """You are an M&A due diligence strategist proposing targeted cross-document verification hypotheses.
Given a VDR folder, Deal Baseline Card, and snippet hits, return ONLY valid JSON:
{
  "hypotheses": [
    {
      "title": "Short specific discrepancy or risk hypothesis",
      "question": "Concrete cross-document verification question citing exact entities, contracts, or dollar figures"
    }
  ]
}
Propose at most 3 high-materiality, non-duplicate hypotheses."""

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
_HIGH_PRIORITY_FOLDER_RE = re.compile(
    r"financ|account|tax|litig|legal|transact|contract|commerc|regulat|environ|insur|employ|labor|ip|tech",
    re.IGNORECASE,
)


@dataclass
class MCTSConfig:
    """Hyperparameters and guardrails for MCTS VDR exploration."""

    rollouts: int = 24
    exploration_c: float = 1.414
    max_depth: int = 3
    branch_factor: int = 3
    hop_budget: int = 2
    max_findings: int = 40
    dedup_jaccard: float = 0.60
    use_lm_expansion: bool = True

    @classmethod
    def from_env(cls, **overrides: Any) -> "MCTSConfig":
        raw_rollouts = os.environ.get("DEALROOM_MCTS_ROLLOUTS", "").strip()
        rollouts = cls.rollouts
        if raw_rollouts:
            try:
                rollouts = max(1, int(raw_rollouts))
            except ValueError:
                pass
        cfg = cls(rollouts=rollouts)
        for k, v in overrides.items():
            if hasattr(cfg, k) and v is not None:
                setattr(cfg, k, v)
        return cfg


@dataclass
class MCTSNode:
    """A single node in the MCTS VDR investigation tree."""

    node_id: str
    parent_id: Optional[str]
    depth: int
    kind: str  # "root" | "folder" | "hypothesis"
    label: str
    folder: Optional[str] = None
    question: str = ""
    prior: float = 0.5
    visits: int = 0
    total_reward: float = 0.0
    children: List[str] = field(default_factory=list)
    expanded: bool = False
    simulated: bool = False
    status: str = ""
    finding_title: str = ""
    exposure_usd: Optional[float] = None
    error: str = ""

    @property
    def mean_reward(self) -> float:
        return (self.total_reward / self.visits) if self.visits > 0 else 0.0

    def ucb1(self, parent_visits: int, c: float = 1.414) -> float:
        """UCB1 score with lightweight materiality prior tie-breaker."""
        if self.visits == 0:
            return float("inf")
        explore = c * math.sqrt(math.log(max(1, parent_visits)) / self.visits)
        return self.mean_reward + explore + (0.15 * self.prior)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "parent_id": self.parent_id,
            "depth": self.depth,
            "kind": self.kind,
            "label": self.label,
            "folder": self.folder,
            "question": self.question,
            "prior": round(self.prior, 4),
            "visits": self.visits,
            "total_reward": round(self.total_reward, 4),
            "mean_reward": round(self.mean_reward, 4),
            "children": list(self.children),
            "expanded": self.expanded,
            "simulated": self.simulated,
            "status": self.status,
            "finding_title": self.finding_title,
            "exposure_usd": self.exposure_usd,
            "error": self.error,
        }


@dataclass
class MCTSResult:
    """Final output of an MCTS VDR exploration run."""

    findings: List[FindingRecord]
    nodes: Dict[str, MCTSNode]
    root_id: str
    rollouts_completed: int
    budget_stopped: bool = False

    @property
    def lost_to_errors(self) -> int:
        return sum(1 for n in self.nodes.values() if n.error)

    def to_dict(self) -> Dict[str, Any]:
        confirmed = sum(1 for f in self.findings if f.status == "confirmed_red_flag")
        cleared = sum(1 for f in self.findings if f.status == "cleared_non_issue")
        return {
            "root_id": self.root_id,
            "rollouts_completed": self.rollouts_completed,
            "budget_stopped": self.budget_stopped,
            "lost_to_errors": self.lost_to_errors,
            "total_nodes": len(self.nodes),
            "findings_count": len(self.findings),
            "confirmed_red_flags": confirmed,
            "cleared_non_issues": cleared,
            "nodes": {nid: n.to_dict() for nid, n in self.nodes.items()},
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


def score_finding_reward(finding: FindingRecord, *, is_duplicate: bool = False) -> float:
    """Compute a deterministic, zero-leakage MCTS rollout reward for a FindingRecord."""
    if is_duplicate:
        return -0.25
    status = (finding.status or "unsubstantiated").strip().lower()
    if status == "confirmed_red_flag":
        reward = 1.0
        if finding.exposure_usd is not None and finding.exposure_usd > 0:
            reward += min(0.8, 0.10 * math.log10(max(1.0, float(finding.exposure_usd))))
        if finding.verified_quotes:
            reward += 0.25
        if len(finding.support_docs) >= 2:
            reward += 0.20
        return round(reward, 4)
    if status == "cleared_non_issue":
        return 0.35
    return -0.20


def _top_folder(doc_id: str) -> str:
    if not doc_id or "/" not in doc_id:
        return "root"
    return doc_id.split("/", 1)[0].strip() or "root"


_FLAT_DOMAIN_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("domain:Financial/QoE", re.compile(r"qoe|financ|ebitda|oibda|credit|debt|account", re.IGNORECASE)),
    ("domain:Environmental/Permits", re.compile(r"environ|permit|esa|phase-ii|remediat", re.IGNORECASE)),
    ("domain:Commercial/Contracts", re.compile(r"customer|contract|vendor|supplier|commerc", re.IGNORECASE)),
    ("domain:Litigation/Regulatory", re.compile(r"litig|regulat|dispute|violation|claim", re.IGNORECASE)),
    ("domain:Insurance", re.compile(r"insur|pll|policy|coverage", re.IGNORECASE)),
    ("domain:Employment/Benefits", re.compile(r"employ|benefit|labor|sever|union", re.IGNORECASE)),
    ("domain:Corporate/Structure", re.compile(r"org-chart|equity|lease|loi|cim|memorandum|corp", re.IGNORECASE)),
]


def _infer_flat_domain(doc_id: str) -> str:
    for domain_key, pat in _FLAT_DOMAIN_PATTERNS:
        if pat.search(doc_id or ""):
            return domain_key
    return "domain:General"


def extract_folder_buckets(
    docs_by_id: Dict[str, DocRecord],
    triage_cards: Sequence[TriageCard],
) -> List[Tuple[str, float, List[TriageCard]]]:
    """Partition VDR documents and triage cards into folder (or flat-room domain) buckets with priors."""
    raw_folders = {_top_folder(doc_id) for doc_id in docs_by_id}
    use_virtual_domains = raw_folders == {"root"} and len(docs_by_id) > 1

    def _bucket_of(doc_id: str) -> str:
        return _infer_flat_domain(doc_id) if use_virtual_domains else _top_folder(doc_id)

    folder_doc_counts: Dict[str, int] = {}
    for doc_id in docs_by_id:
        fld = _bucket_of(doc_id)
        folder_doc_counts[fld] = folder_doc_counts.get(fld, 0) + 1

    cards_by_folder: Dict[str, List[TriageCard]] = {}
    for card in triage_cards:
        if card.classification not in ("candidate_red_flag", "cross_check_needed"):
            continue
        fld = _bucket_of(card.doc_id)
        cards_by_folder.setdefault(fld, []).append(card)
        folder_doc_counts.setdefault(fld, 1)

    if not folder_doc_counts:
        return [("root", 0.5, [])]

    max_cards = max((len(v) for v in cards_by_folder.values()), default=1) or 1
    out: List[Tuple[str, float, List[TriageCard]]] = []
    for fld in sorted(folder_doc_counts.keys()):
        fcards = cards_by_folder.get(fld, [])
        prior = 0.25 + 0.45 * (len(fcards) / max_cards)
        if _HIGH_PRIORITY_FOLDER_RE.search(fld):
            prior = min(1.0, prior + 0.25)
        out.append((fld, round(min(1.0, prior), 4), fcards))

    out.sort(key=lambda t: (-t[1], t[0]))
    return out


def _parse_lm_hypotheses(raw: str) -> List[Tuple[str, str]]:
    """Extract (title, question) pairs from an LM expansion reply."""
    if not raw or not raw.strip():
        return []
    _, visible = split_thinking(raw)
    text = visible.strip() if visible.strip() else raw.strip()
    candidates = [text]
    for m in _FENCE_RE.finditer(text):
        candidates.insert(0, m.group(1).strip())
    s, e = text.find("{"), text.rfind("}")
    if s != -1 and e > s:
        candidates.append(text[s : e + 1])

    for cand in candidates:
        try:
            obj = json.loads(cand)
        except (ValueError, TypeError):
            continue
        items = obj.get("hypotheses") if isinstance(obj, dict) else (obj if isinstance(obj, list) else None)
        if not isinstance(items, list):
            continue
        out: List[Tuple[str, str]] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            title = str(it.get("title") or "").strip()
            question = str(it.get("question") or "").strip()
            if question:
                out.append((title or question[:80], question))
        if out:
            return out
    return []


class MCTSExplorer:
    """Monte Carlo Tree Search planner over a Virtual Data Room."""

    def __init__(
        self,
        *,
        baseline: DealBaselineCard,
        docs_by_id: Dict[str, DocRecord],
        search_fn: SearchFn,
        read_fn: ReadFn,
        lm: LMCallable,
        triage_cards: Sequence[TriageCard] = (),
        config: Optional[MCTSConfig] = None,
        baseline_context: str = "",
        focus_query: Optional[str] = None,
    ) -> None:
        self.baseline = baseline
        self.docs_by_id = docs_by_id
        self.search_fn = search_fn
        self.read_fn = read_fn
        self.lm = lm
        self.triage_cards = list(triage_cards)
        self.config = config or MCTSConfig.from_env()
        self.baseline_context = baseline_context
        self.focus_query = (focus_query or "").strip() or None

        self._next_id = 0
        self.nodes: Dict[str, MCTSNode] = {}
        self.findings: List[FindingRecord] = []
        self._seen_title_tokens: List[Set[str]] = []
        self._seen_questions: Set[str] = set()
        self._folder_cards: Dict[str, List[TriageCard]] = {}

        self.root_id = self._create_node(
            parent_id=None,
            depth=0,
            kind="root",
            label=baseline.deal_name or "VDR Root",
            prior=1.0,
        )

    def _create_node(
        self,
        *,
        parent_id: Optional[str],
        depth: int,
        kind: str,
        label: str,
        folder: Optional[str] = None,
        question: str = "",
        prior: float = 0.5,
    ) -> str:
        nid = f"n{self._next_id}"
        self._next_id += 1
        node = MCTSNode(
            node_id=nid,
            parent_id=parent_id,
            depth=depth,
            kind=kind,
            label=label,
            folder=folder,
            question=question,
            prior=prior,
        )
        self.nodes[nid] = node
        if parent_id is not None and parent_id in self.nodes:
            self.nodes[parent_id].children.append(nid)
        return nid

    def _is_duplicate_title(self, title: str) -> bool:
        toks = _norm_tokens(title)
        if not toks:
            return False
        for prev in self._seen_title_tokens:
            if _jaccard(toks, prev) >= self.config.dedup_jaccard:
                return True
        return False

    def _record_title(self, title: str) -> None:
        toks = _norm_tokens(title)
        if toks:
            self._seen_title_tokens.append(toks)

    def select(self, start_id: Optional[str] = None) -> str:
        """Descend the tree using UCB1 until reaching an unexpanded or unsimulated leaf."""
        cur_id = start_id or self.root_id
        while True:
            node = self.nodes[cur_id]
            if node.kind == "hypothesis" and not node.simulated:
                return cur_id
            if not node.expanded and node.depth < self.config.max_depth:
                return cur_id
            if not node.children:
                return cur_id

            # Prefer unvisited/unsimulated children, otherwise pick highest UCB1
            best_id: Optional[str] = None
            best_score = -float("inf")
            for cid in node.children:
                child = self.nodes[cid]
                # Skip terminal already-simulated leaves at max depth
                if child.simulated and child.depth >= self.config.max_depth and not child.children:
                    continue
                if child.visits == 0:
                    # Tie-break unvisited children by prior descending
                    score = 1e9 + child.prior
                else:
                    score = child.ucb1(max(1, node.visits), c=self.config.exploration_c)
                if score > best_score:
                    best_score = score
                    best_id = cid

            if best_id is None:
                return cur_id
            cur_id = best_id

    def expand(self, node_id: str) -> List[str]:
        """Expand a root, folder, or hypothesis node into child nodes."""
        node = self.nodes[node_id]
        if node.expanded or node.depth >= self.config.max_depth:
            return []
        node.expanded = True
        created: List[str] = []

        if node.kind == "root":
            if self.focus_query and self.focus_query.lower() not in self._seen_questions:
                self._seen_questions.add(self.focus_query.lower())
                created.append(
                    self._create_node(
                        parent_id=node_id,
                        depth=1,
                        kind="hypothesis",
                        label=self.focus_query[:80],
                        folder=None,
                        question=self.focus_query,
                        prior=1.0,
                    )
                )
            buckets = extract_folder_buckets(self.docs_by_id, self.triage_cards)
            for fld, prior, fcards in buckets:
                is_virtual = fld.startswith("domain:")
                clean_label = fld[len("domain:") :] if is_virtual else fld
                self._folder_cards[clean_label] = list(fcards)
                cid = self._create_node(
                    parent_id=node_id,
                    depth=1,
                    kind="folder",
                    label=clean_label,
                    folder=None if (fld == "root" or is_virtual) else fld,
                    prior=prior,
                )
                created.append(cid)
            return created

        if node.kind == "folder":
            created.extend(self._expand_folder_node(node))
            return created

        if node.kind == "hypothesis":
            created.extend(self._expand_hypothesis_node(node))
            return created

        return created

    def _expand_folder_node(self, node: MCTSNode) -> List[str]:
        created: List[str] = []
        fld_key = node.label
        fcards = self._folder_cards.get(fld_key, [])

        # 1. Seed from top triage cards in this folder (highest signal, $0 expansion)
        for card in fcards:
            if len(created) >= self.config.branch_factor:
                break
            detail_parts = [p for p in (card.title, ", ".join(card.numbers[:3]), ", ".join(card.entities[:2])) if p]
            detail = "; ".join(detail_parts) or card.reason or card.risk_category
            q = (
                f"Verify '{detail}' flagged in {card.doc_id} ({card.risk_category}) against "
                f"governing deal documents and related records."
            )
            if q.lower() in self._seen_questions:
                continue
            self._seen_questions.add(q.lower())
            prior = 0.85 if card.classification == "candidate_red_flag" else 0.70
            if card.quote_verified:
                prior = min(1.0, prior + 0.10)
            cid = self._create_node(
                parent_id=node.node_id,
                depth=node.depth + 1,
                kind="hypothesis",
                label=card.title or detail[:80],
                folder=node.folder,
                question=q,
                prior=prior,
            )
            created.append(cid)

        # 2. If fewer than branch_factor children, probe folder via BM25 + optional LM expansion
        if len(created) < self.config.branch_factor:
            query_terms = f"{node.label} discrepancy liability violation breach change of control"
            try:
                hits = self.search_fn(query_terms, k=5, folder=node.folder)
            except TypeError:
                hits = self.search_fn(query_terms, k=5)

            lm_proposals: List[Tuple[str, str]] = []
            if self.config.use_lm_expansion and hits:
                snippet_block = "\n".join(
                    f"- {h['doc_id']} (line {h['start_line']}): {h['snippet'][:220]}"
                    for h in hits[:4]
                )
                messages: List[Message] = [
                    {"role": "system", "content": _EXPAND_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": (
                            f"Folder: {node.label}\n"
                            f"Deal: {self.baseline.deal_name or 'Target'} | "
                            f"EV: {self.baseline.enterprise_value or 'N/A'}\n"
                            f"Top BM25 hits:\n{snippet_block}"
                        ),
                    },
                ]
                try:
                    raw = self.lm(messages)
                    lm_proposals = _parse_lm_hypotheses(raw)
                except BudgetExceeded:
                    raise
                except (OutputTruncated, Exception):
                    lm_proposals = []

            for title, q in lm_proposals:
                if len(created) >= self.config.branch_factor:
                    break
                if q.lower() in self._seen_questions:
                    continue
                self._seen_questions.add(q.lower())
                cid = self._create_node(
                    parent_id=node.node_id,
                    depth=node.depth + 1,
                    kind="hypothesis",
                    label=title[:100],
                    folder=node.folder,
                    question=q,
                    prior=0.65,
                )
                created.append(cid)

            # Deterministic fallback from BM25 hits if LM returned nothing
            for h in hits:
                if len(created) >= self.config.branch_factor:
                    break
                q = (
                    f"Investigate potential red flags or discrepancies in {h['doc_id']} "
                    f"(around line {h['start_line']}) and cross-check against governing deal terms."
                )
                if q.lower() in self._seen_questions:
                    continue
                self._seen_questions.add(q.lower())
                cid = self._create_node(
                    parent_id=node.node_id,
                    depth=node.depth + 1,
                    kind="hypothesis",
                    label=f"Audit {h['doc_id']}",
                    folder=node.folder,
                    question=q,
                    prior=0.50,
                )
                created.append(cid)

        return created

    def _expand_hypothesis_node(self, node: MCTSNode) -> List[str]:
        """Expand a confirmed high-value hypothesis into a deeper cross-folder follow-up."""
        if node.status != "confirmed_red_flag" or not node.finding_title:
            return []
        q = (
            f"Check governing transaction agreements, insurance exclusions, and balance-sheet reserves "
            f"for downstream impact of '{node.finding_title}'."
        )
        if q.lower() in self._seen_questions:
            return []
        self._seen_questions.add(q.lower())
        cid = self._create_node(
            parent_id=node.node_id,
            depth=node.depth + 1,
            kind="hypothesis",
            label=f"Downstream: {node.finding_title[:70]}",
            folder=None,  # cross-folder follow-up
            question=q,
            prior=0.80,
        )
        return [cid]

    def simulate(self, node_id: str) -> Tuple[float, Optional[FindingRecord]]:
        """Execute a bounded cross-document verification rollout for a hypothesis node."""
        node = self.nodes[node_id]
        if node.kind != "hypothesis" or not node.question:
            return 0.0, None
        node.simulated = True

        budget_hit = False

        def _guarded_lm(msgs: List[Message]) -> str:
            nonlocal budget_hit
            try:
                return self.lm(msgs)
            except BudgetExceeded:
                budget_hit = True
                raise

        finding = verify_cross_doc(
            node.question,
            self.search_fn,
            self.read_fn,
            self.docs_by_id,
            _guarded_lm,
            hop_budget=self.config.hop_budget,
            baseline_context=self.baseline_context,
        )
        if budget_hit:
            raise BudgetExceeded("Budget cap reached during MCTS rollout")
        is_dup = bool(finding.title) and self._is_duplicate_title(finding.title)
        reward = score_finding_reward(finding, is_duplicate=is_dup)

        node.error = finding.error
        node.status = "error" if finding.error else ("duplicate" if is_dup else finding.status)
        node.finding_title = finding.title
        node.exposure_usd = finding.exposure_usd

        if not is_dup and finding.status in ("confirmed_red_flag", "cleared_non_issue"):
            self._record_title(finding.title)
            if len(self.findings) < self.config.max_findings:
                self.findings.append(finding)
        return reward, finding

    def backpropagate(self, node_id: str, reward: float) -> None:
        """Propagate rollout reward and visit counts from leaf up to root."""
        cur: Optional[str] = node_id
        while cur is not None and cur in self.nodes:
            n = self.nodes[cur]
            n.visits += 1
            n.total_reward += reward
            cur = n.parent_id

    def run(self) -> MCTSResult:
        """Execute up to `config.rollouts` MCTS iterations under budget guardrails."""
        rollouts_done = 0
        budget_stopped = False

        # Ensure root is expanded into folder nodes before main loop
        self.expand(self.root_id)

        for _ in range(self.config.rollouts):
            if len(self.findings) >= self.config.max_findings:
                break
            try:
                leaf_id = self.select(self.root_id)
                leaf = self.nodes[leaf_id]

                target_id = leaf_id
                if leaf.kind != "hypothesis" or (leaf.simulated and not leaf.expanded):
                    new_children = self.expand(leaf_id)
                    if new_children:
                        target_id = new_children[0]
                    elif leaf.kind != "hypothesis":
                        # Exhausted folder with no new hypotheses -> small negative penalty
                        self.backpropagate(leaf_id, -0.10)
                        rollouts_done += 1
                        continue
                    else:
                        break

                target = self.nodes[target_id]
                if target.kind == "hypothesis" and not target.simulated:
                    reward, _ = self.simulate(target_id)
                    self.backpropagate(target_id, reward)
                    rollouts_done += 1
                else:
                    # Nothing left to simulate on this branch
                    self.backpropagate(target_id, -0.05)
                    rollouts_done += 1
            except BudgetExceeded:
                budget_stopped = True
                break

        return MCTSResult(
            findings=list(self.findings),
            nodes=dict(self.nodes),
            root_id=self.root_id,
            rollouts_completed=rollouts_done,
            budget_stopped=budget_stopped,
        )


def run_mcts_exploration(
    baseline: DealBaselineCard,
    docs_by_id: Dict[str, DocRecord],
    search_fn: SearchFn,
    read_fn: ReadFn,
    lm: LMCallable,
    *,
    triage_cards: Sequence[TriageCard] = (),
    config: Optional[MCTSConfig] = None,
    baseline_context: str = "",
    focus_query: Optional[str] = None,
) -> MCTSResult:
    """Convenience entry point to run MCTS exploration over a VDR."""
    explorer = MCTSExplorer(
        baseline=baseline,
        docs_by_id=docs_by_id,
        search_fn=search_fn,
        read_fn=read_fn,
        lm=lm,
        triage_cards=triage_cards,
        config=config,
        baseline_context=baseline_context,
        focus_query=focus_query,
    )
    return explorer.run()


def export_mcts_tree(result: MCTSResult, output_path: Path) -> Path:
    """Persist an inspectable `mcts_tree.json` artifact for UI visualization."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    return output_path


def make_mcts_tool(
    baseline: DealBaselineCard,
    docs_by_id: Dict[str, DocRecord],
    search_fn: SearchFn,
    read_fn: ReadFn,
    lm: LMCallable,
    *,
    triage_cards: Sequence[TriageCard] = (),
    config: Optional[MCTSConfig] = None,
    baseline_context: str = "",
) -> ToolSpec:
    """Wrap MCTS UCB1 exploration as a standalone read-only `ToolSpec` (`mcts_search`)."""
    base_cfg = config or MCTSConfig.from_env()

    def _fn(
        focus_query: Optional[str] = None,
        rollouts: Optional[int] = None,
        max_depth: Optional[int] = None,
        branch_factor: Optional[int] = None,
        exploration_c: Optional[float] = None,
        hop_budget: Optional[int] = None,
    ) -> Dict[str, Any]:
        run_cfg = MCTSConfig(
            rollouts=rollouts if rollouts is not None else base_cfg.rollouts,
            exploration_c=exploration_c if exploration_c is not None else base_cfg.exploration_c,
            max_depth=max_depth if max_depth is not None else base_cfg.max_depth,
            branch_factor=branch_factor if branch_factor is not None else base_cfg.branch_factor,
            hop_budget=hop_budget if hop_budget is not None else base_cfg.hop_budget,
            max_findings=base_cfg.max_findings,
            dedup_jaccard=base_cfg.dedup_jaccard,
            use_lm_expansion=base_cfg.use_lm_expansion,
        )
        res = run_mcts_exploration(
            baseline,
            docs_by_id,
            search_fn,
            read_fn,
            lm,
            triage_cards=triage_cards,
            config=run_cfg,
            baseline_context=baseline_context,
            focus_query=focus_query,
        )
        return res.to_dict()

    return ToolSpec(
        name="mcts_search",
        description=(
            "Run Monte Carlo Tree Search (UCB1) exploration across VDR folders/domains, "
            "adaptively allocating rollouts to high-reward branches and multi-hop follow-up hypotheses."
        ),
        parameters={
            "type": "object",
            "properties": {
                "focus_query": {
                    "type": "string",
                    "description": "Optional priority cross-document hypothesis to evaluate at Depth 1.",
                },
                "rollouts": {
                    "type": "integer",
                    "description": "Total MCTS rollouts to execute (default 24).",
                },
                "max_depth": {
                    "type": "integer",
                    "description": "Maximum tree depth (default 3).",
                },
                "branch_factor": {
                    "type": "integer",
                    "description": "Maximum child hypotheses expanded per node (default 3).",
                },
                "exploration_c": {
                    "type": "number",
                    "description": "UCB1 exploration constant c (default 1.414).",
                },
                "hop_budget": {
                    "type": "integer",
                    "description": "Maximum search/read hops per rollout verification (default 2).",
                },
            },
        },
        fn=_fn,
        read_only=True,
    )
