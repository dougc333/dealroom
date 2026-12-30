"""The agent's text search. It took 44 seconds in media-recap and found only Word and PowerPoint: an import that didn't exist was hidden by `except`."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from dealroom_harness import data
from dealroom_harness.agent.memory import FindingsStore
from dealroom_harness.agent.tools import ToolRegistry, build_dealroom_tools
from dealroom_harness.llm import ScriptedLM
from dealroom_harness.pipelines import room_index
from dealroom_harness.types import AgentConfig

DOCS = Path(__file__).resolve().parent.parent / "dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/documents"


def tools(folder: Path) -> ToolRegistry:
    return ToolRegistry(build_dealroom_tools(ScriptedLM([]), AgentConfig(documents_dir=folder), FindingsStore()))


class SearchRoom(unittest.TestCase):
    def find(self, reg: ToolRegistry, query: str) -> list:
        r = reg.execute("search_room", {"query": query, "k": 5})
        self.assertEqual(r.status, "ok", r.content)
        return json.loads(r.content)

    def test_a_benchmark_room_uses_the_stored_index_once(self) -> None:
        reg = tools(DOCS)
        with mock.patch.object(room_index, "build_or_open_vdr_index", wraps=room_index.build_or_open_vdr_index) as opened, mock.patch("tools.bm25_docs.build_index", side_effect=AssertionError("reads all files again")):
            self.assertTrue(self.find(reg, "change of control"))
            self.assertTrue(self.find(reg, "environmental permit"))
        self.assertEqual(opened.call_count, 1)

    def test_it_finds_excel_email_and_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.txt").write_text("The zebra clause is in this text file.", encoding="utf-8")
            Path(tmp, "b.eml").write_text("From: a@b.c\nTo: d@e.f\nSubject: Giraffe\nDate: Mon, 08 Jul 2024 17:42:00 -0400\n\nThe giraffe payment is late.\n", encoding="utf-8")
            Path(tmp, "c.xlsx").write_bytes((DOCS / "qoe-data-request-response.xlsx").read_bytes())
            reg = tools(Path(tmp))
            for query, name in (("zebra", "a.txt"), ("giraffe", "b.eml"), ("Management Adjusted EBITDA reconciliation", "c.xlsx")):
                hit = self.find(reg, query)[0]
                self.assertEqual((hit["doc_id"], hit["file"]), (name, ["a.txt", "b.eml", "c.xlsx"].index(name)))

    def test_a_folder_search_reads_only_the_text_it_returns(self) -> None:
        """It loaded the text of every match in the whole room: up to 6 seconds per search in media-recap."""
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp, "documents")
            for folder in ("1 Tax", "2 Leases"):
                (docs / folder).mkdir(parents=True)
                for i in range(12):
                    (docs / folder / f"{i}.txt").write_text(f"zebra number {i} " * (i + 1), encoding="utf-8")
            stored = room_index.build_or_open_vdr_index(docs, indexes_dir=Path(tmp, "indexes"))
            memory = room_index.build_room_index(data.load_vdr_corpus(docs)[0])
            with mock.patch.object(room_index, "_ChunkMeta", wraps=room_index._ChunkMeta) as loaded:
                hits = room_index.search_room(stored, "zebra", k=4, folder="2 Leases")
            self.assertEqual(loaded.call_count, 4)
            self.assertEqual(hits, room_index.search_room(memory, "zebra", k=4, folder="2 Leases"))
            self.assertTrue(all(h["doc_id"].startswith("2 Leases") for h in hits))

    def test_an_error_is_shown_to_the_model_not_hidden(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(data, "load_vdr_corpus", side_effect=OSError("disk is full")):
            Path(tmp, "a.txt").write_text("x", encoding="utf-8")
            r = tools(Path(tmp)).execute("search_room", {"query": "zebra"})
        self.assertEqual(r.status, "tool_error")
        self.assertIn("disk is full", r.content)


if __name__ == "__main__":
    unittest.main()
