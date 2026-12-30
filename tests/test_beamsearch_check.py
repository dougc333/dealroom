"""Tests for the Beam Search evidence checker, and a guard that keeps its answer-key file away from the solver."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tools.beamsearch_check import ROOT, beam_facts, classify, review_facts

FACTS = {"a": {"files": ["x.docx"], "pattern": "alpha"}, "b": {"files": ["y.docx"], "pattern": "beta"}}


class CheckTest(unittest.TestCase):
    def test_only_retrieved_text_from_the_right_file_counts(self) -> None:
        msgs = [
            {"role": "system", "content": "alpha beta"},
            {"role": "user", "content": "Verification question: alpha beta"},
            {"role": "assistant", "content": "alpha"},
            {"role": "user", "content": "Observation:\n[1] doc_id=x.docx | start_line=1 | score=1.00\nalpha beta\n\nDocument z.docx (lines 1-2 of 2):\nbeta"},
        ]
        self.assertEqual(beam_facts(msgs, FACTS), {"a"})

    def test_each_cause(self) -> None:
        need = ["a", "b"]
        self.assertEqual(classify(need, {"1": {"a"}})[:2], ("RETRIEVAL", ["b"]))
        self.assertEqual(classify(need, {"1": {"a"}, "2": {"b"}})[0], "ASSEMBLY")
        self.assertEqual(classify(need, {"1": {"a", "b"}}, {"1"})[0], "LOST")
        self.assertEqual(classify(need, {"1": {"a", "b"}, "2": {"a", "b"}}, {"1"})[0], "MODEL")

    def test_review_reads_tool_results(self) -> None:
        events = [{"event": "tool_call", "args": {"doc_id": "y.docx"}}, {"event": "tool_result", "content": json.dumps({"text": "beta"})}]
        self.assertEqual(review_facts(events, FACTS), {"b"})

    def test_solver_code_never_mentions_the_evidence_folder(self) -> None:
        for path in (ROOT / "dealroom_harness").rglob("*.py"):
            self.assertIsNone(re.search(r"evidence/|[\"']evidence[\"']\s*/|/\s*[\"']evidence[\"']", path.read_text(encoding="utf-8")), path)

    def test_every_pattern_is_in_its_files(self) -> None:
        from dealroom_harness.data import load_vdr_corpus

        for spec_path in (ROOT / "evidence").glob("*.json"):
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            folder = ROOT / "dealroom_data/harvey-labs/tasks" / spec["task_id"] / "documents"
            if not folder.is_dir():
                self.skipTest("data room not downloaded")
            text = {d.doc_id: d.text for d in load_vdr_corpus(folder)[0]}
            for key, f in spec["facts"].items():
                for name in f["files"]:
                    self.assertRegex(text[name], f["pattern"], f"{key} in {name}")
            self.assertLessEqual({n for need in spec["needs"].values() for n in need}, set(spec["facts"]))


if __name__ == "__main__":
    unittest.main()
