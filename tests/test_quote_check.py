"""The quote check and what the trace page needs from a run ($0, deterministic)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from dealroom_harness.agent.memory import FindingsStore
from dealroom_harness.agent.proof import NotProven, check_quotes, file_lines, resolve_file
from dealroom_harness.agent.tools import MemorySession, ToolRegistry, build_dealroom_tools
from dealroom_harness.data import verify_quote_in_text
from dealroom_harness.llm import ScriptedLM
from dealroom_harness.pipelines.deliverable_compiler import verify_findings_register
from dealroom_harness.trajectory import export_unified_trajectory
from dealroom_harness.types import AgentConfig, DocRecord, FindingRecord

DOCS = Path(__file__).resolve().parent.parent / "dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/documents"
CIM, QOE = "confidential-information-memorandum.docx", "qoe-data-request-response.xlsx"
REAL = "the Company reported EBITDA of $18.4 million and Adjusted EBITDA of $22.8 million"


def call(name: str, **args: object) -> str:
    return f"<TOOL_CALL>{json.dumps({'name': name, 'args': args})}</TOOL_CALL>"


def finding(**more: object) -> dict:
    return {"title": "EBITDA gap", "category": "Financial/Valuation", "severity": "High", "summary": "s", **more}


class QuoteCheck(unittest.TestCase):
    def refused(self, file: str, quote: str) -> str:
        with self.assertRaises(NotProven) as ctx:
            check_quotes([{"file": file, "quote": quote}], DOCS)
        return str(ctx.exception)

    def test_real_quote_is_found_with_its_line(self) -> None:
        got = check_quotes([{"file": CIM, "quote": REAL}], DOCS)[0]
        line = file_lines(DOCS / CIM)[int(got["location"].split()[1]) - 1]
        self.assertIn(REAL, line)
        self.assertEqual(got["doc_id"], CIM)

    def test_spaces_case_and_commas_in_numbers_do_not_matter(self) -> None:
        check_quotes([{"file": CIM.upper(), "quote": "THE company   reported\nEBITDA of 18.4 million"}], DOCS)
        check_quotes([{"file": QOE, "quote": "Management Adjusted EBITDA of $23800"}], DOCS)

    def test_a_changed_number_is_refused(self) -> None:
        wrong = REAL.replace("22.8", "23.8")
        self.assertIn("isn't in", self.refused(CIM, wrong))
        self.refused(CIM, REAL.replace("$18.4", "$184"))

    def test_made_up_cut_and_missing_quotes_are_refused(self) -> None:
        self.refused(CIM, "The seller hid a major lawsuit from the buyer")
        self.refused(CIM, "the Company reported ... Adjusted EBITDA of $22.8 million")
        self.assertIn("too short", self.refused(CIM, "EBITDA"))
        for nothing in (None, [], "text"):
            with self.assertRaises(NotProven):
                check_quotes(nothing, DOCS)

    def test_a_quote_in_another_file_is_refused(self) -> None:
        self.refused("executed-loi.docx", REAL)

    def test_excel_cells_must_be_in_one_row(self) -> None:
        got = check_quotes([{"file": QOE, "quote": "Management Adjusted EBITDA | 23800"}], DOCS)[0]
        self.assertIn("23,800", got["quote"])
        self.refused(QOE, "Management Adjusted EBITDA | 23801")

    def test_quote_copied_from_read_doc_with_line_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reg = ToolRegistry(build_dealroom_tools(ScriptedLM([]), AgentConfig(documents_dir=DOCS, workspace=Path(tmp)), FindingsStore(Path(tmp))))
            for f in (CIM, QOE):
                shown = json.loads(reg.execute("read_doc", {"doc_id": f, "start_line": 40, "max_tokens": 200}).content)["text"]
                check_quotes([{"file": f, "quote": shown[:900].rsplit("\n", 1)[0]}], DOCS)

    def test_unknown_file_suggests_real_names(self) -> None:
        with self.assertRaises(FileNotFoundError) as ctx:
            resolve_file("customer-contracts-summary.xlsx", DOCS)
        self.assertIn("customer-contract-summary.xlsx", str(ctx.exception))
        with self.assertRaises(FileNotFoundError):
            resolve_file("../task.json", DOCS)


class PipelineQuotes(unittest.TestCase):
    """The pipelines compare loosely (0.88). That used to accept a quote with another amount in it."""

    TEXT = "Management reported an Adjusted EBITDA of $22.8 million for fiscal year 2024, and rent of $1.5 million."

    def kept(self, quote: str) -> list:
        doc = DocRecord("a.docx", "a.docx", "a", ".docx", "other", False, self.TEXT, [self.TEXT])
        f = FindingRecord("", "T", "confirmed_red_flag", "Financial/Valuation", "High", "s", support_docs=["a.docx"], verified_quotes=[{"doc_id": "a.docx", "quote": quote}])
        reds, _ = verify_findings_register([f], {"a.docx": doc})
        both = (bool(reds[0].verified_quotes), verify_quote_in_text(quote, self.TEXT))
        self.assertEqual(both[0], both[1])
        return reds[0].verified_quotes

    def test_right_quote_and_small_typo_are_kept(self) -> None:
        self.assertTrue(self.kept("Management reported an Adjusted EBITDA of $22.8 million for fiscal year 2024"))
        self.assertTrue(self.kept("Managment reported an Adjusted EBITDA of $22.8 million for fiscal year 2024"))

    def test_another_amount_or_year_is_dropped(self) -> None:
        for wrong in ("Adjusted EBITDA of $23.8 million for fiscal year 2024", "Adjusted EBITDA of $22.8 million for fiscal year 2023", "for fiscal year 2024, and rent of $15 million"):
            with self.subTest(wrong):
                self.assertFalse(self.kept("Management reported an " + wrong if wrong.startswith("Adj") else wrong))


class InTheAgent(unittest.TestCase):
    def run_agent(self, *replies: str, **config: object) -> MemorySession:
        with tempfile.TemporaryDirectory() as tmp:
            s = MemorySession(ScriptedLM(list(replies)), None, AgentConfig(documents_dir=DOCS, memory_dir=Path(tmp) / "m", workspace=Path(tmp), **config))
            s.send("Go")
            return s

    def test_refused_then_corrected(self) -> None:
        s = self.run_agent(
            call("upsert_finding", **finding()),
            call("upsert_finding", **finding(quotes=[{"file": CIM, "quote": "The EBITDA was completely made up"}])),
            call("upsert_finding", **finding(quotes=[{"file": CIM, "quote": REAL}])),
            "Done.",
        )
        self.assertEqual([e["status"] for e in s.transcript if e["event"] == "tool_result"], ["invalid_args", "tool_error", "ok"])
        (f,) = s.findings_store.list_all()
        self.assertEqual((f.support_docs, f.verified_quotes[0]["quote"]), ([CIM], REAL))

    def test_can_be_switched_off(self) -> None:
        s = self.run_agent(call("upsert_finding", **finding()), "Done.", require_quotes=False)
        self.assertEqual(len(s.findings_store.list_all()), 1)

    def test_trace_has_times_and_costs(self) -> None:
        s = self.run_agent(call("list_sheets", workbook=QOE), "Done.")
        with tempfile.TemporaryDirectory() as tmp:
            t = export_unified_trajectory(label="x", transcript=s.transcript, stage_events=[{"stage": "a", "duration_ms": 5, "cost_usd": 0.02, "at": s.transcript[0]["at"]}], base_dir=Path(tmp))
        self.assertTrue(all("start_s" in e for e in t["events"]))
        self.assertEqual((min(e["start_s"] for e in t["events"]), t["cost_usd"]), (0.0, 0.02))


if __name__ == "__main__":
    unittest.main()
