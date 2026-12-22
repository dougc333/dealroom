"""Unit tests for Issue #36: full small-room window coverage (no silent 48K-char workbook truncation)."""

from __future__ import annotations

import unittest

from dealroom_harness.pipelines.cross_doc_qa import build_verification_questions
from dealroom_harness.pipelines.doc_triage import _split_windows
from dealroom_harness.types import DealBaselineCard, TriageCard


class TestIssue36SmallRoomCoverage(unittest.TestCase):
    def test_split_windows_max_12_covers_71k_char_workbook_tail(self) -> None:
        # Simulate a 71K-char QoE workbook with key facts at 77% and 84%
        prefix = "Row data line.\n" * 3600  # ~54,000 chars
        tail_fact_1 = "\nFleet average age is 8.2 years versus 7-year useful life.\n"
        mid = "More schedule rows.\n" * 250  # ~5,000 chars
        tail_fact_2 = "\nTotal change-of-control severance is $3,775,000.\n"
        text = prefix + tail_fact_1 + mid + tail_fact_2

        windows_old = _split_windows(text, max_windows=6)
        windows_new = _split_windows(text, max_windows=12)

        self.assertNotIn("8.2 years", "\n".join(windows_old))
        self.assertIn("8.2 years", "\n".join(windows_new))
        self.assertIn("$3,775,000", "\n".join(windows_new))

    def test_small_room_guarantees_zero_dollar_hr_regulatory_cards_not_starved(self) -> None:
        fin_cards = [
            TriageCard(
                doc_id=f"fin_{i}.xlsx",
                classification="candidate_red_flag",
                risk_category="Financial/Valuation",
                title=f"Large Financial Exposure Item {i}",
                numbers=["$180 million"],
                quote_verified=True,
            )
            for i in range(10)
        ]
        hr_cards = [
            TriageCard(
                doc_id="employee-benefits-summary.docx",
                classification="candidate_red_flag",
                risk_category="Employment/Labor",
                title="Omitted NLRB union election petition",
                quote_verified=True,
            ),
            TriageCard(
                doc_id="employee-benefits-summary.docx",
                classification="candidate_red_flag",
                risk_category="Employment/Labor",
                title="401(k) safe harbor match suspension ERISA risk",
                quote_verified=True,
            ),
        ]
        qs = build_verification_questions(
            DealBaselineCard(),
            fin_cards + hr_cards,
            {},
            max_questions=20,
        )
        joined = "\n".join(qs)
        self.assertIn("Omitted NLRB union election petition", joined)
        self.assertIn("401(k) safe harbor match suspension ERISA risk", joined)


if __name__ == "__main__":
    unittest.main()
