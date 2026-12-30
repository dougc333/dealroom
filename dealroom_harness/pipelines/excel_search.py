"""Gives Beam Search, MCTS and the other strategies the Excel tools of tools/xlsx_tools.py.

They all look things up with one `search_fn` and share the search / read / conclude loop of cross_doc_qa.py. `RoomSearch`
is that search_fn: it puts the best sheets (search_sheets) behind the text results, and carries `excel`, with which the
loop offers two more actions: SQL on a workbook and a check of its formulas.

Measured on the 370 media-recap questions (is the right passage or sheet among the results?), at equal length:
  8 text results 333, 6 text + 2 sheets 337.  6 text 329, 4 + 2 sheets 333.  4 text 321, 3 + 1 sheet 315.
So sheets take the last two places when there are 6 or more, and are added when there are fewer. Never at the top."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from dealroom_harness.pipelines.cross_doc_qa import _file_label, _file_ref
from tools.file_numbers import of_paths
from dealroom_harness.types import DocRecord, SearchResult

MAX_OBSERVATION = 6000  # characters of a result that go to the model
MAX_COLUMNS = 14

ACTIONS = """

More actions, for Excel workbooks (each uses one hop, like search and read):
4. Run read-only SQL on one workbook. Use it for sums, averages, counts and filters instead of adding up yourself. Search results for sheets show the table name and its columns:
   {"action": "sql", "file": 177, "sql": "SELECT SUM(amount) FROM table_name WHERE ..."}
5. Check a workbook for totals that do not add up, error cells and reconciliation notes:
   {"action": "audit", "file": 177}
Rows from SQL are not verbatim text: for `quotes`, copy from search or read."""


def _clip(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= MAX_OBSERVATION else text[:MAX_OBSERVATION] + "\n...[cut here: ask for less]"


class ExcelTools:
    """The Excel tools, for the workbooks of one room only."""

    def __init__(self, documents_dir: str | Path, docs_by_id: Dict[str, DocRecord]) -> None:
        self.root = Path(documents_dir).resolve()
        self.docs = docs_by_id
        self.files = of_paths(docs_by_id)
        self.tables = lru_cache(maxsize=256)(self._tables)

    def _path(self, doc_id: str) -> str:
        if doc_id not in self.docs or not doc_id.lower().endswith(".xlsx"):
            raise LookupError(f"{doc_id!r} is not a workbook of this data room. Use the file number of an .xlsx file from a search result.")
        return str(self.root / doc_id)

    def _tables(self, doc_id: str) -> Dict[str, Tuple[str, List[str]]]:
        """Sheet name -> (table name, columns) for SQL."""
        from tools.xlsx_tools import list_sheets, query_sql

        path = self._path(doc_id)
        columns = query_sql(path, "SELECT 1")["tables"]
        return {s["name"]: (s["sql_table"], columns.get(s["sql_table"], [])) for s in list_sheets(path)["sheets"]}

    def run(self, action: str, request: Dict[str, Any]) -> Tuple[str, str]:
        """Returns (what the model sees, doc_id it came from). Mistakes come back as text, so the model can correct them."""
        from tools.xlsx_tools import formula_audit, query_sql

        doc_id = ""
        try:
            doc_id = _file_ref(request, self.files)
            path = self._path(doc_id)
            if action == "sql":
                got = query_sql(path, str(request.get("sql") or ""), max_rows=60)
                return f"SQL result from {_file_label(doc_id, self.files)} ({got['row_count']} rows):\n" + _clip(got["rows"]), doc_id
            got = formula_audit(path)
            bad = [s for s in got.get("sheets") or [] if s.get("mismatches") or s.get("excel_errors") or s.get("notes_and_flags")]
            return f"Formula check of {_file_label(doc_id, self.files)}:\n" + (_clip(bad) if bad else "Nothing found: no wrong totals, error cells or notes."), doc_id
        except Exception as exc:
            return _clip(f"{action} error: {type(exc).__name__}: {exc}"), ""

    def search(self, query: str, k: int, folder: Optional[str] = None) -> List[SearchResult]:
        """The best sheets, as search results. The rows shown are lines of the document, so they can be quoted and read on from."""
        from dealroom_harness.pipelines.room_index import _folder_matches
        from tools.xlsx_tools import search_sheets

        out: List[SearchResult] = []
        for h in search_sheets(query, k=k, root=str(self.root), keep=(lambda path: _folder_matches(path, folder)) if folder else None).get("hits") or []:
            doc_id = Path(h["workbook"]).resolve().relative_to(self.root).as_posix()
            doc = self.docs.get(doc_id)
            if doc is None:
                continue
            wanted = [f"[Sheet: {h['sheet']} | R{r['row']}]" for r in h["matching_rows"]]
            found = [(n, line) for mark in wanted for n, line in enumerate(doc.lines, 1) if line.startswith(mark)]
            if not found:
                continue
            table, columns = self.tables(doc_id).get(h["sheet"], ("", []))
            more = f", ... ({len(columns)} columns)" if len(columns) > MAX_COLUMNS else ""
            head = f"Excel sheet '{h['sheet']}', {h['rows']} rows. SQL table: {table} ({', '.join(columns[:MAX_COLUMNS])}{more})\n" if table else ""
            out.append({"doc_id": doc_id, "title": doc.title, "start_line": found[0][0], "snippet": head + "\n".join(line[:400] for _, line in found[:3]), "score": float(h["score"])})
        return out


def _sheet_of(hit: SearchResult) -> Tuple[str, str]:
    text = hit["snippet"]
    return hit["doc_id"], text.split("[Sheet: ", 1)[1].split(" | R", 1)[0] if "[Sheet: " in text else ""


class RoomSearch:
    """`search_fn` for all strategies: text results first, then sheets."""

    def __init__(self, text_search: Callable[..., List[SearchResult]], excel: ExcelTools) -> None:
        self.text_search = text_search
        self.excel = excel

    def __call__(self, query: str, k: int = 8, folder: Optional[str] = None) -> List[SearchResult]:
        text = self.text_search(query, k=k, folder=folder)
        try:
            have = {_sheet_of(h) for h in text[: k - 2] if k >= 6} or {_sheet_of(h) for h in text}
            sheets = [h for h in self.excel.search(query, 4, folder) if _sheet_of(h) not in have][: 2 if k >= 6 else 1]
        except Exception:
            return text  # a problem with a workbook must not stop the search
        return (text[: k - len(sheets)] if k >= 6 else text) + sheets
