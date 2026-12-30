"""Unit tests for Strategy 3: tools.xlsx_tools.query_sql ($0, deterministic)."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import unittest
from unittest import mock

from tools.xlsx_tools import _sql_value, query_sql

RIDGELINE_DOCS = (
    Path(__file__).resolve().parent.parent
    / "dealroom_data"
    / "harvey-labs"
    / "tasks"
    / "corporate-ma"
    / "review-data-room-red-flag-review"
    / "documents"
)
QOE_XLSX = RIDGELINE_DOCS / "qoe-data-request-response.xlsx"


class TestAmountsTypedAsText(unittest.TestCase):
    """In 263 of the 893 media-recap workbooks some amounts are text. SQL read "23,800" as 23, without an error."""

    def test_sum_and_comparison_are_right(self) -> None:
        table, year = "ebitda_bridge_adjustments", "fy2024_ttm_9_30_24"
        one = query_sql(str(QOE_XLSX), f"SELECT SUM({year}) AS total FROM {table} WHERE adjustment_category = 'Management Adjusted EBITDA'")
        self.assertEqual(one["rows"], [{"total": 23800}])
        big = query_sql(str(QOE_XLSX), f"SELECT COUNT(*) AS n FROM {table} WHERE typeof({year}) = 'integer' AND {year} > 23000")
        self.assertEqual(big["rows"][0]["n"], 1)

    def test_what_becomes_a_number(self) -> None:
        for text, number in (("23,800", 23800), ("$1,234.50", 1234.5), ("(44,460)", -44460), ("($500)", -500), ("-$1,000", -1000), (" 41,000,000 ", 41000000)):
            self.assertEqual(_sql_value(text), number, text)

    def test_what_stays_text(self) -> None:
        for text in ("00123", "2024", "12%", "$8.4 billion", "1,23", "(5", "Q1 2024", "4.2(a)", "10-K", ""):
            self.assertEqual(_sql_value(text), text)

    def test_a_query_that_never_ends_is_stopped(self) -> None:
        with mock.patch("tools.xlsx_tools.time.monotonic", side_effect=[0.0] + [99.0] * 1000), self.assertRaises(sqlite3.OperationalError):
            query_sql(str(QOE_XLSX), "WITH RECURSIVE a(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM a) SELECT COUNT(*) FROM a")


class TestXlsxQuerySql(unittest.TestCase):
    def test_snake_case_table_query_succeeds(self) -> None:
        res = query_sql(
            str(QOE_XLSX),
            "SELECT * FROM ebitda_bridge_adjustments LIMIT 10",
        )
        self.assertGreater(res["row_count"], 0)
        self.assertIn("ebitda_bridge_adjustments", res["tables"])
        self.assertIn("_row", res["columns"])

    def test_raw_excel_sheet_name_alias_succeeds(self) -> None:
        res = query_sql(
            str(QOE_XLSX),
            "SELECT * FROM [EBITDA Bridge & Adjustments] LIMIT 5",
        )
        self.assertGreater(res["row_count"], 0)
        self.assertLessEqual(res["row_count"], 5)

    def test_blocks_non_readonly_sql_statements(self) -> None:
        for bad_sql in (
            "DROP TABLE ebitda_bridge_adjustments",
            "DELETE FROM ebitda_bridge_adjustments",
            "INSERT INTO ebitda_bridge_adjustments (_row) VALUES (999)",
        ):
            with self.assertRaises(ValueError):
                query_sql(str(QOE_XLSX), bad_sql)

    def test_operational_error_includes_available_tables_hint(self) -> None:
        with self.assertRaises(sqlite3.OperationalError) as ctx:
            query_sql(str(QOE_XLSX), "SELECT * FROM no_such_table_xyz")
        msg = str(ctx.exception)
        self.assertIn("Available tables & columns:", msg)
        self.assertIn("ebitda_bridge_adjustments", msg)


if __name__ == "__main__":
    unittest.main()
