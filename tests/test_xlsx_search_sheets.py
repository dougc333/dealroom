"""Unit tests for Strategy 4: tools.xlsx_tools.search_sheets ($0, deterministic)."""

from __future__ import annotations

from pathlib import Path
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from tools import xlsx_tools
from tools.xlsx_tools import search_sheets

RIDGELINE_DOCS = (
    Path(__file__).resolve().parent.parent
    / "dealroom_data"
    / "harvey-labs"
    / "tasks"
    / "corporate-ma"
    / "review-data-room-red-flag-review"
    / "documents"
)


class TestXlsxSearchSheets(unittest.TestCase):
    def test_finds_ebitda_bridge_in_ridgeline_workbooks(self) -> None:
        res = search_sheets("EBITDA Bridge reconciliation", k=5, root=str(RIDGELINE_DOCS))
        hits = res.get("hits") or []
        self.assertGreater(len(hits), 0)
        top_sheets = [h.get("sheet", "") for h in hits]
        self.assertIn("EBITDA Bridge & Adjustments", top_sheets)

    def test_finds_doe_contract_in_customer_summary(self) -> None:
        res = search_sheets("DE-EM-0005523 Department of Energy", k=5, root=str(RIDGELINE_DOCS))
        hits = res.get("hits") or []
        self.assertGreater(len(hits), 0)
        self.assertTrue(
            any("customer-contract-summary.xlsx" in str(h.get("workbook", "")) for h in hits)
        )

    def test_empty_query_returns_empty_hits(self) -> None:
        res = search_sheets("   ", k=5, root=str(RIDGELINE_DOCS))
        self.assertEqual(res["hits"], [])


class TestIndexIsBuiltOnce(unittest.TestCase):
    """It used to read every workbook again for every search: 15 seconds each time with 893 workbooks."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        shutil.copy(RIDGELINE_DOCS / "qoe-data-request-response.xlsx", self.tmp / "a.xlsx")
        for p in (mock.patch.object(xlsx_tools, "_INDEXES", {}), mock.patch.object(xlsx_tools, "parse_workbook", wraps=xlsx_tools.parse_workbook)):
            read = p.start()
            self.addCleanup(p.stop)
        self.read = read

    def search(self, query: str = "EBITDA bridge") -> dict:
        return search_sheets(query, k=5, root=str(self.tmp))

    def test_second_search_reads_no_file_and_finds_the_same(self) -> None:
        first = self.search()
        self.search("capex")
        self.assertEqual(self.search(), first)
        self.assertEqual(self.read.call_count, 1)

    def test_a_caller_cannot_change_the_index(self) -> None:
        self.search()["hits"][0]["headers"].clear()
        self.assertTrue(self.search()["hits"][0]["headers"])

    def test_new_changed_and_removed_workbooks_are_noticed(self) -> None:
        self.search()
        shutil.copy(RIDGELINE_DOCS / "customer-contract-summary.xlsx", self.tmp / "b.xlsx")
        self.assertEqual(self.search("DE-EM-0005523 Department of Energy")["hits"][0]["workbook_name"], "b.xlsx")
        shutil.copy(RIDGELINE_DOCS / "qoe-data-request-response.xlsx", self.tmp / "b.xlsx")
        os.utime(self.tmp / "b.xlsx", (1, 1))
        self.assertIn("b.xlsx", {h["workbook_name"] for h in self.search()["hits"]})
        (self.tmp / "b.xlsx").unlink()
        self.assertEqual({h["workbook_name"] for h in self.search()["hits"]}, {"a.xlsx"})

    def test_many_agents_at_once_build_it_once(self) -> None:
        threads = [threading.Thread(target=self.search) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(self.read.call_count, 1)

    def test_keeps_only_the_last_rooms(self) -> None:
        for n in range(4):
            room = self.tmp / f"room{n}"
            room.mkdir()
            shutil.copy(self.tmp / "a.xlsx", room)
            search_sheets("EBITDA", root=str(room))
        self.assertEqual(len(xlsx_tools._INDEXES), xlsx_tools._MAX_INDEXES)


class TestIndexIsStored(unittest.TestCase):
    """A data room's index is kept in indexes/<room>/sheets.sqlite, so a new process doesn't build it again."""

    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.docs = tmp / "tasks/diligence/small-room/documents"
        self.docs.mkdir(parents=True)
        shutil.copy(RIDGELINE_DOCS / "qoe-data-request-response.xlsx", self.docs / "a.xlsx")
        self.file = tmp / "indexes/diligence__small-room/sheets.sqlite"
        for p in (mock.patch.object(xlsx_tools, "DEFAULT_ROOT", (tmp / "tasks").resolve()), mock.patch.object(xlsx_tools, "INDEXES_DIR", tmp / "indexes"), mock.patch.object(xlsx_tools, "_INDEXES", {}), mock.patch.object(xlsx_tools, "parse_workbook", wraps=xlsx_tools.parse_workbook)):
            self.read = p.start()
            self.addCleanup(p.stop)

    def search(self, new_process: bool = False) -> dict:
        if new_process:
            for con in xlsx_tools._INDEXES.values():
                con.close()
            xlsx_tools._INDEXES.clear()
        return search_sheets("EBITDA bridge", k=5, root=str(self.docs))

    def test_a_new_process_uses_the_stored_index(self) -> None:
        first = self.search()
        self.assertTrue(self.file.is_file())
        self.assertEqual(self.search(new_process=True), first)
        self.assertEqual(self.read.call_count, 1)
        self.assertEqual([p.name for p in self.file.parent.iterdir()], ["sheets.sqlite"])

    def test_it_is_built_again_after_a_change(self) -> None:
        self.search()
        shutil.copy(self.docs / "a.xlsx", self.docs / "b.xlsx")
        self.assertIn("b.xlsx", {h["workbook_name"] for h in self.search(new_process=True)["hits"]})
        self.assertEqual(self.read.call_count, 3)
        self.search(new_process=True)
        self.assertEqual(self.read.call_count, 3)

    def test_a_damaged_index_is_replaced(self) -> None:
        first = self.search()
        self.file.write_bytes(b"not a database")
        self.assertEqual(self.search(new_process=True), first)
        self.search(new_process=True)
        self.assertEqual(self.read.call_count, 2)

    def test_it_works_when_nothing_can_be_stored(self) -> None:
        with mock.patch.object(xlsx_tools.os, "replace", side_effect=PermissionError):
            self.assertTrue(self.search()["hits"])

    def test_other_folders_are_not_stored(self) -> None:
        self.assertIsNone(xlsx_tools._index_path(self.docs / "1.0 Finance"))
        self.assertIsNone(xlsx_tools._index_path(Path("/tmp/documents")))


if __name__ == "__main__":
    unittest.main()
