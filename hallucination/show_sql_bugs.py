"""Shows the silent SQL bugs in tools/xlsx_tools.py, query_sql(). Only reads. No model, no cost.

    cd dealroom
    python3 hallucination/show_sql_bugs.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.xlsx_tools import query_sql  # noqa: E402

BOOK = ROOT / "dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/documents/qoe-data-request-response.xlsx"
T = "ebitda_bridge_adjustments"


def show(title: str, sql: str, max_rows: int = 200) -> None:
    print(f"\n{title}\n  {sql}")
    try:
        got = query_sql(str(BOOK), sql, max_rows=max_rows)
        print(f"  -> row_count {got['row_count']}, rows {got['rows'][:3]}")
    except Exception as e:
        print(f"  -> ERROR {str(e)[:95]}...")


print(f"Workbook: {BOOK.name}, sheet 'EBITDA Bridge & Adjustments', amounts in $000s")
show("RIGHT ANSWER: the five add-backs, rows 6 to 14", f"SELECT SUM(fy2024_ttm_9_30_24) AS total FROM {T} WHERE _row BETWEEN 6 AND 14")
show("GOOD: an invented column gives an error", f"SELECT SUM([Total Add-Backs]) AS total FROM {T}")
show("BUG 1: the same invented column in double quotes gives 0", f'SELECT SUM("Total Add-Backs") AS total FROM {T}')
show("BUG 2: an invented value gives 0 rows and no error", f"SELECT * FROM {T} WHERE adjustment_category = 'Add-Backs'")
show("BUG 3: a real column also adds the total rows and the 18.7%", f"SELECT SUM(fy2024_ttm_9_30_24) AS total FROM {T}")
show("BUG 4: 11 rows exist, but it says row_count 2", f"SELECT _row FROM {T}", max_rows=2)
