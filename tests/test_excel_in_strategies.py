"""Beam Search, MCTS and the other strategies use the Excel tools ($0, deterministic)."""

from __future__ import annotations

import json
from pathlib import Path
import unittest
from unittest import mock

from dealroom_harness import adapters
from dealroom_harness.data import load_vdr_corpus, verify_quote_in_text
from dealroom_harness.llm import ScriptedLM
from dealroom_harness.pipelines import excel_search
from dealroom_harness.pipelines.beam_explorer import BeamConfig
from dealroom_harness.pipelines.cross_doc_qa import verify_cross_doc
from dealroom_harness.pipelines.excel_search import ExcelTools, RoomSearch
from dealroom_harness.pipelines.mcts_explorer import MCTSConfig
from dealroom_harness.types import DealBaselineCard

DOCS = Path(__file__).resolve().parent.parent / "dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/documents"
QOE = "qoe-data-request-response.xlsx"
SQL = 'SELECT MAX(fy2024_ttm_9_30_24) AS adjusted FROM "EBITDA Bridge & Adjustments" WHERE adjustment_category = \'Management Adjusted EBITDA\''


class Room(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        docs, _ = load_vdr_corpus(DOCS)
        cls.docs = {d.doc_id: d for d in docs}
        cls.index = adapters.run_build_room_index(docs)

    def setUp(self) -> None:
        self.excel = ExcelTools(DOCS, self.docs)
        self.text = lambda q, k=8, folder=None: adapters.run_search_room(self.index, q, k=k, folder=folder)
        self.search = RoomSearch(self.text, self.excel)
        self.read = lambda doc_id, start_line=1: adapters.run_read_doc(self.index, doc_id, start_line=start_line)

    def lm(self, seen: list):
        """A model that runs SQL first, then concludes."""

        def reply(messages: list) -> str:
            seen.append([dict(m) for m in messages])
            if not any("SQL result" in m["content"] for m in messages):
                return json.dumps({"action": "sql", "doc_id": QOE, "sql": SQL})
            return json.dumps({"action": "conclude", "title": f"EBITDA gap {len(seen)}", "status": "confirmed_red_flag", "category": "Financial/Valuation", "severity": "High", "summary": "s", "exposure_usd": 1000000, "support_docs": [QOE], "quotes": []})

        return reply


class Search(Room):
    def test_sheets_come_last_and_the_list_keeps_its_length(self) -> None:
        for k in (6, 8):
            text, both = self.text("EBITDA bridge adjustments", k), self.search("EBITDA bridge adjustments", k)
            self.assertEqual(len(both), len(text))
            self.assertEqual(both[: k - 2], text[: k - 2])
            self.assertTrue(both[-1]["snippet"].startswith("Excel sheet"))

    def test_short_lists_lose_nothing(self) -> None:
        text = self.text("EBITDA bridge adjustments", 3)
        both = self.search("EBITDA bridge adjustments", 3)
        self.assertEqual(both[: len(text)], text)
        self.assertLessEqual(len(both), 4)

    def test_a_sheet_result_can_be_read_quoted_and_queried(self) -> None:
        hit = next(h for h in self.excel.search("EBITDA bridge adjustments", 4) if "EBITDA Bridge" in h["snippet"])
        self.assertIn("SQL table: ebitda_bridge_adjustments (_row, adjustment_category", hit["snippet"])
        row = hit["snippet"].split("\n")[1]
        self.assertIn(row[:200], self.read(hit["doc_id"], hit["start_line"])["text"])
        self.assertTrue(verify_quote_in_text(row[:200], self.docs[QOE].text))

    def test_folder(self) -> None:
        self.assertEqual(self.excel.search("EBITDA bridge", 4, "9.9 Nowhere"), [])

    def test_a_broken_excel_tool_does_not_stop_the_search(self) -> None:
        with mock.patch.object(self.excel, "search", side_effect=OSError("disk")):
            self.assertEqual(self.search("EBITDA", 6), self.text("EBITDA", 6))


class Actions(Room):
    def test_sql_and_audit(self) -> None:
        text, source = self.excel.run("sql", {"doc_id": QOE, "sql": SQL})
        self.assertIn("23800", text)
        self.assertEqual(source, QOE)
        self.assertIn("RECONCILIATION NOTE", self.excel.run("audit", {"doc_id": QOE})[0])

    def test_mistakes_come_back_as_text(self) -> None:
        for request, why in (({"doc_id": QOE, "sql": "DROP TABLE x"}, "read-only"), ({"doc_id": QOE, "sql": "SELECT * FROM nothing"}, "Available tables"), ({"doc_id": "made-up.xlsx", "sql": "SELECT 1"}, "not a workbook"), ({"doc_id": "../task.json", "sql": "SELECT 1"}, "not a workbook"), ({"doc_id": "executed-loi.docx", "sql": "SELECT 1"}, "not a workbook")):
            with self.subTest(why):
                text, source = self.excel.run("sql", request)
                self.assertIn(why, text)
                self.assertEqual(source, "")

    def test_the_loop_runs_sql_and_shows_the_result(self) -> None:
        seen: list = []
        f = verify_cross_doc("Is the EBITDA right?", self.search, self.read, self.docs, self.lm(seen), hop_budget=2)
        self.assertIn('"action": "sql"', seen[0][0]["content"])
        self.assertIn("23800", seen[1][-1]["content"])
        self.assertEqual((f.status, f.support_docs), ("confirmed_red_flag", [QOE]))

    def test_without_excel_nothing_changes(self) -> None:
        lm = ScriptedLM([json.dumps({"action": "sql", "doc_id": QOE, "sql": "SELECT 1"}), json.dumps({"action": "conclude", "status": "unsubstantiated"})])
        verify_cross_doc("q", self.text, self.read, self.docs, lm, hop_budget=1)
        self.assertNotIn('"action": "sql"', lm.calls[0][0]["content"])
        self.assertIn("Unknown action", lm.calls[1][-1]["content"])


class Strategies(Room):
    def ran_sql(self, seen: list) -> bool:
        return any("SQL result" in m["content"] and "23800" in m["content"] for call in seen for m in call)

    def test_beam_search(self) -> None:
        seen: list = []
        r = adapters.run_beam_search(DealBaselineCard(), self.docs, self.search, self.read, self.lm(seen), config=BeamConfig(beam_width=2, max_depth=1, max_workers=1))
        self.assertTrue(self.ran_sql(seen))
        self.assertTrue(r.findings)

    def test_mcts(self) -> None:
        seen: list = []
        r = adapters.run_mcts_search(DealBaselineCard(), self.docs, self.search, self.read, self.lm(seen), config=MCTSConfig(rollouts=2, use_lm_expansion=False))
        self.assertTrue(self.ran_sql(seen))
        self.assertTrue(r.findings)


if __name__ == "__main__":
    unittest.main()
