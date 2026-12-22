"""Unit tests for Issue #22: anchor_digest truncation retry and persistent SQLite BM25 index."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional

from dealroom_harness.llm import OutputTruncated
from dealroom_harness.pipelines.anchor_digest import build_anchor_digest
from dealroom_harness.pipelines.room_index import build_or_open_vdr_index
from dealroom_harness.types import DocRecord, Message

RIDGELINE_DOCS = (
    Path(__file__).resolve().parent.parent
    / "dealroom_data"
    / "harvey-labs"
    / "tasks"
    / "corporate-ma"
    / "review-data-room-red-flag-review"
    / "documents"
)


class _TruncatingThenCleanLM:
    """Test double simulating Fireworks deepseek-v4p1-flash truncating on thinking, succeeding on reasoning_effort='none'."""

    def __init__(self, reasoning_effort: Optional[str] = None, calls: Optional[List[Optional[str]]] = None) -> None:
        self.reasoning_effort = reasoning_effort
        self.calls = calls if calls is not None else []

    def with_reasoning_effort(self, reasoning_effort: Optional[str]) -> "_TruncatingThenCleanLM":
        return _TruncatingThenCleanLM(reasoning_effort=reasoning_effort, calls=self.calls)

    def __call__(self, messages: List[Message]) -> str:
        self.calls.append(self.reasoning_effort)
        if self.reasoning_effort != "none":
            raise OutputTruncated(
                "",
                model="accounts/fireworks/models/deepseek-v4p1-flash",
                max_tokens=4096,
                output_tokens=4096,
                reasoning_tokens=4096,
            )
        return json.dumps(
            {
                "deal_name": "Project Lighthouse — Meridian Media",
                "buyer": "Apex Media Holdings",
                "target": "Meridian Media Group",
                "enterprise_value": "$12.5B",
                "headline_claims": [
                    "FY2023 Adjusted OIBDA of $2.6B",
                    "No unaccrued advisory success fees",
                ],
                "raw_summary": "Recovered cleanly on retry with reasoning_effort=none.",
            }
        )


class TestIssue22AnchorAndSqlite(unittest.TestCase):
    def test_anchor_digest_retries_with_reasoning_effort_none_on_truncation(self) -> None:
        doc = DocRecord(
            doc_id="executed-loi.docx",
            rel_path="executed-loi.docx",
            title="Executed LOI",
            ext=".docx",
            doc_type="docx",
            is_anchor=True,
            text="Project Lighthouse: Apex Media Holdings to acquire Meridian Media Group for $12.5B.",
            lines=["Project Lighthouse: Apex Media Holdings to acquire Meridian Media Group for $12.5B."],
        )
        lm = _TruncatingThenCleanLM()
        card = build_anchor_digest([doc], {"file_count": 1}, lm)

        self.assertEqual(lm.calls, [None, "none"])
        self.assertEqual(card.deal_name, "Project Lighthouse — Meridian Media")
        self.assertEqual(card.buyer, "Apex Media Holdings")
        self.assertEqual(len(card.headline_claims), 2)
        self.assertNotIn("no parseable JSON", card.raw_summary)

    def test_sqlite_room_index_load_docs_roundtrip_and_cache_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx_dir = Path(td) / "indexes"
            idx1 = build_or_open_vdr_index(RIDGELINE_DOCS, indexes_dir=idx_dir)
            docs1 = idx1.load_docs()
            self.assertEqual(len(docs1), 13)
            self.assertTrue(all(d.text for d in docs1))
            self.assertTrue(any(d.doc_id == "executed-loi.docx" and d.is_anchor for d in docs1))

            # Second open reuses the persisted SQLite DB
            idx2 = build_or_open_vdr_index(RIDGELINE_DOCS, indexes_dir=idx_dir)
            self.assertEqual(idx1.db_path, idx2.db_path)
            self.assertTrue(idx2.db_path.is_file())
            docs2 = idx2.load_docs()
            self.assertEqual([d.doc_id for d in docs1], [d.doc_id for d in docs2])


if __name__ == "__main__":
    unittest.main()
