"""Issue #36 (C-045): the memo must come from the buyer's counsel, not the seller's."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from dealroom_harness.data import load_vdr_corpus
from dealroom_harness.llm import ScriptedLM
from dealroom_harness.pipelines.anchor_digest import build_anchor_digest, find_buyer_counsel
from dealroom_harness.pipelines.deliverable_compiler import _memo_header_fields
from dealroom_harness.types import DocRecord

RIDGELINE_DOCS = (
    Path(__file__).resolve().parent.parent
    / "dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/documents"
)

NOTICES = """Notices shall be addressed as follows:
If to the Seller:
Old Mill Holdings, Inc. 1 Mill Road
With a copy to:
Seller Side LLP 2 Court Street
Attn: Sam Seller
If to Parent or Merger Sub:
Acme Buyer, LLC 3 Ocean Avenue
Attention: Chief Executive
with a copy (which shall not constitute notice) to:
Birch, Stone & Lee LLP 4 Main Street
Attention: Bea Birch
If to the Company:
Target Co.
With a copy to:
Company Side LLP
"""


def _doc(text: str) -> DocRecord:
    docs, _ = load_vdr_corpus(RIDGELINE_DOCS)
    loi = next(d for d in docs if d.doc_id == "executed-loi.docx")
    loi.text = text
    return loi


def _reply(counsel: str) -> ScriptedLM:
    return ScriptedLM([json.dumps({"buyer": "Acme Buyer, LLC", "buyer_counsel": counsel})])


class TestBuyerCounsel(unittest.TestCase):
    def test_ridgeline_loi_overrides_seller_counsel(self) -> None:
        docs, _ = load_vdr_corpus(RIDGELINE_DOCS)
        card = build_anchor_digest(docs, {}, _reply("Greylock Merritt LLP"))
        self.assertEqual(card.buyer_counsel, "Thornfield & Associates LLP (Naomi Vance)")
        self.assertIn("Thornfield", dict(_memo_header_fields(card))["FROM:"])

    def test_reads_only_the_buyer_block(self) -> None:
        self.assertEqual(find_buyer_counsel([_doc(NOTICES)]), "Birch, Stone & Lee LLP (Bea Birch)")

    def test_buyer_without_counsel_does_not_borrow_another_partys(self) -> None:
        text = "If to the Buyer:\nAcme Buyer, LLC\nIf to the Company:\nTarget Co.\nWith a copy to:\nCompany Side LLP\n"
        self.assertEqual(find_buyer_counsel([_doc(text)]), "")
        self.assertEqual(build_anchor_digest([_doc(text)], {}, _reply("Model Answer LLP")).buyer_counsel, "Model Answer LLP")

    def test_keeps_fuller_answer_and_counsel_named_in_task(self) -> None:
        full = "Birch, Stone & Lee LLP (Bea Birch / Leo Lee)"
        self.assertEqual(build_anchor_digest([_doc(NOTICES)], {}, _reply(full)).buyer_counsel, full)
        card = build_anchor_digest(
            [_doc(NOTICES)], {}, _reply("Task Named LLP"), task_instructions="You are at Task Named LLP, for the buyer."
        )
        self.assertEqual(card.buyer_counsel, "Task Named LLP")


if __name__ == "__main__":
    unittest.main()
