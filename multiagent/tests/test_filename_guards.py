"""The invented file of dealroom_harness (see tests/test_filename_hallucination.py), here in `multiagent`. $0, no model."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from multiagent.agents import _compact_specialist_messages, canonicalize_findings, run_workstream_specialist
from multiagent.corpus import VDRRepository
from multiagent.llm import ScriptedModel
from multiagent.types import DealSpineCharter, DealTeamConfig, SubfolderDigest, WorkstreamSpec

FOLDER = "4.0 Financial/4.1 Audits"
REAL = f"{FOLDER}/audited-financials-2024.txt"
OTHER = f"{FOLDER}/lease schedule (final).txt"
INVENTED = f"{FOLDER}/2023 Audited Financials.xlsx"
TEXT = "Audited financial statements for fiscal year 2024. Revenue was 10 million."


class InventedFile(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / FOLDER).mkdir(parents=True)
        (root / REAL).write_text(TEXT, encoding="utf-8")
        (root / OTHER).write_text("Rent is due monthly.", encoding="utf-8")
        self.repo = VDRRepository(root)

    def run_specialist(self, *actions: dict) -> tuple:
        lm = ScriptedModel([json.dumps(a) for a in actions])
        seat = WorkstreamSpec("fin", "fin", "Finance", "Financial/Valuation", ".*", "Check the audits")
        digest = SubfolderDigest(FOLDER, "4.0 Financial", 2, 0, 0, 10, "digest", [])
        findings, _ = run_workstream_specialist(seat, [digest], DealSpineCharter(), self.repo, lm, DealTeamConfig())
        return canonicalize_findings(findings)[0], lm

    def finding(self, docs: list, quote: str) -> dict:
        return {"action": "submit_finding", "title": "Missing 2023 audited financials", "severity": "Critical",
                "summary": "The 2023 audited financials are missing.", "support_docs": docs, "quotes": [{"doc_id": (docs or [""])[0], "quote": quote}]}

    def test_a_wrong_name_returns_the_closest_real_ones(self) -> None:
        for tool in ("read_document", "inspect_excel"):
            with self.subTest(tool):
                _, lm = self.run_specialist({"action": tool, "doc_id": INVENTED})
                self.assertIn("ERROR: Unknown doc_id", lm.calls[1][-1]["content"])
                self.assertIn(f"`{REAL}`", lm.calls[1][-1]["content"])

    def test_nothing_similar_still_gives_a_way_on(self) -> None:
        self.assertIn("search_vdr", self.repo.read_window("zzz.bin"))

    def test_an_invented_file_cannot_become_a_red_flag(self) -> None:
        for docs in ([INVENTED], []):
            with self.subTest(docs=docs):
                flags, lm = self.run_specialist({"action": "read_document", "doc_id": REAL}, self.finding(docs, "Audited financial statements for fiscal year 2023"))
                self.assertEqual(flags, [])
                self.assertIn("NOT RECORDED", lm.calls[2][-1]["content"])

    def test_the_model_can_correct_itself(self) -> None:
        flags, _ = self.run_specialist({"action": "read_document", "doc_id": REAL}, self.finding([INVENTED], "nothing"), self.finding([REAL], TEXT))
        self.assertEqual([f.support_docs for f in flags], [[REAL]])

    def test_an_exact_quote_from_an_opened_file_is_enough(self) -> None:
        flags, _ = self.run_specialist({"action": "read_document", "doc_id": REAL}, self.finding([INVENTED], TEXT))
        self.assertEqual([f.support_docs for f in flags], [[REAL]])


class Compaction(unittest.TestCase):
    IDS = [f"4.0 Financial/4.{i % 9} Folder/Real File {i:04d} (final).docx" for i in range(1000)]

    def messages(self, listed: int, brief: str = "Brief") -> list:
        out = [{"role": "system", "content": "You are an associate."}, {"role": "user", "content": brief},
               {"role": "assistant", "content": "search"}, {"role": "user", "content": "HITS:\n" + "\n".join(self.IDS[:listed])}]
        for _ in range(14):
            out += [{"role": "assistant", "content": "read"}, {"role": "user", "content": "clause text " * 700}]
        return out

    def text(self, messages: list) -> str:
        return "\n".join(m["content"] for m in messages)

    def test_every_real_name_survives(self) -> None:
        before = self.messages(60)
        after = self.text(_compact_specialist_messages(before, doc_ids=self.IDS))
        self.assertEqual([d for d in self.IDS[:60] if d not in after], [])
        self.assertEqual(before, self.messages(60))  # the caller's messages stay as they were

    def test_the_limit_holds_and_the_latest_names_win(self) -> None:
        for brief in ("Brief", "Digest. " * 4000):
            with self.subTest(brief=brief[:6]):
                after = self.text(_compact_specialist_messages(self.messages(1000, brief), doc_ids=self.IDS))
                self.assertLessEqual(len(after), 48_000 + 100)  # newlines between messages
                kept = [d in after for d in self.IDS]
                self.assertGreater(sum(kept), 150)
                self.assertTrue(all(kept[-150:]))


if __name__ == "__main__":
    unittest.main()
