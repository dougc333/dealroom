"""File numbers, and compaction that forgets no file ($0, deterministic)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
import unittest

from dealroom_harness import adapters
from dealroom_harness.agent import compaction
from dealroom_harness.agent.compaction import MultiHeadMemory, compact_messages
from dealroom_harness.agent.memory import FindingsStore
from dealroom_harness.agent.tools import MemorySession, ToolRegistry, build_dealroom_tools
from dealroom_harness.data import load_vdr_corpus
from dealroom_harness.llm import ScriptedLM
from dealroom_harness.pipelines.beamsearch_cover import split_sections
from dealroom_harness.pipelines.cross_doc_qa import verify_cross_doc
from dealroom_harness.pipelines.excel_search import ExcelTools
from dealroom_harness.tokens import count_message_tokens, count_tokens
from dealroom_harness.types import AgentConfig
from tools.file_numbers import FileNumbers, from_ranges, of_folder, of_paths, ranges

DOCS = Path(__file__).resolve().parent.parent / "dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/documents"
FILES = of_folder(DOCS)
CIM, QOE = FILES.number("confidential-information-memorandum.docx"), FILES.number("qoe-data-request-response.xlsx")
QUOTE = "the Company reported EBITDA of $18.4 million and Adjusted EBITDA of $22.8 million"


def call(name: str, **args: object) -> str:
    return f"<TOOL_CALL>{json.dumps({'name': name, 'args': args})}</TOOL_CALL>"


class Numbers(unittest.TestCase):
    def test_every_way_to_write_a_number(self) -> None:
        for ref in (CIM, str(CIM), f"[{CIM}]", f"#{CIM}", f"file {CIM}", f" File {CIM} "):
            self.assertEqual(FILES.path(ref), "confidential-information-memorandum.docx", ref)

    def test_names_are_not_numbers(self) -> None:
        for ref in ("2024.xlsx", "10-K", "4.1 Reports/a.docx", "", None, True):
            self.assertIsNone(FILES.path(ref), ref)

    def test_a_number_that_does_not_exist_is_an_error(self) -> None:
        with self.assertRaises(FileNotFoundError) as ctx:
            FILES.path(len(FILES.paths))
        self.assertIn(f"0 to {len(FILES.paths) - 1}", str(ctx.exception))

    def test_folder_10_comes_after_folder_2(self) -> None:
        self.assertEqual(FileNumbers(["10.0 B/a.txt", "2.0 A/b.txt", "2.0 A/a.txt"]).paths, ["2.0 A/a.txt", "2.0 A/b.txt", "10.0 B/a.txt"])

    def test_the_same_in_the_manifest_the_index_and_on_disk(self) -> None:
        docs, _ = load_vdr_corpus(DOCS)
        self.assertEqual(of_paths(d.doc_id for d in docs).paths, FILES.paths)
        reg = ToolRegistry(build_dealroom_tools(ScriptedLM([]), AgentConfig(documents_dir=DOCS), FindingsStore()))
        shown = re.findall(r"- \[(\d+)\] `([^`]+)`", json.loads(reg.execute("get_room_manifest", {"max_tokens": 20000}).content)["compact_markdown"])
        self.assertEqual(len(shown), len(FILES.paths))
        self.assertTrue(all(FILES.number(path) == int(n) for n, path in shown))

    def test_ranges(self) -> None:
        self.assertEqual(ranges([3, 1, 2, 7, 9, 10]), "1-3, 7, 9-10")
        self.assertEqual(from_ranges("1-3, 7, 9-10"), [1, 2, 3, 7, 9, 10])


class AgentTools(unittest.TestCase):
    def setUp(self) -> None:
        self.store = FindingsStore()
        self.reg = ToolRegistry(build_dealroom_tools(ScriptedLM([]), AgentConfig(documents_dir=DOCS), self.store))

    def ok(self, name: str, **args: object) -> object:
        r = self.reg.execute(name, args)
        self.assertEqual(r.status, "ok", r.content)
        return json.loads(r.content) if r.content[:1] in "[{" else r.content

    def test_every_tool_takes_the_number(self) -> None:
        for ref in (QOE, str(QOE), f"[{QOE}]"):
            self.assertEqual(self.ok("list_sheets", workbook=ref)["file"], QOE)
        self.assertEqual(self.ok("query_sql", workbook=QOE, sql="SELECT 1 AS one")["rows"], [{"one": 1}])
        self.assertEqual(self.ok("read_range", workbook=QOE, sheet="Cover & Instructions", end_row=2)["file"], QOE) if any(s["name"] == "Cover & Instructions" for s in self.ok("list_sheets", workbook=QOE)["sheets"]) else None
        self.assertEqual(self.ok("formula_audit", workbook=QOE)["file"], QOE)
        for n, path in enumerate(FILES.paths):  # 0 included
            got = self.ok("read_doc", doc_id=n, max_tokens=50)
            self.assertEqual((got["file"], got["doc_id"]), (n, path))

    def test_every_result_shows_the_number(self) -> None:
        for h in self.ok("search_sheets", query="EBITDA bridge")["hits"]:
            self.assertEqual(FILES.paths[h["file"]], h["workbook"])
        hits = self.ok("search_room", query="change of control consent")
        self.assertTrue(hits)
        for h in hits:
            self.assertEqual(FILES.paths[h["file"]], h["doc_id"])

    def test_names_still_work(self) -> None:
        self.assertEqual(self.ok("list_sheets", workbook=FILES.paths[QOE])["file"], QOE)
        self.assertEqual(self.ok("read_doc", doc_id=FILES.paths[CIM].upper())["file"], CIM)

    def test_wrong_number_and_wrong_name(self) -> None:
        for tool, key in (("list_sheets", "workbook"), ("read_doc", "doc_id")):
            r = self.reg.execute(tool, {key: 999})
            self.assertEqual(r.status, "tool_error")
            self.assertIn("There is no file 999", r.content)
        self.assertIn(f"[{QOE}] qoe-data-request-response.xlsx", self.reg.execute("list_sheets", {"workbook": "2023 Audited Financials.xlsx"}).content)
        self.assertIn(f"[{CIM}] ", self.reg.execute("read_doc", {"doc_id": "information-memorandum.docx"}).content)

    def test_a_finding_with_numbers_is_stored_with_names(self) -> None:
        self.ok("upsert_finding", title="Gap", category="Other", severity="High", summary="s", support_docs=[QOE], quotes=[{"file": CIM, "quote": QUOTE}])
        (f,) = self.store.list_all()
        self.assertEqual(f.support_docs, [FILES.paths[QOE], FILES.paths[CIM]])
        self.assertEqual(f.verified_quotes[0]["doc_id"], FILES.paths[CIM])

    def test_the_right_quote_with_the_wrong_number_is_refused(self) -> None:
        r = self.reg.execute("upsert_finding", {"title": "Gap", "category": "Other", "severity": "High", "summary": "s", "quotes": [{"file": QOE, "quote": QUOTE}]})
        self.assertEqual(r.status, "tool_error")
        self.assertIn(f"[{QOE}]", r.content)


class Pipelines(unittest.TestCase):
    """Beam Search, MCTS and flat_exhaustive all use this loop."""

    @classmethod
    def setUpClass(cls) -> None:
        docs, _ = load_vdr_corpus(DOCS)
        cls.docs, cls.index = {d.doc_id: d for d in docs}, adapters.run_build_room_index(docs)

    def ask(self, *replies: dict, question: str = "Is the EBITDA right?") -> tuple:
        lm = ScriptedLM([json.dumps(r) for r in replies])
        search = lambda q, k=8, folder=None: adapters.run_search_room(self.index, q, k=k)
        f = verify_cross_doc(question, search, lambda d, start_line=1: adapters.run_read_doc(self.index, d, start_line=start_line), self.docs, lm, hop_budget=2)
        return f, [c[-1]["content"] for c in lm.calls]

    def end(self, **more: object) -> dict:
        return {"action": "conclude", "title": "T", "status": "confirmed_red_flag", "support_docs": [CIM], "quotes": [{"file": CIM, "quote": QUOTE}], **more}

    def test_read_and_conclude_with_numbers(self) -> None:
        f, seen = self.ask({"action": "read", "file": CIM, "start_line": 118}, self.end())
        self.assertIn(f"File {CIM}: {FILES.paths[CIM]} (lines 118-", seen[1])
        self.assertEqual((f.support_docs, f.verified_quotes[0]["doc_id"]), ([FILES.paths[CIM]], FILES.paths[CIM]))

    def test_paths_still_work(self) -> None:
        path = FILES.paths[CIM]
        f, _ = self.ask({"action": "read", "doc_id": path, "start_line": 118}, self.end(support_docs=[path], quotes=[{"doc_id": path, "quote": QUOTE}]))
        self.assertEqual((f.support_docs, len(f.verified_quotes)), ([path], 1))

    def test_search_results_show_numbers(self) -> None:
        _, seen = self.ask({"action": "search", "query": "change of control"}, self.end())
        shown = re.findall(r"^File (\d+): (.+?) \|", seen[1], re.M)
        self.assertTrue(shown)
        self.assertTrue(all(FILES.paths[int(n)] == p for n, p in shown))

    def test_wrong_number_and_unread_file(self) -> None:
        f, seen = self.ask({"action": "read", "file": 999}, self.end(support_docs=[CIM, 999]))
        self.assertIn("There is no file 999", seen[1])
        self.assertEqual((f.support_docs, f.verified_quotes), ([], []))  # it never opened the file it cites

    def test_a_file_named_in_the_question_gets_its_number(self) -> None:
        _, seen = self.ask(self.end(), question=f"Audit {FILES.paths[QOE]} (around line 5)")
        self.assertIn(f"File numbers: [{QOE}] {FILES.paths[QOE]}", seen[0])

    def test_sql_with_a_number(self) -> None:
        text, source = ExcelTools(DOCS, self.docs).run("sql", {"file": QOE, "sql": "SELECT 1 AS one"})
        self.assertEqual(source, FILES.paths[QOE])
        self.assertIn(f"File {QOE}:", text)

    def test_beam_cover_shows_numbers(self) -> None:
        section = split_sections(self.docs[FILES.paths[CIM]], 5000)[0]
        self.assertTrue(section.shown(FILES).startswith(f"File {CIM}: "))


class NoLimitOf30(unittest.TestCase):
    """Compaction used to keep at most 30 file names. In a room of 2,600 files the others were forgotten."""

    ROOM = FileNumbers([f"{n // 100 + 1}.0 Folder/{n:04d}-a-rather-long-name-of-a-document-in-the-data-room.docx" for n in range(2600)])

    def listing(self, numbers: range) -> dict:
        return {"role": "user", "content": "Tool get_folder_manifest returned: [ok]\n" + "\n".join(f"- [{n}] `{self.ROOM.paths[n]}`" for n in numbers)}

    def remembered(self, messages: list) -> set:
        text = "\n".join(m["content"] for m in messages)
        found = {n for name in compaction._extract_pinned_filenames(messages) for n in self.ROOM.named(name)}
        for part in re.findall(r"by number only: ([\d, -]+)", text):
            found |= set(from_ranges(part))
        return found

    def shrink(self, messages: list, budget: int, now: str = "Go on.", mhm: MultiHeadMemory | None = None) -> list:
        self.assertGreater(count_message_tokens(messages), budget)
        out = compact_messages(messages, budget, ScriptedLM(["Summary without names."] * 9), now, mhm=mhm, files=self.ROOM)
        self.assertLessEqual(count_message_tokens(out), budget)
        return out

    def start(self, seen: range) -> list:
        return [{"role": "system", "content": "s"}, {"role": "user", "content": "Look around."}, {"role": "assistant", "content": "ok"}, self.listing(seen)]

    def test_100_500_and_2600_files_are_all_remembered(self) -> None:
        for count, budget in ((100, 1_500), (500, 4_000), (2600, 16_000)):
            with self.subTest(files=count):
                out = self.shrink([*self.start(range(count)), {"role": "user", "content": "Go on."}], budget)
                self.assertEqual(self.remembered(out), set(range(count)))

    def test_the_latest_files_keep_their_name(self) -> None:
        out = self.shrink([*self.start(range(500)), {"role": "assistant", "content": f"I read {self.ROOM.paths[7]}"}, {"role": "user", "content": "Go on."}], 4_000)
        self.assertIn(f"7 {self.ROOM.paths[7].rsplit('/', 1)[-1]}", out[1]["content"])

    def test_they_survive_several_compactions(self) -> None:
        bank, messages = MultiHeadMemory(4), [*self.start(range(300)), {"role": "user", "content": "Go on."}]
        for turn in range(4):
            messages = self.shrink(messages, 2_400, mhm=bank)
            self.assertLessEqual(set(range(300 + 100 * turn)), self.remembered(messages))
            messages += [{"role": "assistant", "content": "more"}, self.listing(range(300 + 100 * turn, 400 + 100 * turn)), {"role": "user", "content": "Go on."}]

    def test_names_take_at_most_a_quarter_of_the_budget(self) -> None:
        for budget in (1_646, 4_000, 16_000):
            line = compaction._pinned_line(self.start(range(2600)), budget // 4, self.ROOM)
            self.assertLessEqual(count_tokens(line), budget // 4)

    def test_without_numbers_it_says_how_many_are_left_out(self) -> None:
        line = compaction._pinned_line(self.start(range(500)), 1_000)
        kept = len(compaction._extract_pinned_filenames([{"content": line}]))
        self.assertGreater(kept, 30)
        self.assertIn(f"and {500 - kept} more", line)

    def test_two_files_with_the_same_name_stay_apart(self) -> None:
        files = FileNumbers(["1.0 A/note.txt", "2.0 B/note.txt"])
        line = compaction._pinned_line([{"content": "see note.txt"}], 500, files)
        self.assertIn("0 1.0 A/note.txt; 1 2.0 B/note.txt", line)

    def test_in_a_real_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            s = MemorySession(ScriptedLM([call("read_doc", doc_id=CIM, max_tokens=6000), call("read_doc", doc_id=QOE, max_tokens=6000), "Done.", "Summary.", "Done again."]), None, AgentConfig(documents_dir=DOCS, memory_dir=Path(tmp), workspace=Path(tmp), context_budget=9_000))
            self.assertIn("Give tools the number", s.messages[0]["content"])
            s.send("Read the main files. " + "Background. " * 1500)
            s.send("What did you read?")
            self.assertTrue(any(e["event"] == "compaction" for e in s.transcript))
            text = "\n".join(m["content"] for m in s.messages)
            for n in (CIM, QOE):
                self.assertIn(f"{n} {FILES.paths[n]}", text)


if __name__ == "__main__":
    unittest.main()
