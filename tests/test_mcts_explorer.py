"""Unit tests for MCTS VDR evidence explorer and multi-hop verification."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from dealroom_harness.llm import ScriptedLM
from dealroom_harness.pipelines.mcts_explorer import MCTSExplorer, MCTSNode
from dealroom_harness.types import DealBaselineCard, FindingRecord, TriageCard


class TestMCTSExplorer(unittest.TestCase):
    def test_mcts_node_ucb1_and_backprop(self) -> None:
        root = MCTSNode(state_key="ROOT")
        child = MCTSNode(state_key="CHILD", parent=root)
        root.visits = 10
        child.visits = 2
        child.value_sum = 6.0
        self.assertEqual(child.q_value, 3.0)
        self.assertGreater(child.ucb1(), 3.0)

        explorer = MCTSExplorer(
            baseline=DealBaselineCard(company_name="TestCorp"),
            triage_cards=[],
            manifest={"folders": ["1.0 Corporate", "4.0 Financial Reporting"]},
            search_fn=lambda q, k: [],
            read_fn=lambda d, s: {"doc_id": d, "start_line": s, "end_line": s + 10, "total_lines": 100, "text": "sample text"},
            docs_by_id={},
            lm=ScriptedLM([json.dumps({"action": "conclude", "status": "confirmed_red_flag", "exposure_usd": 1000000, "title": "Test Flag"})]),
            max_rollouts=2,
            max_budget_usd=1.0,
        )
        explorer.backpropagate(explorer.root.children[0], 5.0)
        self.assertEqual(explorer.root.children[0].visits, 1)
        self.assertEqual(explorer.root.visits, 1)

    def test_mcts_explorer_rollout_budget_and_persistence(self) -> None:
        lm = ScriptedLM(
            [
                json.dumps({"action": "conclude", "status": "confirmed_red_flag", "exposure_usd": 5000000, "title": "Material Tax Issue", "support_docs": []}),
                json.dumps({"action": "conclude", "status": "cleared_non_issue", "title": "Clean Commercial Item", "support_docs": []}),
            ] * 10
        )
        explorer = MCTSExplorer(
            baseline=DealBaselineCard(company_name="TestCorp", headline_claims=["EBITDA bridge verified"]),
            triage_cards=[
                TriageCard(doc_id="4.0 Financial/qoe.xlsx", classification="candidate_red_flag", risk_category="Financial/Valuation", title="EBITDA adjustment")
            ],
            manifest={"folders": ["4.0 Financial Reporting", "6.0 Commercial"]},
            search_fn=lambda q, k: [{"doc_id": "4.0 Financial/qoe.xlsx", "start_line": 1, "score": 0.9, "snippet": "adjustment"}],
            read_fn=lambda d, s: {"doc_id": d, "start_line": s, "end_line": s + 10, "total_lines": 100, "text": "reconciliation note"},
            docs_by_id={"4.0 Financial/qoe.xlsx": type("Obj", (), {"text": "reconciliation note"})()},
            lm=lm,
            max_rollouts=4,
            max_budget_usd=2.0,
        )
        findings = explorer.run()
        self.assertGreaterEqual(len(findings), 1)
        self.assertLessEqual(explorer.spent_usd, 2.0 + 1e-6)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mcts_tree.json"
            explorer.save_tree(p)
            self.assertTrue(p.is_file())
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(data["max_rollouts"], 4)
            self.assertIn("root", data)


if __name__ == "__main主要的test":
    unittest.main()
