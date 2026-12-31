"""The error of trace traj-20261222-023358-122556, step by step ($0, deterministic).

1. Compaction cut the conversation from 15,999 to 1,646 tokens, and the real file names were gone.
2. The model invented `2023 Audited Financials.xlsx` and got FileNotFoundError, without the real names.
3. It then reported the invented file as a critical red flag: "the file is missing".
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from dealroom_harness.agent import compaction
from dealroom_harness.agent.compaction import compact_messages
from dealroom_harness.agent.tools import MemorySession
from dealroom_harness.llm import ScriptedLM
from dealroom_harness.tokens import count_message_tokens
from dealroom_harness.types import AgentConfig
from tools.file_numbers import FileNumbers

DOCS = Path(__file__).resolve().parent.parent / "dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/documents"
REAL = sorted(p.name for p in DOCS.iterdir() if p.is_file() and not p.name.startswith("."))
INVENTED = "2023 Audited Financials.xlsx"
BUDGET = 16_000
TASK = "Check the findings.\n\n" + "Background of the deal. " * 1200 + "\n\nDATA ROOM MANIFEST:\n" + "\n".join(f"- {n}" for n in REAL)


def call(name: str, **args: object) -> str:
    return f"<TOOL_CALL>{json.dumps({'name': name, 'args': args})}</TOOL_CALL>"


def names_in(text: str) -> list:
    return [n for n in REAL if n in text]


class Step1Compaction(unittest.TestCase):
    """The same shape as the run: a long task with the manifest, then answers from tools until the limit is passed."""

    def shrink(self, budget: int = BUDGET, earlier: bool = False) -> str:
        system = [{"role": "system", "content": "You are an attorney."}]
        work = [{"role": "assistant", "content": "I look."}, {"role": "user", "content": "Tool read_doc returned: [ok]\n" + "Clause text. " * 6000}]
        # `earlier`: the manifest stands before the current question, so the summary has to carry the names
        msgs = system + ([{"role": "user", "content": TASK}, *work, {"role": "user", "content": "Go on."}] if earlier else [{"role": "user", "content": TASK}, *work])
        self.assertGreater(count_message_tokens(msgs), budget)
        out = compact_messages(msgs, budget, ScriptedLM(["A summary that forgot every file name."]), "Go on." if earlier else TASK)
        self.assertLessEqual(count_message_tokens(out), budget)
        return "\n".join(m["content"] for m in out)

    def test_every_real_name_survives(self) -> None:
        for budget in (BUDGET, 4_000, 1_646):  # 1,646 is what was left in the run
            for earlier in (False, True):
                with self.subTest(budget=budget, earlier=earlier):
                    self.assertEqual(names_in(self.shrink(budget, earlier)), REAL)

    def test_without_the_fix_the_names_are_lost(self) -> None:
        with mock.patch.object(compaction, "_extract_pinned_filenames", return_value=[]):
            for earlier in (False, True):
                with self.subTest(earlier=earlier):
                    self.assertEqual(names_in(self.shrink(1_646, earlier)), [])


class NamesThePatternCannotRead(unittest.TestCase):
    ODD = ["Audited Financials 2019.xlsx", "Lease (final).docx", "R&D - Übersicht, v2.pdf"]

    def test_they_survive_every_compaction(self) -> None:
        files = FileNumbers([f"Finance/{n}" for n in self.ODD] + ["Finance/plain-name.pdf", "Finance/never seen.docx"])
        msgs = [{"role": "system", "content": "You are an attorney."}, {"role": "user", "content": "Files: " + "; ".join(self.ODD) + "; plain-name.pdf"},
                {"role": "assistant", "content": "I look."}, {"role": "user", "content": "Go on."}]
        for _ in range(3):
            msgs = msgs[:-1] + [{"role": "user", "content": "Clause text. " * 6000}, msgs[-1]]
            msgs = compact_messages(msgs, 2_000, ScriptedLM(["A summary that forgot every file name."]), "Go on.", files=files)
            text = "\n".join(m["content"] for m in msgs)
            self.assertEqual([n for n in [*self.ODD, "plain-name.pdf"] if n not in text], [])
            self.assertNotIn("never seen", text)
            self.assertLessEqual(count_message_tokens(msgs), 2_000)


class Agent(unittest.TestCase):
    def run_agent(self, *replies: str) -> MemorySession:
        with tempfile.TemporaryDirectory() as tmp:
            s = MemorySession(ScriptedLM(list(replies)), None, AgentConfig(documents_dir=DOCS, memory_dir=Path(tmp) / "m", workspace=Path(tmp), context_budget=BUDGET))
            s.send(TASK)
            return s

    def results(self, s: MemorySession) -> list:
        return [(e["status"], e["content"]) for e in s.transcript if e["event"] == "tool_result"]


class Step2FileNotFound(Agent):
    def test_the_error_names_real_files(self) -> None:
        for tool, args in (("list_sheets", {"workbook": INVENTED}), ("query_sql", {"workbook": INVENTED, "sql": "select 1"}), ("read_range", {"workbook": INVENTED, "sheet": "x"})):
            with self.subTest(tool):
                ((status, text),) = self.results(self.run_agent(call(tool, **args), "Done."))
                self.assertEqual(status, "tool_error")
                self.assertIn("FileNotFoundError", text)
                self.assertEqual(names_in(text), [n for n in REAL if n.endswith(".xlsx")])

    def test_read_doc_suggests_the_closest_names(self) -> None:
        for wrong, right in (("credit-agreement.docx", "credit-agreement-summary.docx"), ("customer_contracts.xlsx", "customer-contract-summary.xlsx"), ("environmental permits.docx", "environmental-permit-schedule.docx")):
            with self.subTest(wrong):
                ((status, text),) = self.results(self.run_agent(call("read_doc", doc_id=wrong), "Done."))
                self.assertEqual(status, "tool_error")
                self.assertIn(right, text)

    def test_the_model_sees_the_error_and_can_correct_itself(self) -> None:
        s = self.run_agent(call("list_sheets", workbook=INVENTED), call("list_sheets", workbook="qoe-data-request-response.xlsx"), "Done.")
        self.assertEqual([status for status, _ in self.results(s)], ["tool_error", "ok"])
        self.assertIn("qoe-data-request-response.xlsx", s.lm.calls[1][-1]["content"])  # in front of the model on its next turn


class Step3InventedRedFlag(Agent):
    def report(self, file: str, quote: str) -> MemorySession:
        return self.run_agent(call("list_sheets", workbook=INVENTED), call("upsert_finding", title="Missing 2023 Audited Financials", category="Financial/Valuation", severity="Critical", summary=f"The `{INVENTED}` file is missing.", quotes=[{"file": file, "quote": quote}]), "Done.")

    def test_an_invented_file_cannot_become_a_finding(self) -> None:
        s = self.report(INVENTED, "Audited financial statements for fiscal year 2023")
        self.assertIn("Document not found", self.results(s)[-1][1])
        self.assertEqual(s.findings_store.list_all(), [])

    def test_nor_with_an_invented_quote_from_a_real_file(self) -> None:
        s = self.report("confidential-information-memorandum.docx", f"See the workbook {INVENTED} for the audited figures")
        self.assertIn("isn't in", self.results(s)[-1][1])
        self.assertEqual(s.findings_store.list_all(), [])


if __name__ == "__main__":
    unittest.main()
