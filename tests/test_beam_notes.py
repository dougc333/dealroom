"""Beam Search that starts from the notes. Scripted models only."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from dealroom_harness.eval import compare_excel as ce
from dealroom_harness.llm import BudgetExceeded, ScriptedLM
from dealroom_harness.pipelines import beam_notes as bn
from dealroom_harness.types import DealBaselineCard, DocRecord, FindingRecord, TriageCard

TEXT = {
    "a.docx": "Intro\nVistari demands $200 million in damages from Meridian.\nEnd",
    "b.xlsx": "Vistari damages reserve is $5 million",
    "c.docx": "The Burbank stage lease ends in 2031",
    "d.docx": "Burbank stage rent is $40,000",
}


def doc(name: str) -> DocRecord:
    return DocRecord(doc_id=name, rel_path=name, title=name, doc_type="other", ext=Path(name).suffix, is_anchor=False, lines=TEXT[name].split("\n"), text=TEXT[name])


def note(name: str, title: str, quote: str, kind: str = "cross_check_needed") -> TriageCard:
    return TriageCard(doc_id=name, classification=kind, risk_category="Litigation", title=title, verbatim_quote=quote, quote_verified=True, reason="Why.")


DOCS = {n: doc(n) for n in TEXT}
NOTES = [
    note("a.docx", "Vistari damages demand", "Vistari demands $200 million in damages", "candidate_red_flag"),
    note("b.xlsx", "Vistari damages reserve", "Vistari damages reserve is $5 million"),
    note("c.docx", "Burbank stage lease", "The Burbank stage lease ends in 2031"),
    note("d.docx", "Burbank stage lease rent", "Burbank stage rent is $40,000"),
]


def conclude(title: str, docs: list, quotes: list, status: str = "confirmed_red_flag") -> str:
    return json.dumps({"action": "conclude", "title": title, "status": status, "category": "Litigation", "severity": "High", "summary": "The reserve is $195 million short.", "support_docs": docs, "quotes": quotes})


def read(doc_id: str, start_line: int = 1) -> dict:
    lines = TEXT[doc_id].split("\n")
    return {"doc_id": doc_id, "start_line": start_line, "end_line": len(lines), "total_lines": len(lines), "text": "\n".join(lines[start_line - 1:])}


def run(replies: list, **cfg) -> tuple:
    lm = ScriptedLM(replies)
    return bn.run_beam_notes(NOTES, DOCS, lambda q, k=8, folder=None: [], read, lm, config=bn.NotesConfig(**cfg)), lm


def finding(i: int, severity: str = "High", size: int = 400) -> FindingRecord:
    return FindingRecord(issue_id=f"RF-{i}", title=f"Problem {i}", status="confirmed_red_flag", category="Tax", severity=severity, summary="x" * size, support_docs=["a.docx"])


class FromNotes(unittest.TestCase):
    def test_one_line_per_matter_with_all_its_files_in_the_first_call(self) -> None:
        res, lm = run([
            conclude("Vistari reserve is too low", [0, 1], [{"file": 0, "quote": "Vistari demands $200 million in damages"}, {"file": 1, "quote": "Vistari damages reserve is $5 million"}]),
            conclude("Lease fine", [2], [], "cleared_non_issue"),
        ])
        self.assertEqual(res.beams_evaluated, 2)
        first = res.contexts[0]["messages"][1]["content"]
        for part in ("File 0: a.docx", "File 1: b.xlsx", "$200 million", "$5 million", "from Meridian"):  # the last one is from the page, not the note
            self.assertIn(part, first)
        self.assertNotIn("Burbank", first)
        self.assertEqual(res.findings[0].support_docs, ["a.docx", "b.xlsx"])
        self.assertEqual(len(res.findings[0].verified_quotes), 2)

    def test_five_steps(self) -> None:
        search = json.dumps({"action": "search", "query": "x"})
        res, _ = run([search] * 5 + [conclude("Late", [0], [])], lines=1)
        self.assertEqual(res.findings[0].title, "Late")

    def test_a_repeat_is_merged_with_its_files(self) -> None:
        res, _ = run([conclude("Vistari reserve too low", [0], []), conclude("Vistari reserve too low", [2], [])])
        self.assertEqual([(f.title, f.support_docs) for f in res.findings], [("Vistari reserve too low", ["a.docx", "c.docx"])])
        self.assertTrue(res.ledger[1]["fate"].startswith("merged"))

    def test_when_the_money_is_gone_it_stops_and_says_so(self) -> None:
        calls = []

        def lm(messages):
            calls.append(1)
            raise BudgetExceeded("limit")

        with mock.patch.dict(os.environ, {"DEALROOM_CONCURRENCY": "1"}):
            res = bn.run_beam_notes(NOTES, DOCS, lambda q, k=8, folder=None: [], read, lm)
        self.assertEqual((len(calls), res.budget_stopped, res.findings, res.lost_to_errors), (1, True, [], 2))

    def test_a_large_room_without_notes_says_so_and_calls_no_model(self) -> None:
        many = [DOCS["a.docx"]] * 51
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(bn, "NOTES", Path(tmp)), self.assertRaisesRegex(FileNotFoundError, "needs the notes"):
            bn.get_notes("/x/diligence/room/documents", many, DealBaselineCard(), ScriptedLM([]))


class Digest(unittest.TestCase):
    def test_many_findings_go_in_parts_and_none_is_lost(self) -> None:
        lm = ScriptedLM(['{"merge": []}', "no json", "no json", '{"merge": []}'])
        out = bn.digest_in_parts([finding(i) for i in range(100)], DOCS, lm)
        self.assertEqual(len(out.findings), 100)
        self.assertIn("findings 41 to 80", out.error)


class Report(unittest.TestCase):
    def test_it_fits_and_says_what_is_left_out(self) -> None:
        text = bn.short_report([finding(i) for i in range(300)], [finding(900)], 20_000)
        self.assertLessEqual(len(text), 20_000)
        n = text.count("### [RF-")
        self.assertGreater(n, 25)
        self.assertIn(f"The first {n} are in this report; the other {300 - n} are in the full version", text)
        self.assertIn("Problem 900", text)

    def test_the_long_report_is_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"DEALROOM_REPORT_CHARS": "3000"}):
            path = Path(tmp, "r.md")
            path.write_text("y" * 5000, encoding="utf-8")
            self.assertEqual(bn.shorten({"r": str(path)}, [finding(1)], []), ["r.md"])
            self.assertEqual(Path(tmp, "r-full.md").read_text(encoding="utf-8"), "y" * 5000)
            self.assertIn("Problem 1", path.read_text(encoding="utf-8"))


class Comparison(unittest.TestCase):
    def test_the_two_sides_differ_only_in_where_they_start(self) -> None:
        a, b = ce.TESTS["notes"]["arms"].values()
        self.assertEqual({k for k in a if a[k] != b[k]}, {"DEALROOM_STRATEGY"})
        self.assertEqual(ce.order(2, ("notes", "questions")), [("notes", 1), ("questions", 1), ("questions", 2), ("notes", 2)])


if __name__ == "__main__":
    unittest.main()
