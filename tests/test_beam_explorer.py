"""Unit tests for the standalone Diverse Beam Search VDR explorer pipeline ($0, deterministic)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional

from dealroom_harness.llm import BudgetExceeded, ScriptedLM
from dealroom_harness.pipelines.beam_explorer import (
    BeamConfig,
    BeamState,
    export_beam_trace,
    prune_diverse_beams,
    run_beam_exploration,
    score_beam_candidate,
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
                    "title": doc.title,
                    "start_line": 1,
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


class TestBeamExplorer(unittest.TestCase):
    def test_diverse_beam_pruning_prevents_single_folder_collapse(self) -> None:
        # 4 beams in the same Litigation folder with slightly higher scores vs 2 beams in Financial & Insurance
        candidates = [
            BeamState("b0", None, 0, "Litigation A", "q0", folder="13.0 Litigation", risk_category="Litigation", cumulative_score=1.50),
            BeamState("b1", None, 0, "Litigation B", "q1", folder="13.0 Litigation", risk_category="Litigation", cumulative_score=1.48),
            BeamState("b2", None, 0, "Litigation C", "q2", folder="13.0 Litigation", risk_category="Litigation", cumulative_score=1.46),
            BeamState("b3", None, 0, "Financial OIBDA", "q3", folder="4.0 Financial", risk_category="Financial/Valuation", cumulative_score=1.35),
            BeamState("b4", None, 0, "Insurance Exclusion", "q4", folder="14.0 Insurance", risk_category="Insurance", cumulative_score=1.30),
        ]
        pruned = prune_diverse_beams(candidates, beam_width=3, diversity_penalty=0.35)
        folders = [b.folder for b in pruned]
        self.assertEqual(len(pruned), 3)
        self.assertIn("13.0 Litigation", folders)
        self.assertIn("4.0 Financial", folders)
        self.assertIn("14.0 Insurance", folders)

    def test_score_beam_candidate_ranks_material_red_flag_highest(self) -> None:
        rf = FindingRecord(
            issue_id="RF-01",
            title="OIBDA Overstatement",
            status="confirmed_red_flag",
            category="Financial/Valuation",
            severity="Critical",
            summary="Overstated by $303M.",
            exposure_usd=303_000_000.0,
            support_docs=["a.xlsx", "b.docx"],
            verified_quotes=[{"doc_id": "a.xlsx", "location": "R1", "quote": "overstated by $303 million"}],
        )
        cleared = FindingRecord(
            issue_id="CL-01",
            title="Timely Renewal",
            status="cleared_non_issue",
            category="Regulatory",
            severity="Low",
            summary="On time.",
        )
        self.assertGreater(score_beam_candidate(rf), 1.8)
        self.assertGreater(score_beam_candidate(cleared), 0.0)
        self.assertLess(score_beam_candidate(rf, is_duplicate=True), 0.0)

    def test_multi_depth_beam_expansion_and_trace_export(self) -> None:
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
        ]
        # Depth 0 (2 beams -> 2 confirmed red flags), Depth 1 (2 follow-up beams -> 1 new red flag + 1 cleared)
        replies = [
            json.dumps({"action": "search", "query": "OIBDA 303"}),
            json.dumps({
                "action": "conclude",
                "title": "FY2023 Adjusted OIBDA Overstated by $303M",
                "status": "confirmed_red_flag",
                "category": "Financial/Valuation",
                "severity": "Critical",
                "summary": "Overstated by $303M.",
                "exposure_usd": 303000000,
                "support_docs": ["4.0 Financial/qoe-bridge.xlsx"],
                "quotes": [{"doc_id": "4.0 Financial/qoe-bridge.xlsx", "location": "R1", "quote": "overstated by $303 million"}],
            }),
            json.dumps({"action": "search", "query": "Vistari 200"}),
            json.dumps({
                "action": "conclude",
                "title": "Vistari Studios $200M Damages Claim",
                "status": "confirmed_red_flag",
                "category": "Litigation",
                "severity": "Critical",
                "summary": "Unreserved $200M demand.",
                "exposure_usd": 200000000,
                "support_docs": ["13.0 Litigation/vistari-complaint.docx"],
                "quotes": [{"doc_id": "13.0 Litigation/vistari-complaint.docx", "location": "P1", "quote": "demands $200 million"}],
            }),
            # Depth 1 follow-up #1
            json.dumps({"action": "search", "query": "PLL gradual exclusion"}),
            json.dumps({
                "action": "conclude",
                "title": "Uninsured Gradual Contamination Exclusion Under PLL",
                "status": "confirmed_red_flag",
                "category": "Insurance",
                "severity": "High",
                "summary": "Gradual contamination excluded.",
                "support_docs": ["14.0 Insurance/pll-policy.docx"],
            }),
            # Depth 1 follow-up #2
            json.dumps({"action": "search", "query": "reserve check"}),
            json.dumps({
                "action": "conclude",
                "title": "Standard Insurance Renewal Cleared",
                "status": "cleared_non_issue",
                "category": "Insurance",
                "severity": "Low",
                "summary": "No gap.",
                "support_docs": ["14.0 Insurance/pll-policy.docx"],
            }),
        ]
        res = run_beam_exploration(
            DealBaselineCard(deal_name="Project Media"),
            docs,
            _fake_search(docs),
            _fake_read(docs),
            ScriptedLM(replies),
            triage_cards=cards,
            config=BeamConfig(beam_width=2, max_depth=2, branch_factor=1, hop_budget=2),
        )

        self.assertEqual(res.depths_completed, 2)
        self.assertEqual(res.beams_evaluated, 4)
        self.assertFalse(res.budget_stopped)
        self.assertEqual(len(res.findings), 4)

        with tempfile.TemporaryDirectory() as td:
            out = export_beam_trace(res, Path(td) / "beam_trace.json")
            saved = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(saved["depths_completed"], 2)
            self.assertEqual(saved["confirmed_red_flags"], 3)
            self.assertEqual(saved["cleared_non_issues"], 1)

    def test_beam_stops_gracefully_on_budget_exceeded(self) -> None:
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
        res = run_beam_exploration(
            DealBaselineCard(deal_name="Budget Test"),
            docs,
            _fake_search(docs),
            _fake_read(docs),
            lm,
            triage_cards=cards,
            config=BeamConfig(beam_width=2, max_depth=2, branch_factor=1, hop_budget=2),
        )
        self.assertTrue(res.budget_stopped)
        self.assertEqual(res.beams_evaluated, 1)
        self.assertEqual(len(res.findings), 1)


if __name__ == "__main__":
    unittest.main()
