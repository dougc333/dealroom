"""Unit tests for the standalone MCTS VDR explorer pipeline ($0, deterministic)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional

from dealroom_harness.llm import BudgetExceeded, ScriptedLM
from dealroom_harness.pipelines.mcts_explorer import (
    MCTSConfig,
    MCTSExplorer,
    export_mcts_tree,
    extract_folder_buckets,
    run_mcts_exploration,
    score_finding_reward,
)
from dealroom_harness.types import (
    DealBaselineCard,
    DocRecord,
    DocWindow,
    FindingRecord,
    SearchResult,
    TriageCard,
)


def _make_sample_docs() -> dict:
    return {
        "4.0 Financial/qoe-bridge.xlsx": DocRecord(
            doc_id="4.0 Financial/qoe-bridge.xlsx",
            rel_path="4.0 Financial/qoe-bridge.xlsx",
            title="QoE Bridge",
            ext=".xlsx",
            doc_type="xlsx",
            is_anchor=False,
            text="FY2023 Adjusted OIBDA is overstated by $303 million due to improper add-backs.",
            lines=["FY2023 Adjusted OIBDA is overstated by $303 million due to improper add-backs."],
        ),
        "13.0 Litigation/vistari-complaint.docx": DocRecord(
            doc_id="13.0 Litigation/vistari-complaint.docx",
            rel_path="13.0 Litigation/vistari-complaint.docx",
            title="Vistari Complaint",
            ext=".docx",
            doc_type="docx",
            is_anchor=False,
            text="Vistari Studios demands $200 million in damages with $0 reserve recorded.",
            lines=["Vistari Studios demands $200 million in damages with $0 reserve recorded."],
        ),
        "14.0 Insurance/pll-policy.docx": DocRecord(
            doc_id="14.0 Insurance/pll-policy.docx",
            rel_path="14.0 Insurance/pll-policy.docx",
            title="PLL Policy",
            ext=".docx",
            doc_type="docx",
            is_anchor=False,
            text="Key Exclusion: Gradual contamination at owned facilities is excluded.",
            lines=["Key Exclusion: Gradual contamination at owned facilities is excluded."],
        ),
    }


def _fake_search(docs_by_id: dict):
    def _search(query: str, k: int = 8, folder: Optional[str] = None) -> List[SearchResult]:
        hits: List[SearchResult] = []
        for did, doc in docs_by_id.items():
            if folder and not did.startswith(folder):
                continue
            hits.append(
                {
                    "doc_id": did,
                    "start_line": 1,
                    "end_line": len(doc.lines),
                    "score": 10.0,
                    "snippet": doc.text[:200],
                }
            )
        return hits[:k]

    return _search


def _fake_read(docs_by_id: dict):
    def _read(doc_id: str, start_line: int = 1) -> DocWindow:
        doc = docs_by_id[doc_id]
        return {
            "doc_id": doc_id,
            "start_line": 1,
            "end_line": len(doc.lines),
            "total_lines": len(doc.lines),
            "text": doc.text,
        }

    return _read


class TestMCTSExplorer(unittest.TestCase):
    def test_score_finding_reward_ranks_material_red_flag_above_cleared_and_unsubstantiated(self) -> None:
        rf = FindingRecord(
            issue_id="RF-01",
            title="OIBDA Overstatement",
            status="confirmed_red_flag",
            category="Financial/Valuation",
            severity="Critical",
            summary="OIBDA overstated by $303M.",
            exposure_usd=303_000_000.0,
            support_docs=["a.xlsx", "b.docx"],
            verified_quotes=[{"doc_id": "a.xlsx", "location": "R1", "quote": "overstated by $303 million"}],
        )
        cleared = FindingRecord(
            issue_id="CL-01",
            title="Timely Renewal",
            status="cleared_non_issue",
            category="Environmental/Regulatory",
            severity="Low",
            summary="Renewed on time.",
        )
        unsub = FindingRecord(
            issue_id="RF-00",
            title="Vague Rumor",
            status="unsubstantiated",
            category="Other",
            severity="Low",
            summary="No evidence.",
        )

        r_rf = score_finding_reward(rf)
        r_dup = score_finding_reward(rf, is_duplicate=True)
        r_cl = score_finding_reward(cleared)
        r_un = score_finding_reward(unsub)

        self.assertGreater(r_rf, 1.8)
        self.assertGreater(r_cl, 0.0)
        self.assertLess(r_un, 0.0)
        self.assertLess(r_dup, 0.0)
        self.assertGreater(r_rf, r_cl)

    def test_extract_folder_buckets_prioritizes_high_signal_folders(self) -> None:
        docs = _make_sample_docs()
        cards = [
            TriageCard(
                doc_id="4.0 Financial/qoe-bridge.xlsx",
                classification="candidate_red_flag",
                risk_category="Financial/Valuation",
                title="OIBDA bridge overstatement",
                numbers=["$303 million"],
                quote_verified=True,
            ),
            TriageCard(
                doc_id="13.0 Litigation/vistari-complaint.docx",
                classification="candidate_red_flag",
                risk_category="Litigation",
                title="Vistari $200M damages claim",
                numbers=["$200 million"],
                quote_verified=True,
            ),
        ]
        buckets = extract_folder_buckets(docs, cards)
        folder_names = [b[0] for b in buckets]
        self.assertIn("4.0 Financial", folder_names)
        self.assertIn("13.0 Litigation", folder_names)
        self.assertIn("14.0 Insurance", folder_names)

    def test_mcts_ucb1_exploration_backpropagation_and_deduplication(self) -> None:
        docs = _make_sample_docs()
        cards = [
            TriageCard(
                doc_id="4.0 Financial/qoe-bridge.xlsx",
                classification="candidate_red_flag",
                risk_category="Financial/Valuation",
                title="OIBDA Overstatement",
                numbers=["$303 million"],
                quote_verified=True,
            ),
            TriageCard(
                doc_id="13.0 Litigation/vistari-complaint.docx",
                classification="candidate_red_flag",
                risk_category="Litigation",
                title="Vistari $200M Lawsuit",
                numbers=["$200 million"],
                quote_verified=True,
            ),
            TriageCard(
                doc_id="14.0 Insurance/pll-policy.docx",
                classification="cross_check_needed",
                risk_category="Insurance",
                title="Gradual Contamination Exclusion",
                quote_verified=True,
            ),
        ]

        # Scripted replies: each rollout does 1 search + 1 conclude
        replies = [
            json.dumps({"action": "search", "query": "OIBDA 303 million"}),
            json.dumps({
                "action": "conclude",
                "title": "FY2023 Adjusted OIBDA Overstated by $303M",
                "status": "confirmed_red_flag",
                "category": "Financial/Valuation",
                "severity": "Critical",
                "summary": "OIBDA overstated by $303M.",
                "financial_exposure": "$303,000,000",
                "exposure_usd": 303000000,
                "support_docs": ["4.0 Financial/qoe-bridge.xlsx"],
                "quotes": [{"doc_id": "4.0 Financial/qoe-bridge.xlsx", "location": "R1", "quote": "overstated by $303 million"}],
            }),
            json.dumps({"action": "search", "query": "Vistari 200 million"}),
            json.dumps({
                "action": "conclude",
                "title": "Vistari Studios $200M Damages Claim",
                "status": "confirmed_red_flag",
                "category": "Litigation",
                "severity": "Critical",
                "summary": "Unreserved $200M claim.",
                "financial_exposure": "$200,000,000",
                "exposure_usd": 200000000,
                "support_docs": ["13.0 Litigation/vistari-complaint.docx"],
                "quotes": [{"doc_id": "13.0 Litigation/vistari-complaint.docx", "location": "P1", "quote": "demands $200 million"}],
            }),
            json.dumps({"action": "search", "query": "Gradual contamination exclusion"}),
            json.dumps({
                "action": "conclude",
                "title": "Gradual Contamination Excluded Under PLL Policy",
                "status": "cleared_non_issue",
                "category": "Insurance",
                "severity": "Low",
                "summary": "Verified exclusion.",
                "support_docs": ["14.0 Insurance/pll-policy.docx"],
                "quotes": [],
            }),
        ]
        lm = ScriptedLM(replies)
        res = run_mcts_exploration(
            DealBaselineCard(deal_name="Project Media"),
            docs,
            _fake_search(docs),
            _fake_read(docs),
            lm,
            triage_cards=cards,
            config=MCTSConfig(rollouts=3, max_depth=2, branch_factor=1, hop_budget=2, use_lm_expansion=False),
        )

        self.assertEqual(res.rollouts_completed, 3)
        self.assertFalse(res.budget_stopped)
        # All 3 distinct folders should have been visited via UCB1 exploration
        folder_nodes = [n for n in res.nodes.values() if n.kind == "folder"]
        self.assertEqual(len(folder_nodes), 3)
        self.assertTrue(all(n.visits >= 1 for n in folder_nodes))
        # Root visit count equals total rollouts
        self.assertEqual(res.nodes[res.root_id].visits, 3)
        self.assertGreater(res.nodes[res.root_id].total_reward, 2.0)
        self.assertEqual(len(res.findings), 3)

        # Verify JSON export
        with tempfile.TemporaryDirectory() as td:
            out = export_mcts_tree(res, Path(td) / "mcts_tree.json")
            saved = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(saved["rollouts_completed"], 3)
            self.assertEqual(saved["confirmed_red_flags"], 2)
            self.assertEqual(saved["cleared_non_issues"], 1)

    def test_mcts_stops_gracefully_on_budget_exceeded(self) -> None:
        docs = _make_sample_docs()
        cards = [
            TriageCard(
                doc_id="4.0 Financial/qoe-bridge.xlsx",
                classification="candidate_red_flag",
                risk_category="Financial/Valuation",
                title="OIBDA Overstatement",
                quote_verified=True,
            ),
            TriageCard(
                doc_id="13.0 Litigation/vistari-complaint.docx",
                classification="candidate_red_flag",
                risk_category="Litigation",
                title="Vistari Lawsuit",
                quote_verified=True,
            ),
        ]
        lm = ScriptedLM([
            json.dumps({"action": "search", "query": "OIBDA"}),
            json.dumps({
                "action": "conclude",
                "title": "OIBDA Overstatement",
                "status": "confirmed_red_flag",
                "category": "Financial/Valuation",
                "severity": "Critical",
                "summary": "Confirmed.",
                "support_docs": ["4.0 Financial/qoe-bridge.xlsx"],
            }),
            BudgetExceeded("Budget cap reached"),
        ])
        res = run_mcts_exploration(
            DealBaselineCard(deal_name="Budget Test"),
            docs,
            _fake_search(docs),
            _fake_read(docs),
            lm,
            triage_cards=cards,
            config=MCTSConfig(rollouts=5, max_depth=2, branch_factor=1, hop_budget=2, use_lm_expansion=False),
        )
        self.assertTrue(res.budget_stopped)
        self.assertEqual(res.rollouts_completed, 1)
        self.assertEqual(len(res.findings), 1)


if __name__ == "__main__":
    unittest.main()
