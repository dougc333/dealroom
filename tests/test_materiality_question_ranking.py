"""Unit tests for materiality-ranked and category-balanced question selection ($0, deterministic)."""

from __future__ import annotations

import unittest

from dealroom_harness.pipelines.cross_doc_qa import (
    _extract_max_dollar_amount,
    build_verification_questions,
)
from dealroom_harness.types import DealBaselineCard, TriageCard


class TestMaterialityQuestionRanking(unittest.TestCase):
    def test_extract_max_dollar_amount_scales_units(self) -> None:
        self.assertAlmostEqual(_extract_max_dollar_amount("$2.297 billion adjusted OIBDA"), 2_297_000_000.0)
        self.assertAlmostEqual(_extract_max_dollar_amount("Overstated by $303 million"), 303_000_000.0)
        self.assertAlmostEqual(_extract_max_dollar_amount("Success fees of $27.5M vs $450K"), 27_500_000.0)
        self.assertAlmostEqual(_extract_max_dollar_amount("Penalty $1,162,500 maximum"), 1_162_500.0)
        self.assertEqual(_extract_max_dollar_amount("No currency mentioned here"), 0.0)

    def test_high_dollar_cross_check_outranks_boilerplate_red_flags(self) -> None:
        # Simulate a large VDR: 100 zero-dollar boilerplate candidate_red_flag docs alphabetically first,
        # followed by high-materiality cross_check_needed cards (e.g., $303M OIBDA, $27.5M success fees).
        noise = [
            TriageCard(
                doc_id=f"01_admin/doc_{i:03d}.pdf",
                classification="candidate_red_flag",
                risk_category="Financial/Valuation",
                title=f"Minor administrative notice {i}",
                quote_verified=False,
            )
            for i in range(100)
        ]
        material_cards = [
            TriageCard(
                doc_id="05_finance/qoe-oibda-bridge.xlsx",
                classification="cross_check_needed",
                risk_category="Financial/Valuation",
                title="FY2023 Adjusted OIBDA bridge overstatement",
                numbers=["$303 million", "$2.297 billion"],
                entities=["Meridian Media"],
                quote_verified=True,
                reason="OIBDA bridge discrepancy requires trial balance cross-check",
            ),
            TriageCard(
                doc_id="05_finance/advisory-success-fees.docx",
                classification="cross_check_needed",
                risk_category="Financial/Valuation",
                title="Unaccrued contingent advisory success fees",
                numbers=["$27.5M"],
                entities=["Blackthorne", "Ironford"],
                quote_verified=True,
                reason="Contingent success fee add-back omitted from trial balance",
            ),
        ]

        qs = build_verification_questions(
            DealBaselineCard(headline_claims=["FY2023 Adjusted OIBDA of $2.6B"]),
            noise + material_cards,
            {},
            max_questions=10,
        )
        joined = "\n".join(qs)
        self.assertIn("qoe-oibda-bridge.xlsx", joined)
        self.assertIn("advisory-success-fees.docx", joined)
        self.assertIn("FY2023 Adjusted OIBDA of $2.6B", joined)

    def test_category_balancing_prevents_single_category_starvation(self) -> None:
        fin_cards = [
            TriageCard(
                doc_id=f"fin_{i}.xlsx",
                classification="candidate_red_flag",
                risk_category="Financial/Valuation",
                title=f"Financial Variance Item {i}",
                numbers=["$50 million"],
                quote_verified=True,
            )
            for i in range(20)
        ]
        other_cards = [
            TriageCard(
                doc_id="env_permit.docx",
                classification="candidate_red_flag",
                risk_category="Environmental/Regulatory",
                title="Untransferred hazardous waste permit violation",
                numbers=["$2.6 million"],
                quote_verified=True,
            ),
            TriageCard(
                doc_id="tax_audit.docx",
                classification="cross_check_needed",
                risk_category="Tax",
                title="Unreserved state tax nexus deficiency",
                numbers=["$4.5 million"],
                quote_verified=True,
            ),
            TriageCard(
                doc_id="labor_cba.docx",
                classification="candidate_red_flag",
                risk_category="Employment/Labor",
                title="NLRB union election petition and ERISA shortfall",
                numbers=["$1.2 million"],
                quote_verified=True,
            ),
        ]

        qs = build_verification_questions(
            DealBaselineCard(),
            fin_cards + other_cards,
            {},
            max_questions=6,
        )
        joined = "\n".join(qs)
        self.assertIn("env_permit.docx", joined)
        self.assertIn("tax_audit.docx", joined)
        self.assertIn("labor_cba.docx", joined)
        self.assertIn("fin_0.xlsx", joined)


if __name__ == "__main__":
    unittest.main()
