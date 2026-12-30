"""Project Ridgeline ($0, deterministic) unit tests for the refactored search pipelines & tools.

Tests all three standalone VDR search pipelines and their individual `ToolSpec`
wrappers against the real 13-document Project Ridgeline Virtual Data Room:
  1. `flat_exhaustive` (`dealroom_harness/pipelines/flat_exhaustive.py`)
  2. `beam_search`     (`dealroom_harness/pipelines/beam_explorer.py`)
  3. `mcts`            (`dealroom_harness/pipelines/mcts_explorer.py`)

Uses real BM25 indexing & `read_doc` over Ridgeline's actual `.docx` and `.xlsx`
files with deterministic `ScriptedLM` responses ($0, zero network, zero rubric reads).
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from typing import Dict, List, Optional

from dealroom_harness import adapters
from dealroom_harness.agent.tools import ToolRegistry
from dealroom_harness.data import load_vdr_corpus
from dealroom_harness.llm import ScriptedLM
from dealroom_harness.pipelines.beam_explorer import (
    BeamConfig,
    BeamExplorer,
    export_beam_trace,
    make_beam_search_tool,
    run_beam_exploration,
)
from dealroom_harness.pipelines.flat_exhaustive import (
    FlatExhaustiveConfig,
    export_flat_trace,
    make_flat_exhaustive_tool,
    run_flat_exhaustive,
)
from dealroom_harness.pipelines.mcts_explorer import (
    MCTSConfig,
    export_mcts_tree,
    extract_folder_buckets,
    make_mcts_tool,
    run_mcts_exploration,
)
from dealroom_harness.types import DealBaselineCard, DocRecord, DocWindow, SearchResult, TriageCard
from tools.room_manifest import get_room_manifest

RIDGELINE_DOCS_DIR = (
    Path(__file__).resolve().parent.parent
    / "dealroom_data"
    / "harvey-labs"
    / "tasks"
    / "corporate-ma"
    / "review-data-room-red-flag-review"
    / "documents"
)


class TestRidgelineSearchPipelines(unittest.TestCase):
    """Shared real Ridgeline corpus + BM25 RoomIndex fixture loaded once for fast $0 tests."""

    docs: List[DocRecord] = []
    docs_by_id: Dict[str, DocRecord] = {}
    room_index: object = None
    manifest: dict = {}
    baseline: DealBaselineCard = DealBaselineCard()

    @classmethod
    def setUpClass(cls) -> None:
        cls.docs, _ = load_vdr_corpus(RIDGELINE_DOCS_DIR)
        cls.docs_by_id = {d.doc_id: d for d in cls.docs}
        cls.room_index = adapters.run_build_room_index(cls.docs)
        cls.manifest = get_room_manifest(str(RIDGELINE_DOCS_DIR))
        cls.baseline = DealBaselineCard(
            deal_name="Project Ridgeline",
            buyer="Sycamore Capital Partners, LP",
            target="Ridgeline Environmental Services, Inc.",
            subsidiaries=["Pinnacle Waste Solutions, LLC"],
            structure="100% stock acquisition",
            enterprise_value="$182M-$205M",
            valuation_multiple="8.0x-9.0x Adjusted EBITDA",
            net_debt_definition="Outstanding indebtedness less unrestricted cash",
            holdback_and_survival="10% holdback; 18-month general / 6-year environmental survival",
            headline_claims=[
                "FY2024 Adjusted EBITDA of $22.8M ($18.4M Reported + $4.4M adjustments)",
                "All hazardous waste permits active and compliant across 11 facilities",
            ],
        )

    def _search_fn(self, query: str, k: int = 8, folder: Optional[str] = None) -> List[SearchResult]:
        return adapters.run_search_room(self.room_index, query, k=k, folder=folder)

    def _read_fn(self, doc_id: str, start_line: int = 1) -> DocWindow:
        return adapters.run_read_doc(self.room_index, doc_id, start_line=start_line)

    # ---------- 1. Corpus Sanity ----------

    def test_ridgeline_corpus_has_all_13_real_documents(self) -> None:
        self.assertEqual(len(self.docs), 13)
        expected = {
            "confidential-information-memorandum.docx",
            "executed-loi.docx",
            "qoe-data-request-response.xlsx",
            "customer-contract-summary.xlsx",
            "environmental-permit-schedule.docx",
            "org-chart-equity-structure.docx",
            "phase-ii-esa-executive-summary.docx",
            "insurance-program-summary.docx",
            "litigation-regulatory-summary.docx",
        }
        self.assertTrue(expected.issubset(set(self.docs_by_id.keys())))

    # ---------- 2. Flat Exhaustive Pipeline & Tool on Ridgeline ----------

    def test_flat_exhaustive_pipeline_and_tool_verify_ridgeline_ebitda_and_distractor(self) -> None:
        triage_cards = [
            TriageCard(
                doc_id="qoe-data-request-response.xlsx",
                classification="candidate_red_flag",
                risk_category="Financial/Valuation",
                title="Unreconciled $1.0M Adjusted EBITDA Bridge Discrepancy ($22.8M vs $23.8M)",
                numbers=["$22.8M", "$23.8M", "$5.4M"],
                quote_verified=True,
            ),
            TriageCard(
                doc_id="environmental-permit-schedule.docx",
                classification="cleared_non_issue",
                risk_category="Environmental/Regulatory",
                title="Wyoming Permit WY-HW-2019-033 Timely Renewal",
                quote_verified=True,
            ),
        ]

        # Real BM25 search + read over Ridgeline CIM & QoE Excel, then conclude
        lm = ScriptedLM(
            [
                json.dumps({"action": "search", "query": "Adjusted EBITDA 22.8 23.8 RECONCILIATION NOTE"}),
                json.dumps({"action": "read", "doc_id": "confidential-information-memorandum.docx", "start_line": 1}),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "Unreconciled $1.0M Adjusted EBITDA Discrepancy ($22.8M CIM vs. $23.8M QoE)",
                        "status": "confirmed_red_flag",
                        "category": "Financial/Valuation",
                        "severity": "Critical",
                        "summary": "CIM presents $22.8M Adjusted EBITDA (~$4.4M add-backs) while QoE itemizes $5.4M add-backs ($23.8M total).",
                        "financial_exposure": "$8.0M-$9.0M EV impact at 8.0x-9.0x",
                        "exposure_usd": 8_500_000,
                        "support_docs": [
                            "confidential-information-memorandum.docx",
                            "qoe-data-request-response.xlsx",
                            "nonexistent-hallucinated-file.docx",
                        ],
                        "quotes": [],
                        "recommended_action": "Require line-by-line QofE reconciliation prior to finalizing EV.",
                        "open_questions": "Identify which add-back category causes the $1.0M gap.",
                    }
                ),
            ]
        )

        res = run_flat_exhaustive(
            self.docs,
            self.baseline,
            self.manifest,
            self._search_fn,
            self._read_fn,
            lm,
            triage_cards=triage_cards,
            config=FlatExhaustiveConfig(max_qa_questions=1, hop_budget=3),
            focus_filter="EBITDA",
        )

        self.assertEqual(len(res.questions), 1)
        self.assertEqual(len(res.findings), 1)
        rf = res.findings[0]
        self.assertEqual(rf.status, "confirmed_red_flag")
        self.assertIn("confidential-information-memorandum.docx", rf.support_docs)
        self.assertIn("qoe-data-request-response.xlsx", rf.support_docs)
        self.assertNotIn("nonexistent-hallucinated-file.docx", rf.support_docs)

        with tempfile.TemporaryDirectory() as td:
            trace_file = export_flat_trace(res, Path(td) / "flat_trace.json")
            self.assertTrue(trace_file.is_file())

        # Test individual ToolSpec execution via ToolRegistry
        tool_lm = ScriptedLM(
            [
                json.dumps({"action": "search", "query": "EBITDA bridge 23.8"}),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "Unreconciled $1.0M Adjusted EBITDA Discrepancy",
                        "status": "confirmed_red_flag",
                        "category": "Financial/Valuation",
                        "severity": "Critical",
                        "summary": "Verified $1.0M gap.",
                        "exposure_usd": 8_500_000,
                        "support_docs": ["qoe-data-request-response.xlsx"],
                    }
                ),
            ]
        )
        tool = make_flat_exhaustive_tool(
            self.docs,
            self.baseline,
            self.manifest,
            self._search_fn,
            self._read_fn,
            tool_lm,
            triage_cards=triage_cards,
        )
        reg = ToolRegistry([tool])
        tool_out = reg.execute("flat_exhaustive_search", {"max_qa_questions": 1, "focus_filter": "EBITDA"})
        self.assertEqual(tool_out.status, "ok")
        payload = json.loads(tool_out.content)
        self.assertEqual(payload["confirmed_red_flags"], 1)

    # ---------- 3. Diverse Beam Search Pipeline & Tool on Ridgeline ----------

    def test_beam_search_pipeline_and_tool_diverse_domains_and_multihop_on_ridgeline(self) -> None:
        # Verify zero-triage seeding infers multiple distinct domains on Ridgeline's flat root folder
        explorer = BeamExplorer(
            baseline=DealBaselineCard(deal_name="Project Ridgeline"),
            docs_by_id=self.docs_by_id,
            search_fn=self._search_fn,
            read_fn=self._read_fn,
            lm=ScriptedLM([]),
            config=BeamConfig(beam_width=6, max_depth=2, branch_factor=1),
        )
        seeds = explorer.seed_initial_beams()
        self.assertEqual(len(seeds), 6)
        distinct_categories = {b.risk_category for b in seeds}
        self.assertGreaterEqual(len(distinct_categories), 4)

        # Run 2-depth beam search: Depth 0 discovers Grand Junction Phase II ESA gradual contamination ->
        # Depth 1 expands into PLL Policy FSI-PLL-2024-08873 gradual contamination exclusion!
        beam_lm = ScriptedLM(
            [
                # Depth 0 beam: search Phase II ESA -> conclude
                json.dumps({"action": "search", "query": "Grand Junction 8750 Industrial Parkway Phase II 2019 gradual"}),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "Stale 2019 Grand Junction Phase II ESA ($1.8M-$2.6M) Gradual Releases",
                        "status": "confirmed_red_flag",
                        "category": "Environmental/Regulatory",
                        "severity": "High",
                        "summary": "June 2019 Phase II ESA identifies gradual petroleum and PCE/TCE releases.",
                        "financial_exposure": "$1.83M-$2.67M (2019 dollars, understated)",
                        "exposure_usd": 2_670_000,
                        "support_docs": ["phase-ii-esa-executive-summary.docx"],
                        "quotes": [],
                    }
                ),
                # Depth 1 expanded follow-up beam: cross-check insurance exclusion -> conclude uninsured gap
                json.dumps({"action": "search", "query": "FSI-PLL-2024-08873 Gradual Contamination 8750 Industrial Parkway"}),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "Uninsured Pollution Liability Gap — PLL Gradual Contamination Exclusion at 8750 Industrial Parkway",
                        "status": "confirmed_red_flag",
                        "category": "Insurance",
                        "severity": "Critical",
                        "summary": "PLL Policy FSI-PLL-2024-08873 expressly excludes gradual contamination at 8750 Industrial Parkway.",
                        "financial_exposure": "100% uninsured Grand Junction remediation liability",
                        "exposure_usd": 2_670_000,
                        "support_docs": ["insurance-program-summary.docx"],
                        "quotes": [],
                    }
                ),
            ]
        )

        res = run_beam_exploration(
            self.baseline,
            self.docs_by_id,
            self._search_fn,
            self._read_fn,
            beam_lm,
            config=BeamConfig(beam_width=1, max_depth=2, branch_factor=1, hop_budget=2),
            seed_queries=["Audit Grand Junction Phase II ESA remediation estimate and contamination type."],
        )
        self.assertEqual(res.depths_completed, 2)
        self.assertEqual(res.beams_evaluated, 2)
        self.assertEqual(len(res.findings), 2)
        cited = {d for f in res.findings for d in f.support_docs}
        self.assertIn("phase-ii-esa-executive-summary.docx", cited)
        self.assertIn("insurance-program-summary.docx", cited)

        with tempfile.TemporaryDirectory() as td:
            out = export_beam_trace(res, Path(td) / "beam_trace.json")
            self.assertTrue(out.is_file())

        # Test `beam_search` individual ToolSpec via ToolRegistry (Permit UTH-0441 + Dormant Pinnacle)
        tool_lm = ScriptedLM(
            [
                json.dumps({"action": "search", "query": "UTH-0441 Pinnacle Waste Solutions Salt Lake City"}),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "Untransferred Utah Hazardous Waste Permit UTH-0441 Held by Dormant Pinnacle Subsidiary",
                        "status": "confirmed_red_flag",
                        "category": "Environmental/Regulatory",
                        "severity": "Critical",
                        "summary": "Permit UTH-0441 remains in dormant Pinnacle Waste Solutions, LLC 2.5+ years post-acquisition.",
                        "support_docs": ["environmental-permit-schedule.docx", "org-chart-equity-structure.docx"],
                    }
                ),
            ]
        )
        beam_tool = make_beam_search_tool(
            self.baseline,
            self.docs_by_id,
            self._search_fn,
            self._read_fn,
            tool_lm,
        )
        reg = ToolRegistry([beam_tool])
        tout = reg.execute(
            "beam_search",
            {"seed_query": "Verify Utah permit UTH-0441 transfer status and Pinnacle subsidiary status.", "beam_width": 1, "max_depth": 1},
        )
        self.assertEqual(tout.status, "ok")
        t_data = json.loads(tout.content)
        self.assertEqual(t_data["confirmed_red_flags"], 1)
        self.assertIn("UTH-0441", t_data["findings"][0]["title"])

    # ---------- 4. MCTS Pipeline & Tool on Ridgeline ----------

    def test_mcts_pipeline_and_tool_virtual_domains_and_ucb1_on_ridgeline(self) -> None:
        # Flat 13-doc Ridgeline must partition into multiple virtual domain buckets instead of 1 "root" bucket
        buckets = extract_folder_buckets(self.docs_by_id, [])
        bucket_names = {b[0] for b in buckets}
        self.assertGreaterEqual(len(bucket_names), 6)
        self.assertIn("domain:Financial/QoE", bucket_names)
        self.assertIn("domain:Environmental/Permits", bucket_names)
        self.assertIn("domain:Commercial/Contracts", bucket_names)
        self.assertIn("domain:Litigation/Regulatory", bucket_names)
        self.assertIn("domain:Insurance", bucket_names)

        cards = [
            TriageCard(
                doc_id="customer-contract-summary.xlsx",
                classification="candidate_red_flag",
                risk_category="Contractual/Commercial",
                title="DOE IDIQ DE-EM-0005523 $12.3M Remaining Ceiling & FAR 42.12 Novation Clause",
                numbers=["$24.4M", "$12.3M", "19.2%"],
                quote_verified=True,
            ),
            TriageCard(
                doc_id="litigation-regulatory-summary.docx",
                classification="candidate_red_flag",
                risk_category="Litigation",
                title="CDPHE NOV Docket CDPHE-HW-2024-0093 ($450K vs $1,162,500 Unreserved Penalty)",
                numbers=["$450,000", "$1,162,500"],
                quote_verified=True,
            ),
        ]

        mcts_lm = ScriptedLM(
            [
                # Rollout 1: DOE DE-EM-0005523 + Executed LOI 100% stock purchase
                json.dumps({"action": "search", "query": "DE-EM-0005523 12.3 FAR 42.12 stock purchase"}),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "DOE Customer Concentration (19.2%), $12.3M Ceiling Exhaustion & FAR 42.12 Consent Risk",
                        "status": "confirmed_red_flag",
                        "category": "Contractual/Commercial",
                        "severity": "Critical",
                        "summary": "DOE contract DE-EM-0005523 ($24.4M TTM) has only $12.3M ceiling left and requires CO consent on >50% ownership change.",
                        "exposure_usd": 24_448_000,
                        "support_docs": ["customer-contract-summary.xlsx", "executed-loi.docx"],
                    }
                ),
                # Rollout 2: CDPHE-HW-2024-0093 vs QoE Harper add-back
                json.dumps({"action": "search", "query": "CDPHE-HW-2024-0093 1,162,500 Harper 2023-CV-1847"}),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "Unreserved CDPHE RCRA Penalty ($450K vs. $1.16M) Omitted from Balance Sheet & QoE",
                        "status": "confirmed_red_flag",
                        "category": "Litigation",
                        "severity": "High",
                        "summary": "CDPHE asserts 31 days ($1,162,500 max penalty) with $0 accrued; QoE $1.2M add-back is unrelated Harper civil suit.",
                        "exposure_usd": 1_162_500,
                        "support_docs": ["litigation-regulatory-summary.docx", "qoe-data-request-response.xlsx"],
                    }
                ),
            ]
        )

        res = run_mcts_exploration(
            self.baseline,
            self.docs_by_id,
            self._search_fn,
            self._read_fn,
            mcts_lm,
            triage_cards=cards,
            config=MCTSConfig(rollouts=2, max_depth=2, branch_factor=1, hop_budget=2, use_lm_expansion=False),
        )

        self.assertEqual(res.rollouts_completed, 2)
        self.assertEqual(len(res.findings), 2)
        domain_nodes = [n for n in res.nodes.values() if n.kind == "folder"]
        self.assertGreaterEqual(len(domain_nodes), 6)

        with tempfile.TemporaryDirectory() as td:
            tree_path = export_mcts_tree(res, Path(td) / "mcts_tree.json")
            self.assertTrue(tree_path.is_file())

        # Test `mcts_search` individual ToolSpec + `adapters.make_search_pipeline_tools`
        tool_lm = ScriptedLM(
            [
                json.dumps({"action": "search", "query": "CDPHE-HW-2024-0093 1,162,500"}),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "CDPHE RCRA Enforcement Penalty Disparity ($450K vs $1,162,500)",
                        "status": "confirmed_red_flag",
                        "category": "Litigation",
                        "severity": "High",
                        "summary": "31-day CDPHE statutory max $1,162,500 with $0 accrual.",
                        "exposure_usd": 1_162_500,
                        "support_docs": ["litigation-regulatory-summary.docx"],
                    }
                ),
            ]
        )
        all_search_tools = adapters.make_search_pipeline_tools(
            self.docs,
            self.baseline,
            self.manifest,
            self._search_fn,
            self._read_fn,
            tool_lm,
            triage_cards=cards,
        )
        self.assertEqual(
            [t.name for t in all_search_tools],
            ["flat_exhaustive_search", "beam_search", "mcts_search"],
        )

        reg = ToolRegistry(all_search_tools)
        mout = reg.execute(
            "mcts_search",
            {
                "focus_query": "Verify CDPHE-HW-2024-0093 penalty exposure and balance sheet reserve.",
                "rollouts": 1,
                "max_depth": 2,
            },
        )
        self.assertEqual(mout.status, "ok")
        m_data = json.loads(mout.content)
        self.assertEqual(m_data["confirmed_red_flags"], 1)
        self.assertIn("CDPHE", m_data["findings"][0]["title"])


if __name__ == "__main__":
    unittest.main()
