"""Pipeline: Bounded Monte Carlo Tree Search (MCTS) VDR evidence explorer and multi-hop verification."""

from __future__ import annotations

import json
import math
import os
import random
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from dealroom_harness.pipelines.cross_doc_qa import verify_cross_doc
from dealroom_harness.types import (
    DealBaselineCard,
    DocRecord,
    DocWindow,
    FindingRecord,
    LMCallable,
    SearchResult,
    TriageCard,
)


class MCTSNode:
    def __init__(
        self,
        state_key: str,
        parent: Optional[MCTSNode] = None,
        folder: Optional[str] = None,
        action: Optional[str] = None,
        question: Optional[str] = None,
    ) -> None:
        self.state_key = state_key
        self.parent = parent
        self.folder = folder
        self.action = action
        self.question = question
        self.children: List[MCTSNode] = []
        self.visits = 0
        self.value_sum = 0.0
        self.finding: Optional[FindingRecord] = None

    @property
    def q_value(self) -> float:
        if self.visits == 0:
            return 0.0
        return self.value_sum / self.visits

    def ucb1(self, c: float = 1.414) -> float:
        if self.visits == 0:
            return float("inf")
        if not self.parent or self.parent.visits == 0:
            return self.q_value + c * math.sqrt(math.log(max(1, self.visits + 1)) / self.visits)
        return self.q_value + c * math.sqrt(math.log(self.parent.visits) / self.visits)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "state_key": self.state_key,
            "folder": self.folder,
            "action": self.action,
            "question": self.question,
            "visits": self.visits,
            "value_sum": self.value_sum,
            "q_value": self.q_value,
            "finding": self.finding.to_dict() if self.finding and hasattr(self.finding, "to_dict") else (self.finding.__dict__ if self.finding else None),
            "children": [c.to_dict() for c in self.children],
        }


class MCTSExplorer:
    def __init__(
        self,
        baseline: DealBaselineCard,
        triage_cards: List[TriageCard],
        manifest: Dict[str, Any],
        search_fn: Callable[[str, int], List[SearchResult]],
        read_fn: Callable[[str, int], DocWindow],
        docs_by_id: Dict[str, DocRecord],
        lm: LMCallable,
        max_rollouts: int = 40,
        max_budget_usd: float = 10.0,
        c_puct: float = 1.414,
    ) -> None:
        self.baseline = baseline
        self.triage_cards = triage_cards
        self.manifest = manifest
        self.search_fn = search_fn
        self.read_fn = read_fn
        self.docs_by_id = docs_by_id
        self.lm = lm
        self.max_rollouts = max_rollouts
        self.max_budget_usd = max_budget_usd
        self.c_puct = c_puct
        self.spent_usd = 0.0

        folders = manifest.get("folders") or []
        if not folders:
            folders = ["1.0 Corporate", "2.0 Transaction Documents", "4.0 Financial Reporting", "6.0 Commercial", "9.0 Regulatory", "13.0 Litigation", "14.0 Insurance"]
        self.folders = [str(f) for f in folders]

        self.root = MCTSNode(state_key="ROOT", folder="ROOT")
        self._initialize_tree()

    def _initialize_tree(self) -> None:
        for folder in self.folders:
            child = MCTSNode(
                state_key=f"FOLDER:{folder}",
                parent=self.root,
                folder=folder,
                action=f"explore_folder_{folder}",
            )
            self.root.children.append(child)

    def select(self) -> MCTSNode:
        curr = self.root
        while curr.children:
            unvisited = [c for c in curr.children if c.visits == 0]
            if unvisited:
                return random.choice(unvisited)
            curr = max(curr.children, key=lambda n: n.ucb1(self.c_puct))
        return curr

    def expand(self, node: MCTSNode) -> MCTSNode:
        if node.children:
            return random.choice(node.children)

        candidates: List[Tuple[str, str]] = []
        if node == self.root or (node.folder and not node.question):
            target_folder = node.folder if node.folder and node.folder != "ROOT" else random.choice(self.folders)
            folder_cards = [c for c in self.triage_cards if target_folder.lower() in (c.doc_id or "").lower() or target_folder.lower() in (c.risk_category or "").lower()]
            if not folder_cards:
                folder_cards = self.triage_cards[:5]
            for fc in folder_cards[:3]:
                q = f"Investigate {fc.risk_category}: {fc.title or fc.reason} in folder {target_folder}"
                candidates.append((q, target_folder))
            if not candidates:
                candidates.append((f"Examine folder {target_folder} for unrecorded liabilities and material discrepancies.", target_folder))
        else:
            for claim in self.baseline.headline_claims[:3]:
                candidates.append((f"Cross-check baseline claim '{claim}' against folder {node.folder or 'General'}", node.folder or "General"))

        for q, fldr in candidates[:3]:
            child_key = f"{node.state_key}->Q:{q[:40]}"
            if not any(c.state_key == child_key for c in node.children):
                child = MCTSNode(
                    state_key=child_key,
                    parent=node,
                    folder=fldr,
                    action="verify_cross_doc",
                    question=q,
                )
                node.children.append(child)

        if node.children:
            return random.choice(node.children)
        return node

    def simulate(self, node: MCTSNode) -> FindingRecord:
        question = node.question or f"Explore folder {node.folder or 'General'} for material risks."
        baseline_ctx = f"Deal: {self.baseline.company_name}"
        finding = verify_cross_doc(
            question=question,
            search_fn=self.search_fn,
            read_fn=self.read_fn,
            docs_by_id=self.docs_by_id,
            lm=self.lm,
            hop_budget=3,
            issue_id=f"MCTS-{node.state_key[-6:]}",
            baseline_context=baseline_ctx,
        )
        node.finding = finding
        self.spent_usd += 0.05
        return finding

    def backpropagate(self, node: Optional[MCTSNode], reward: float) -> None:
        curr = node
        while curr is not None:
            curr.visits += 1
            curr.value_sum += reward
            curr = curr.parent

    def compute_reward(self, finding: FindingRecord) -> float:
        status = (finding.status or "").lower()
        if status == "confirmed_red_flag":
            exposure = finding.exposure_usd or 0.0
            log_exp = math.log10(exposure) if exposure > 1.0 else 3.0
            doc_count = len(finding.support_docs or [])
            return 5.0 + min(5.0, log_exp) + min(2.0, 0.5 * doc_count)
        elif status == "cleared_non_issue":
            return 2.0
        elif status == "unsubstantiated":
            return 0.2
        return 0.1

    def run(self) -> List[FindingRecord]:
        findings: List[FindingRecord] = []
        for _ in range(self.max_rollouts):
            if self.spent_usd >= self.max_budget_usd:
                break
            leaf = self.select()
            expanded = self.expand(leaf)
            if not expanded.question and expanded.children:
                expanded = self.expand(expanded)
            finding = self.simulate(expanded)
            reward = self.compute_reward(finding)
            self.backpropagate(expanded, reward)
            findings.append(finding)
        return findings

    def save_tree(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tree_data = {
            "root": self.root.to_dict(),
            "spent_usd": self.spent_usd,
            "max_rollouts": self.max_rollouts,
        }
        p.write_text(json.dumps(tree_data, indent=2), encoding="utf-8")
