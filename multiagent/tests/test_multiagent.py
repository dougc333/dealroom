"""$0 deterministic unit tests for the standalone `multiagent` package."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from multiagent.agents import canonicalize_findings, run_deal_team
from multiagent.corpus import VDRRepository, verify_quote_exact
from multiagent.llm import ScriptedModel, strip_thinking
from multiagent.single_shot import run_single_shot_audit
from multiagent.types import DealFinding, DealTeamConfig

MULTIAGENT_DIR = Path(__file__).resolve().parent.parent
FORBIDDEN_PREFIXES = ("dealroom_harness", "tools", "review_app", "review-app")


def _write_minimal_xlsx(path: Path, sheet_name: str, rows: list[list[str]]) -> None:
    """Create a valid minimal `.xlsx` ZIP archive using pure stdlib."""
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        "</Types>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    row_xml_parts: list[str] = []
    for r_i, row in enumerate(rows, 1):
        cells: list[str] = []
        for c_i, val in enumerate(row):
            col = chr(ord("A") + c_i)
            try:
                float(val)
                cells.append(f'<c r="{col}{r_i}"><v>{val}</v></c>')
            except ValueError:
                cells.append(f'<c r="{col}{r_i}" t="inlineStr"><is><t>{val}</t></is></c>')
        row_xml_parts.append(f'<row r="{r_i}">{"".join(cells)}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
        "</worksheet>"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


class TestMultiAgentPackage(unittest.TestCase):
    def test_strict_directory_isolation_zero_external_repo_imports(self) -> None:
        py_files = list(MULTIAGENT_DIR.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 6)
        for py_path in py_files:
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        for bad in FORBIDDEN_PREFIXES:
                            self.assertFalse(
                                alias.name == bad or alias.name.startswith(f"{bad}."),
                                f"{py_path.name} imports forbidden module `{alias.name}`",
                            )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    for bad in FORBIDDEN_PREFIXES:
                        self.assertFalse(
                            node.module == bad or node.module.startswith(f"{bad}."),
                            f"{py_path.name} imports from forbidden module `{node.module}`",
                        )

    def test_end_to_end_multiagent_deal_team_with_excel_and_disclosure_tools(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs_dir = root / "documents"
            out_dir = root / "out"

            # 1. Deal Spine & Disclosure Schedules
            ds_path = docs_dir / "2.0 Transaction/2.1 Core/disclosure-schedules.txt"
            ds_path.parent.mkdir(parents=True, exist_ok=True)
            ds_path.write_text(
                "Schedule 3.15(a) — Active Litigation\n"
                "Vistari Studios PLC v. Meridian Pictures, Inc., Case No. 22-CV-08147 seeking $200,000,000.\n",
                encoding="utf-8",
            )

            # 2. Financial Excel Workbook
            xlsx_path = docs_dir / "4.0 Financial/4.5 Reserves/legal-reserve-bridge.xlsx"
            _write_minimal_xlsx(
                xlsx_path,
                "Reserves",
                [
                    ["Matter", "Claim_USD", "Accrued_USD"],
                    ["Vistari Studios", "200000000", "0"],
                    ["Halcyon Participation", "54600000", "0"],
                    ["Total Legal Reserves", "254600000", "0"],
                ],
            )

            # 3. Litigation Pleading
            lit_path = docs_dir / "13.0 Litigation/13.1 Claims/vistari-complaint.txt"
            lit_path.parent.mkdir(parents=True, exist_ok=True)
            lit_path.write_text(
                "Vistari Studios PLC demands $200,000,000 in damages plus $62,500,000 recoupment shortfall.",
                encoding="utf-8",
            )

            lead_lm = ScriptedModel(
                [
                    json.dumps(
                        {
                            "action": "publish_charter",
                            "deal_name": "Project Lighthouse",
                            "buyer": "Halcyon Pictures Holdings",
                            "target": "Meridian Media Group",
                            "structure": "Public-style Merger",
                            "purchase_price_and_ev": "$4.8B EV",
                            "net_debt_definition": "Excludes unaccrued contingent litigation",
                            "working_capital_definition": "Target NWC $1.2B",
                            "transaction_expenses_definition": "Includes retention bonuses",
                            "escrow_cap_and_survival": "No post-closing R&W survival; $0 litigation escrow",
                            "closing_conditions_summary": "Stockholder & regulatory approvals",
                            "priority_watch_items": ["Vistari $200M claim", "Halcyon $54.6M participation"],
                        }
                    )
                ]
            )

            # 3 active workstreams in this synthetic VDR: financial_qoe, litigation_regulatory, corporate_governance
            spec_lm = ScriptedModel(
                [
                    # Workstream 1: financial_qoe -> inspect_excel -> submit_finding -> finish
                    json.dumps(
                        {
                            "action": "inspect_excel",
                            "doc_id": "4.0 Financial/4.5 Reserves/legal-reserve-bridge.xlsx",
                            "sheet": "Reserves",
                        }
                    ),
                    json.dumps(
                        {
                            "action": "submit_finding",
                            "matter_key": "vistari-studios-litigation",
                            "title": "Unreserved $200M Vistari Studios Claim & $54.6M Halcyon Participation",
                            "status": "confirmed_red_flag",
                            "category": "Financial/Valuation",
                            "severity": "Critical",
                            "summary": "Reserve workbook shows $0 accrued against $200M Vistari and $54.6M Halcyon.",
                            "financial_exposure": "$254.6M unaccrued",
                            "exposure_usd": 254600000,
                            "support_docs": [
                                "4.0 Financial/4.5 Reserves/legal-reserve-bridge.xlsx",
                                "99.0 Fake/hallucinated.pdf",
                            ],
                            "quotes": [],
                            "recommended_action": "Deduct in Net Debt or fund dedicated escrow.",
                        }
                    ),
                    json.dumps({"action": "finish_workstream", "summary": "Financial done."}),
                    # Workstream 2: litigation_regulatory -> check_disclosure -> read_document -> submit_finding -> finish
                    json.dumps({"action": "check_disclosure_schedule", "query": "Vistari Studios"}),
                    json.dumps(
                        {
                            "action": "read_document",
                            "doc_id": "13.0 Litigation/13.1 Claims/vistari-complaint.txt",
                            "start_line": 1,
                        }
                    ),
                    json.dumps(
                        {
                            "action": "submit_finding",
                            "matter_key": "vistari-studios-litigation",
                            "title": "Vistari Studios PLC $200M Damages & $62.5M Shortfall",
                            "status": "confirmed_red_flag",
                            "category": "Litigation",
                            "severity": "Critical",
                            "summary": "Disclosed on Schedule 3.15(a) with $200M demand and $62.5M shortfall.",
                            "financial_exposure": "$262.5M combined",
                            "exposure_usd": 262500000,
                            "disclosure_status": "Disclosed on Schedule 3.15(a)",
                            "support_docs": ["13.0 Litigation/13.1 Claims/vistari-complaint.txt"],
                            "quotes": [
                                {
                                    "doc_id": "13.0 Litigation/13.1 Claims/vistari-complaint.txt",
                                    "location": "Line 1",
                                    "quote": "Vistari Studios PLC demands $200,000,000 in damages plus $62,500,000 recoupment shortfall.",
                                }
                            ],
                            "recommended_action": "Special litigation escrow.",
                        }
                    ),
                    json.dumps({"action": "finish_workstream", "summary": "Litigation done."}),
                    # Workstream 3: corporate_governance -> finish
                    json.dumps({"action": "finish_workstream", "summary": "Corporate done."}),
                ]
            )

            partner_lm = ScriptedModel(
                [
                    json.dumps(
                        {
                            "executive_narrative": "The Multi-Agent Deal Team identified critical unescrowed exposure led by Vistari Studios ($262.5M)."
                        }
                    )
                ]
            )

            res = run_deal_team(
                docs_dir,
                out_dir,
                lead_model=lead_lm,
                specialist_model=spec_lm,
                partner_model=partner_lm,
                config=DealTeamConfig(specialist_max_turns=5),
            )

            # Both workstreams' Vistari findings must merge into ONE canonical RF-01 with both docs & 0 hallucinations!
            self.assertEqual(len(res.findings), 1)
            rf = res.findings[0]
            self.assertEqual(rf.issue_id, "RF-01")
            self.assertEqual(rf.exposure_usd, 262_500_000.0)
            self.assertIn("4.0 Financial/4.5 Reserves/legal-reserve-bridge.xlsx", rf.support_docs)
            self.assertIn("13.0 Litigation/13.1 Claims/vistari-complaint.txt", rf.support_docs)
            self.assertNotIn("99.0 Fake/hallucinated.pdf", rf.support_docs)
            self.assertEqual(len(rf.verified_quotes), 1)
            self.assertEqual(len(rf.source_agents), 2)

            report_md = Path(res.report_markdown_path).read_text(encoding="utf-8")
            self.assertIn("Multi-Agent Deal Team Coverage", report_md)
            self.assertIn("RF-01", report_md)
            self.assertTrue(Path(res.trace_json_path).is_file())

    def test_single_shot_audit_scripted_and_grounded(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs_dir = root / "documents"
            out_dir = root / "out_ss"

            # Spine doc
            sp = docs_dir / "2.0 Transaction/2.1 Core/disclosure-schedules.txt"
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(
                "Schedule 4.10 — Material Contracts\n"
                "Acme Distribution Master Agreement includes an MFN clause requiring 15% fee reduction.\n",
                encoding="utf-8",
            )
            # Financial bridge xlsx
            fin = docs_dir / "4.0 Financial/4.3 Adjusted EBITDA and KPIs/consolidated-oibda-bridge.xlsx"
            _write_minimal_xlsx(
                fin,
                "Bridge",
                [
                    ["LineItem", "Reported_USD", "Normalized_USD"],
                    ["Adjusted OIBDA", "50000000", "42000000"],
                    ["Variance", "8000000", "0"],
                ],
            )
            # Commercial agreement
            comm = docs_dir / "6.0 Commercial/6.1 Distribution Agreements/acme-master-distribution-agreement.txt"
            comm.parent.mkdir(parents=True, exist_ok=True)
            comm.write_text(
                "Section 9.2 Most Favored Nation: If Seller grants lower pricing to any peer, "
                "Acme automatically receives a 15% fee reduction retroactive 12 months.",
                encoding="utf-8",
            )

            scripted = ScriptedModel(
                [
                    # Call 1: Deal Spine Charter
                    json.dumps(
                        {
                            "deal_name": "Project Test",
                            "buyer": "Buyer Corp",
                            "target": "Target Inc",
                            "structure": "Merger",
                            "purchase_price_and_ev": "$500M EV",
                            "net_debt_definition": "Standard",
                            "working_capital_definition": "Target $50M",
                            "transaction_expenses_definition": "Standard",
                            "escrow_cap_and_survival": "No survival",
                            "closing_conditions_summary": "Standard",
                            "priority_watch_items": ["OIBDA reconciliation"],
                        }
                    ),
                    # Call 2: target 1
                    json.dumps(
                        {
                            "findings": [
                                {
                                    "matter_key": "oibda-overstatement",
                                    "title": "Reported OIBDA Overstated by $8.0M vs. Normalized",
                                    "status": "confirmed_red_flag",
                                    "category": "Financial/Valuation",
                                    "severity": "Critical",
                                    "summary": "Reported OIBDA is $50M vs. $42M normalized ($8M overstatement).",
                                    "financial_exposure": "$8.0M OIBDA overstatement",
                                    "exposure_usd": 8000000,
                                    "support_docs": [
                                        "4.0 Financial/4.3 Adjusted EBITDA and KPIs/consolidated-oibda-bridge.xlsx",
                                        "99.0 Bogus/missing.xlsx",
                                    ],
                                    "quotes": [],
                                    "recommended_action": "Adjust valuation basis.",
                                }
                            ]
                        }
                    ),
                    # Call 3: target 2
                    json.dumps(
                        {
                            "findings": [
                                {
                                    "matter_key": "acme-mfn-trigger",
                                    "title": "Acme MFN Retroactive 15% Fee Reduction",
                                    "status": "confirmed_red_flag",
                                    "category": "Contractual/Commercial",
                                    "severity": "High",
                                    "summary": "MFN clause triggers 15% retroactive reduction.",
                                    "financial_exposure": "15% rate cut",
                                    "support_docs": [
                                        "6.0 Commercial/6.1 Distribution Agreements/acme-master-distribution-agreement.txt"
                                    ],
                                    "quotes": [
                                        {
                                            "doc_id": "6.0 Commercial/6.1 Distribution Agreements/acme-master-distribution-agreement.txt",
                                            "location": "Section 9.2",
                                            "quote": "Acme automatically receives a 15% fee reduction retroactive 12 months.",
                                        }
                                    ],
                                    "recommended_action": "Obtain MFN waiver pre-closing.",
                                }
                            ]
                        }
                    ),
                    # Call 4: target 3 (duplicate matter_key / clean)
                    json.dumps({"findings": []}),
                ]
            )

            res = run_single_shot_audit(docs_dir, out_dir, model=scripted, max_targets=3)
            self.assertLessEqual(res.stats["solver_calls_made"], 4)
            self.assertEqual(res.stats["mode"], "single-shot")
            self.assertEqual(len(res.findings), 2)
            all_docs = {d for f in res.findings for d in f.support_docs}
            self.assertNotIn("99.0 Bogus/missing.xlsx", all_docs)
            self.assertTrue(any(len(f.verified_quotes) == 1 for f in res.findings))
            self.assertTrue(Path(res.report_markdown_path).is_file())
            self.assertTrue(Path(res.trace_json_path).is_file())

    def test_strip_thinking_and_quote_verification(self) -> None:
        self.assertEqual(strip_thinking("<think>long reasoning</think>\n{\"ok\": true}"), '{"ok": true}')
        self.assertTrue(
            verify_quote_exact(
                "demands $200,000,000 in damages",
                "Vistari Studios PLC   demands $200,000,000 in damages plus interest.",
            )
        )


if __name__ == "__main__":
    unittest.main()
