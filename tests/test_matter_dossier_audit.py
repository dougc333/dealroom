"""Unit tests for the 3-phase Matter Dossier Audit pipeline ($0, deterministic)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from typing import Dict, List
import zipfile

from dealroom_harness.llm import BudgetExceeded, ScriptedLM
from dealroom_harness.pipelines.matter_dossier_audit import (
    BreadcrumbLead,
    MatterDossierConfig,
    MatterTicket,
    PHASE0_FILE,
    PHASE1_FILE,
    PHASE2_DIGESTS_FILE,
    PHASE2_MATTERS_FILE,
    PHASE3_DOSSIERS_FILE,
    Phase1Result,
    Phase2Result,
    build_disclosure_schedule_index,
    build_subfolder_structural_digests,
    canonicalize_matter_tickets,
    locate_deal_spine_docs,
    profile_workbook_doc,
    run_matter_dossier_audit,
    run_phase0_deterministic,
    run_phase1_spine_and_breadcrumbs,
    run_phase2_subfolder_audit,
    run_phase3_matter_dossiers,
    section_chunk_document,
    select_breadcrumb_docs,
)
from dealroom_harness.types import DealBaselineCard, DocRecord


def _write_minimal_xlsx_with_mismatch(path: Path) -> None:
    """Create a valid minimal .xlsx zip with a SUM formula whose cached value is WRONG."""
    workbook_xml = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Bridge" sheetId="1" r:id="rId1"/>
  </sheets>
</workbook>"""
    rels_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
    Target="worksheets/sheet1.xml"/>
</Relationships>"""
    sheet_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="inlineStr"><is><t>Item</t></is></c>
      <c r="B1" t="inlineStr"><is><t>Amount</t></is></c>
    </row>
    <row r="2">
      <c r="A2" t="inlineStr"><is><t>Reserve Base</t></is></c>
      <c r="B2"><v>1000000</v></c>
    </row>
    <row r="3">
      <c r="A3" t="inlineStr"><is><t>Unaccrued Vistari Claim</t></is></c>
      <c r="B3"><v>500000</v></c>
    </row>
    <row r="4">
      <c r="A4" t="inlineStr"><is><t>Total Reserve</t></is></c>
      <c r="B4"><f>SUM(B2:B3)</f><v>1000000</v></c>
    </row>
    <row r="5">
      <c r="A5" t="inlineStr"><is><t>Variance</t></is></c>
      <c r="B5" t="e"><f>B4/0</f><v>#DIV/0!</v></c>
    </row>
  </sheetData>
</worksheet>"""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", workbook_xml)
        z.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def _sample_vdr() -> List[DocRecord]:
    return [
        DocRecord(
            doc_id="2.0 Transaction/2.1 Merger Agreement/agreement-and-plan-of-merger-2024.docx",
            rel_path="2.0 Transaction/2.1 Merger Agreement/agreement-and-plan-of-merger-2024.docx",
            title="Merger Agreement",
            ext=".docx",
            doc_type="contract",
            is_anchor=True,
            text=(
                "ARTICLE I DEFINITIONS\n"
                "Section 1.1 Indebtedness includes all borrowed money, litigation settlements, and debt-like items.\n"
                "Section 1.2 Transaction Expenses include advisor fees and change-of-control bonuses.\n"
                "ARTICLE VIII INDEMNIFICATION\n"
                "Section 8.1 General indemnity cap is $25,000,000 with 18-month survival and $2,500,000 basket."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="2.0 Transaction/2.1 Merger Agreement/meridian-disclosure-schedules-2024.docx",
            rel_path="2.0 Transaction/2.1 Merger Agreement/meridian-disclosure-schedules-2024.docx",
            title="Disclosure Schedules",
            ext=".docx",
            doc_type="contract",
            is_anchor=True,
            text=(
                "Schedule 4.15 | Active Litigation and Threatened Claims\n"
                "Vistari Studios LLC claims disputed library rights under Contract VST-2021-0098 seeking $12,000,000.\n"
                "Schedule 4.23 | Tax Matters Cross-Reference\n"
                "No material uncertain tax positions are disclosed except California R&D audit inquiry ($1,400,000)."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="1.0 Corporate/1.2 Board Committee Minutes/special-committee-minutes-july-2024.docx",
            rel_path="1.0 Corporate/1.2 Board Committee Minutes/special-committee-minutes-july-2024.docx",
            title="Special Committee Minutes",
            ext=".docx",
            doc_type="minutes",
            is_anchor=False,
            text=(
                "Special Committee Meeting Minutes - July 2, 2024\n"
                "Management reported Vistari Studios demanded $18,500,000 in library rights settlement."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="2.0 Transaction/2.3 Advisor Materials/vistari-followup.eml",
            rel_path="2.0 Transaction/2.3 Advisor Materials/vistari-followup.eml",
            title="Vistari Email",
            ext=".eml",
            doc_type="email",
            is_anchor=False,
            text=(
                "From: counsel@example.com\nTo: dealteam@example.com\nSubject: Vistari Studios reserve gap\n\n"
                "The current reserve only covers $4,000,000 for Vistari Studios claim VST-2021-0098."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="2.0 Transaction/2.3 Advisor Materials/board-deck-july-2024.pptx",
            rel_path="2.0 Transaction/2.3 Advisor Materials/board-deck-july-2024.pptx",
            title="Board Deck",
            ext=".pptx",
            doc_type="presentation",
            is_anchor=False,
            text=(
                "[Slide 1] Deal Overview\n"
                "[Slide 2] Key Open Items\n"
                "California R&D tax credit study flagged potential disallowance of $1,400,000."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="4.0 Financial/4.5 Working Capital and Reserves/legal-reserve-bridge.xlsx",
            rel_path="4.0 Financial/4.5 Working Capital and Reserves/legal-reserve-bridge.xlsx",
            title="Legal Reserve Bridge",
            ext=".xlsx",
            doc_type="spreadsheet",
            is_anchor=True,
            text=(
                "[Sheet: Summary | R1] Account | Balance | Reserve Note\n"
                "[Sheet: Summary | R2] Vistari Studios reserve | $4,000,000 | Under-accrued vs $18.5M demand\n"
                "[Sheet: Summary | R3] Total Legal Reserve | $4,000,000 | Reconciliation pending\n"
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="6.0 Commercial/6.1 Distribution/carriage-agreement-alpha-2023.docx",
            rel_path="6.0 Commercial/6.1 Distribution/carriage-agreement-alpha-2023.docx",
            title="Carriage Agreement Alpha",
            ext=".docx",
            doc_type="contract",
            is_anchor=False,
            text=(
                "Standard Distribution Boilerplate Clause 1: Confidentiality obligations survive three years.\n"
                "Standard Distribution Boilerplate Clause 2: Governing law is the State of New York.\n"
                "Unique Term: Most favored nation rate reduction triggered at $2,000,000 annual shortfall."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="6.0 Commercial/6.1 Distribution/carriage-agreement-beta-2024.docx",
            rel_path="6.0 Commercial/6.1 Distribution/carriage-agreement-beta-2024.docx",
            title="Carriage Agreement Beta",
            ext=".docx",
            doc_type="contract",
            is_anchor=False,
            text=(
                "Standard Distribution Boilerplate Clause 1: Confidentiality obligations survive three years.\n"
                "Standard Distribution Boilerplate Clause 2: Governing law is the State of New York.\n"
                "Unique Term: Change-of-control consent required prior to closing for Alpha/Beta bundle ($9,000,000)."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="11.0 Tax/11.2 Tax Provision/rd-credit-memo.docx",
            rel_path="11.0 Tax/11.2 Tax Provision/rd-credit-memo.docx",
            title="R&D Credit Memo",
            ext=".docx",
            doc_type="memo",
            is_anchor=False,
            text=(
                "California R&D tax credit exposure estimated at $1,400,000 with zero FIN 48 reserve recorded."
            ),
            lines=[],
        ),
    ]


class TestMatterDossierAudit(unittest.TestCase):
    def test_phase0_spine_locator_disclosure_index_and_breadcrumbs(self) -> None:
        docs = _sample_vdr()
        core = locate_deal_spine_docs(docs)
        core_ids = [d.doc_id for d in core]
        self.assertIn("2.0 Transaction/2.1 Merger Agreement/agreement-and-plan-of-merger-2024.docx", core_ids)
        self.assertIn("2.0 Transaction/2.1 Merger Agreement/meridian-disclosure-schedules-2024.docx", core_ids)

        ds_index = build_disclosure_schedule_index(docs)
        self.assertEqual(len(ds_index), 2)
        self.assertEqual(ds_index[0].schedule_id, "Schedule 4.15")
        self.assertTrue(ds_index[0].is_carveout_or_exception)
        self.assertIn("VST-2021-0098", ds_index[0].contract_or_docket_ids)

        bc = select_breadcrumb_docs(docs)
        bc_ids = {d.doc_id for d in bc}
        self.assertEqual(
            bc_ids,
            {
                "1.0 Corporate/1.2 Board Committee Minutes/special-committee-minutes-july-2024.docx",
                "2.0 Transaction/2.3 Advisor Materials/vistari-followup.eml",
                "2.0 Transaction/2.3 Advisor Materials/board-deck-july-2024.pptx",
            },
        )

        # Verify section chunking respects heading boundaries
        long_text = "\n".join(
            [f"Section {i}.1 Heading\n" + ("Clause text detail. " * 20) for i in range(1, 10)]
        )
        chunks = section_chunk_document(long_text, max_chars=900, max_chunks=6)
        self.assertGreaterEqual(len(chunks), 2)
        self.assertLessEqual(len(chunks), 6)

    def test_phase0_cli_artifact_export(self) -> None:
        docs = _sample_vdr()
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            summary = run_phase0_deterministic(docs, output_dir=out)
            self.assertTrue((out / PHASE0_FILE).is_file())
            self.assertTrue((out / PHASE2_DIGESTS_FILE).is_file())
            self.assertEqual(summary["stats"]["disclosure_schedules_indexed"], 2)
            self.assertEqual(summary["stats"]["breadcrumb_docs_total"], 3)
            self.assertEqual(summary["stats"]["xlsx_workbooks_profiled"], 1)

    def test_phase2_sibling_boilerplate_factoring_and_xlsx_formula_audit(self) -> None:
        docs = _sample_vdr()
        digests = build_subfolder_structural_digests(docs)
        comm = next(d for d in digests if d.subfolder == "6.0 Commercial/6.1 Distribution")
        self.assertEqual(comm.doc_count, 2)
        # Sibling docs share boilerplate lines -> factored out!
        self.assertGreaterEqual(comm.sibling_clusters[0]["shared_boilerplate_lines_removed"], 2)
        self.assertIn("Most favored nation", comm.digest_text)
        self.assertIn("Change-of-control", comm.digest_text)

        # Real .xlsx file formula vs cached display value anomaly detection (stdlib fallback)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            xlsx_path = root / "legal-reserve-bridge.xlsx"
            _write_minimal_xlsx_with_mismatch(xlsx_path)
            doc = DocRecord(
                doc_id="legal-reserve-bridge.xlsx",
                rel_path="legal-reserve-bridge.xlsx",
                title="Bridge",
                ext=".xlsx",
                doc_type="spreadsheet",
                is_anchor=True,
                text="",
                lines=[],
            )
            prof = profile_workbook_doc(doc, documents_dir=root, use_disk_xlsx=True)
            self.assertEqual(prof.formula_count, 2)
            self.assertGreaterEqual(len(prof.formula_anomalies), 2)
            issues = " ".join(str(a.get("issue")) for a in prof.formula_anomalies)
            self.assertIn("computed=1,500,000.00", issues)
            self.assertIn("#DIV/0!", issues)

    def test_canonicalization_collapses_vistari_duplicates_and_preserves_domains(self) -> None:
        vistari_folders = [
            "13.0 Litigation/13.1 Active Litigation",
            "4.0 Financial/4.1 Historical Financials",
            "4.0 Financial/4.5 Working Capital and Reserves",
            "7.0 Content/7.1 Film and TV Rights",
            "14.0 Insurance/14.1 Policies and Claims",
            "1.0 Corporate/1.2 Board Committee Minutes",
        ]
        tickets: List[MatterTicket] = []
        for idx, sf in enumerate(vistari_folders, start=1):
            tickets.append(
                MatterTicket(
                    matter_slug="vistari-studios" if idx <= 4 else f"vistari-claim-{idx}",
                    title=f"Vistari Studios Library Rights ({sf.split('/')[0]})",
                    category="Litigation/Claims",
                    status="candidate_red_flag",
                    entities=["Vistari Studios LLC", "Meridian Media Group, Inc."],
                    contract_or_docket_ids=["VST-2021-0098"] if idx % 2 == 0 else [],
                    primary_docs=[f"{sf}/doc-{idx}.docx"],
                    source_subfolders=[sf],
                    hypothesis=f"Cross-folder signal {idx}",
                    preliminary_exposure_usd=18_500_000.0 if idx == 1 else 4_000_000.0,
                    domain_bucket=sf.split("/")[0],
                )
            )
        # Add unrelated Meridian matters in Tax, Privacy, and Debt to prove no over-merging
        for sf, slug, ent in [
            ("11.0 Tax/11.2 Tax Provision", "ca-rd-credit-audit", "Franchise Tax Board"),
            ("10.0 Privacy/10.2 Security Incidents", "vendor-data-incident", "CloudVault Systems"),
            ("5.0 Debt/5.1 Existing Debt", "term-loan-prepayment", "First Horizon Lenders"),
        ]:
            tickets.append(
                MatterTicket(
                    matter_slug=slug,
                    title=f"{ent} Issue",
                    category="Other",
                    status="candidate_red_flag",
                    entities=[ent, "Meridian Media Group, Inc."],
                    primary_docs=[f"{sf}/doc.docx"],
                    source_subfolders=[sf],
                    hypothesis=f"Separate issue for {ent}",
                    preliminary_exposure_usd=1_000_000.0,
                    domain_bucket=sf.split("/")[0],
                )
            )

        bcs = [
            BreadcrumbLead(
                lead_id="BC-0001",
                matter_slug="vistari-studios",
                domain="Litigation/Claims",
                entities=["Vistari Studios LLC"],
                source_doc_id="2.0 Transaction/2.3 Advisor Materials/vistari-followup.eml",
                summary="Reserve shortfall noted",
                verbatim_quote="The current reserve only covers $4,000,000",
                quote_verified=True,
            )
        ]
        canonical = canonicalize_matter_tickets(tickets, bcs, max_matters=10, min_per_domain=1)
        self.assertEqual(len(canonical), 4)
        vistari = next(m for m in canonical if "vistari" in m.matter_slug)
        # All 6 subfolder docs + 1 breadcrumb email unioned into ONE canonical ticket!
        self.assertEqual(len(vistari.source_subfolders), 6)
        self.assertEqual(len(vistari.primary_docs), 7)
        self.assertIn("BC-0001", vistari.breadcrumb_lead_ids)
        self.assertEqual(vistari.preliminary_exposure_usd, 18_500_000.0)
        # All 3 other domains retained!
        slugs = {m.matter_slug for m in canonical}
        self.assertTrue({"ca-rd-credit-audit", "vendor-data-incident", "term-loan-prepayment"} <= slugs)

    def test_end_to_end_phases_1_2_3_and_hallucination_stripping(self) -> None:
        docs = _sample_vdr()
        cfg = MatterDossierConfig(max_spine_chunks=2, breadcrumb_batch_size=3, max_canonical_matters=10)

        # Phase 1 replies: 2 spine chunks + 1 breadcrumb batch (3 breadcrumb docs)
        spine_reply_1 = json.dumps({
            "indebtedness_net_debt": "Includes borrowed money and litigation settlements.",
            "transaction_expenses": "Includes advisor fees and CoC bonuses.",
            "net_working_capital": "",
            "caps_escrow_survival_rw": "Cap $25M, 18-month survival, $2.5M basket.",
            "closing_conditions": "",
            "key_thresholds": ["$25,000,000 cap", "$2,500,000 basket"],
            "material_definitions": {"Indebtedness": "Borrowed money + debt-like items"},
        })
        spine_reply_2 = json.dumps({
            "indebtedness_net_debt": "",
            "transaction_expenses": "",
            "net_working_capital": "",
            "caps_escrow_survival_rw": "",
            "closing_conditions": "",
            "key_thresholds": [],
            "material_definitions": {},
        })
        bc_reply = json.dumps({
            "leads": [
                {
                    "matter_slug": "vistari-studios",
                    "domain": "Litigation/Claims",
                    "entities": ["Vistari Studios LLC"],
                    "referenced_docs_or_sections": ["VST-2021-0098"],
                    "dollar_figures": ["$18,500,000", "$4,000,000"],
                    "summary": "Vistari demand of $18.5M far exceeds $4M reserve.",
                    "source_doc_id": "2.0 Transaction/2.3 Advisor Materials/vistari-followup.eml",
                    "verbatim_quote": "The current reserve only covers $4,000,000 for Vistari Studios claim VST-2021-0098.",
                },
                {
                    "matter_slug": "ca-rd-tax",
                    "domain": "Tax",
                    "entities": ["Franchise Tax Board"],
                    "referenced_docs_or_sections": ["Schedule 4.23"],
                    "dollar_figures": ["$1,400,000"],
                    "summary": "California R&D disallowance risk.",
                    "source_doc_id": "2.0 Transaction/2.3 Advisor Materials/board-deck-july-2024.pptx",
                    "verbatim_quote": "THIS QUOTE DOES NOT EXIST IN THE SLIDE DECK",
                },
            ]
        })

        # Phase 2 replies: 1 per subfolder (6 subfolders in _sample_vdr)
        sub_replies = [
            json.dumps({"matters": [{"matter_slug": "vistari-studios", "title": "Vistari Studios Claim", "category": "Litigation/Claims", "status": "candidate_red_flag", "entities": ["Vistari Studios LLC"], "contract_or_docket_ids": ["VST-2021-0098"], "primary_docs": ["1.0 Corporate/1.2 Board Committee Minutes/special-committee-minutes-july-2024.docx"], "hypothesis": "$18.5M demand vs $4M reserve", "preliminary_exposure_usd": 14500000}]}),
            json.dumps({"matters": []}),
            json.dumps({"matters": []}),
            json.dumps({"matters": [{"matter_slug": "vistari-studios", "title": "Vistari Legal Reserve Gap", "category": "Financial/Valuation", "status": "candidate_red_flag", "entities": ["Vistari Studios LLC"], "contract_or_docket_ids": ["VST-2021-0098"], "primary_docs": ["4.0 Financial/4.5 Working Capital and Reserves/legal-reserve-bridge.xlsx"], "hypothesis": "$4M reserve under-accrued", "preliminary_exposure_usd": 14500000}]}),
            json.dumps({"matters": []}),
            json.dumps({"matters": [{"matter_slug": "ca-rd-tax", "title": "CA R&D Credit Exposure", "category": "Tax", "status": "candidate_red_flag", "entities": ["California R&D"], "primary_docs": ["11.0 Tax/11.2 Tax Provision/rd-credit-memo.docx"], "hypothesis": "Zero FIN 48 reserve", "preliminary_exposure_usd": 1400000}]}),
        ]

        # Phase 3 replies: 2 canonical matters (vistari-studios + ca-rd-tax)
        p3_vistari = json.dumps({
            "title": "Vistari Studios Unreserved Library Rights Claim",
            "status": "confirmed_red_flag",
            "category": "Litigation/Claims",
            "severity": "Critical",
            "summary": "6-point check: $18.5M demand vs $4M reserve = $14.5M unreserved gap; understated on Schedule 4.15 ($12M).",
            "financial_exposure": "$14.5M net reserve gap ($18.5M demand less $4.0M reserve)",
            "exposure_usd": 14500000,
            "disclosure_status": "understated",
            "reserve_gap": "$14.5M unreserved",
            "agreement_impact": "Deduct as Indebtedness / specific escrow",
            "insurance_check": "No coverage confirmed",
            "support_docs": [
                "1.0 Corporate/1.2 Board Committee Minutes/special-committee-minutes-july-2024.docx",
                "4.0 Financial/4.5 Working Capital and Reserves/legal-reserve-bridge.xlsx",
                "2.0 Transaction/2.3 Advisor Materials/vistari-followup.eml",
                "99.0 Fake/hallucinated-file.docx",
            ],
            "quotes": [
                {
                    "doc_id": "2.0 Transaction/2.3 Advisor Materials/vistari-followup.eml",
                    "location": "Body",
                    "quote": "The current reserve only covers $4,000,000 for Vistari Studios claim VST-2021-0098.",
                },
                {
                    "doc_id": "99.0 Fake/hallucinated-file.docx",
                    "location": "P1",
                    "quote": "Fabricated quote",
                },
            ],
            "recommended_action": "Fund $14.5M special litigation escrow carved out from cap.",
            "open_questions": "Confirm settlement floor.",
        })
        p3_tax = json.dumps({
            "title": "California R&D Credit Disallowance Exposure",
            "status": "confirmed_red_flag",
            "category": "Tax",
            "severity": "High",
            "summary": "$1.4M unreserved California R&D credit exposure.",
            "financial_exposure": "$1.4M unreserved",
            "exposure_usd": 1400000,
            "disclosure_status": "disclosed",
            "reserve_gap": "$1.4M unreserved",
            "agreement_impact": "Pre-closing tax indemnity",
            "insurance_check": "Not applicable",
            "support_docs": ["11.0 Tax/11.2 Tax Provision/rd-credit-memo.docx"],
            "quotes": [],
            "recommended_action": "Include pre-closing tax indemnity.",
            "open_questions": "Confirm audit status.",
        })

        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            lm = ScriptedLM([spine_reply_1, spine_reply_2, bc_reply] + sub_replies + [p3_vistari, p3_tax])
            res = run_matter_dossier_audit(
                DealBaselineCard(),
                docs,
                extract_lm=lm,
                verify_lm=lm,
                config=cfg,
                output_dir=out,
            )

            # All phase JSON artifacts persisted!
            for fname in (PHASE1_FILE, PHASE2_DIGESTS_FILE, PHASE2_MATTERS_FILE, PHASE3_DOSSIERS_FILE):
                self.assertTrue((out / fname).is_file(), f"Missing {fname}")

            # Phase 1 quote verification
            self.assertEqual(len(res.phase1.breadcrumb_leads), 2)
            by_slug = {b.matter_slug: b for b in res.phase1.breadcrumb_leads}
            self.assertTrue(by_slug["vistari-studios"].quote_verified)
            self.assertFalse(by_slug["ca-rd-tax"].quote_verified)

            # Phase 2 canonicalization collapsed 2 Vistari nominations into 1
            self.assertEqual(len(res.phase2.canonical_matters), 2)

            # Phase 3 stripped hallucinated doc_id & quote!
            vistari_f = next(f for f in res.findings if "Vistari" in f.title)
            self.assertNotIn("99.0 Fake/hallucinated-file.docx", vistari_f.support_docs)
            self.assertEqual(len(vistari_f.verified_quotes), 1)
            self.assertEqual(vistari_f.issue_id, "RF-01")

            # Standalone phase reload check (Phase 2 from saved Phase 1 JSON)
            loaded_p1 = Phase1Result.from_dict(json.loads((out / PHASE1_FILE).read_text(encoding="utf-8")))
            loaded_p2 = Phase2Result.from_dict(json.loads((out / PHASE2_MATTERS_FILE).read_text(encoding="utf-8")))
            self.assertEqual(len(loaded_p1.spine.disclosure_schedule_index), 2)
            self.assertEqual(len(loaded_p2.canonical_matters), 2)

    def test_budget_exceeded_handled_gracefully(self) -> None:
        docs = _sample_vdr()
        def _boom(_msgs):
            raise BudgetExceeded("cap reached")

        res = run_matter_dossier_audit(
            DealBaselineCard(),
            docs,
            extract_lm=_boom,
            verify_lm=_boom,
            config=MatterDossierConfig(max_spine_chunks=2),
        )
        self.assertTrue(res.phase1.stopped_on_budget)
        self.assertEqual(res.findings, [])

        # Also test Phase 2 and Phase 3 standalone BudgetExceeded handling
        p1 = Phase1Result(spine=run_phase1_spine_and_breadcrumbs(docs, _boom, config=MatterDossierConfig(max_spine_chunks=1)).spine)
        p2 = run_phase2_subfolder_audit(docs, p1, _boom)
        self.assertTrue(p2.stopped_on_budget)

        p2_with_ticket = Phase2Result(
            canonical_matters=[
                MatterTicket(
                    matter_slug="vistari-studios",
                    title="Vistari",
                    category="Litigation/Claims",
                    primary_docs=["2.0 Transaction/2.3 Advisor Materials/vistari-followup.eml"],
                )
            ]
        )
        p3 = run_phase3_matter_dossiers(docs, p1, p2_with_ticket, _boom)
        self.assertTrue(p3.stopped_on_budget)
        self.assertEqual(p3.findings, [])


if __name__ == "__main__":
    unittest.main()
