"""Many notes to one report, without a model."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from dealroom_harness import llm
from dealroom_harness.eval import from_notes
from dealroom_harness.pipelines import notes_report as nr
from dealroom_harness.types import TriageCard


def note(file: str, title: str, quote: str, kind: str = "cross_check_needed", ok: bool = True) -> TriageCard:
    return TriageCard(doc_id=file, classification=kind, risk_category="Tax", title=title, verbatim_quote=quote, quote_verified=ok, reason="Why.")


NOTES = [
    note("a.docx", "Vistari damages demand", "Vistari demands $200 million in damages", "candidate_red_flag"),
    note("b.xlsx", "Vistari reserve", "Vistari damages reserve is $5 million"),
    note("c.docx", "Lease of the Burbank stage", "The Burbank stage lease ends in 2031"),
    note("d.docx", "Burbank stage lease rent", "Burbank stage rent is $40,000"),
    note("e.docx", "Made up", "never said", ok=False),
    note("f.docx", "Header", "Page 1", "routine"),
]


class NotesReport(unittest.TestCase):
    def test_notes_about_one_matter_come_together_across_files(self) -> None:
        groups = nr.rank(nr.group_notes(nr.usable(NOTES), alike=0.1))
        self.assertEqual([sorted(g.files) for g in groups], [["a.docx", "b.xlsx"], ["c.docx", "d.docx"]])

    def test_one_big_subject_does_not_take_all_the_first_places(self) -> None:
        suit = [nr.Group([note(f"{i}.docx", "Vistari lawsuit damages", f"Vistari claims ${200 + i} million", "candidate_red_flag")], score=9 - i / 10) for i in range(5)]
        lease = nr.Group([note("l.docx", "Burbank stage lease", "The lease ends")], score=6)
        rent = nr.Group([note("r.docx", "Burbank stage rent", "The rent rises")], score=5)
        order = nr.spread([*suit, lease, rent])
        self.assertIs(order[0], suit[0])
        self.assertIn(lease, order[1:3])
        self.assertEqual(len(order), 7)

    def test_only_proven_quotes_and_the_file_of_each(self) -> None:
        text, _ = nr.write_report(NOTES, "x")
        self.assertIn('"Vistari demands $200 million in damages" (a.docx)', text)
        self.assertNotIn("never said", text)
        self.assertNotIn("Page 1", text)

    def test_it_keeps_to_the_length(self) -> None:
        many = [note(f"{i}.docx", f"Matter{i} alpha{i}", f"alpha{i} costs ${i} million") for i in range(1, 400)]
        text, groups = nr.write_report(many, "x", max_chars=5_000)
        self.assertLess(len(text), 5_400)
        self.assertGreater(len(groups), 10)

    def test_amounts(self) -> None:
        self.assertEqual(nr.largest_amount("$1.5 billion, $200M and $3,000"), 1.5e9)

    def test_grading_keeps_to_the_limit(self) -> None:
        calls = []

        def reply(lm, messages):
            calls.append(1)
            return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 0, "cost": 0.6}}

        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(from_notes, "NOTES", Path(tmp)), mock.patch.dict(os.environ, {"HYPERBOLIC_API_KEY": "k"}), mock.patch.dict(from_notes.ce.HOSTS["hyperbolic"], {"at_once": "1"}), mock.patch.object(llm.LM, "_post_completion", reply), contextlib.redirect_stdout(out):
            folder = Path(tmp, "corporate-ma__review-data-room-red-flag-review")
            folder.mkdir()
            folder.joinpath("notes.json").write_text(json.dumps([vars(n) for n in NOTES]), encoding="utf-8")
            self.assertEqual(from_notes.main(["--room", "ridgeline"]), 0)
            self.assertEqual(calls, [])
            self.assertEqual(from_notes.main(["--room", "ridgeline", "--grade", "--on", "hyperbolic"]), 1)
            self.assertFalse(folder.joinpath("grade.json").exists())
        self.assertLess(len(calls), 9)
        self.assertIn("The limit of $1.00 is reached", out.getvalue())


if __name__ == "__main__":
    unittest.main()
