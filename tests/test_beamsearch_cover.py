"""Tests for beam_cover: nothing unread, both sides of a link in one call, and no finding dropped silently ($0)."""

from __future__ import annotations

import json
import unittest
from typing import Any, Dict, List

from dealroom_harness import adapters
from dealroom_harness.llm import BudgetExceeded
from dealroom_harness.pipelines import cross_doc_qa
from dealroom_harness.pipelines.beamsearch_cover import CoverConfig, link_sections, split_sections
from dealroom_harness.types import DocRecord

EMPTY = json.dumps({"findings": [], "look_up": []})


def doc(name: str, text: str) -> DocRecord:
    return DocRecord(doc_id=name, rel_path=name, title=name, ext="." + name.rsplit(".", 1)[-1], doc_type="docx", is_anchor=False, text=text, lines=text.split("\n"))


def room(**texts: str) -> Dict[str, DocRecord]:
    return {k + ".docx": doc(k + ".docx", v) for k, v in texts.items()}


def finding(title: str, docs: List[str], **kw: Any) -> Dict[str, Any]:
    return {"title": title, "status": "confirmed_red_flag", "category": "Other", "severity": "High", "summary": title, "support_docs": docs, **kw}


class SplitTest(unittest.TestCase):
    def test_no_line_is_lost(self) -> None:
        text = "\n".join(["Intro", "Section 1: Pay"] + [f"line {i} " + "x" * 50 for i in range(90)] + ["2. Bank", "last line"])
        for size in (200, 1000, 100_000):
            secs = split_sections(doc("a.docx", text), size)
            self.assertEqual("\n".join(s.text for s in secs), text)
            self.assertEqual([s.end for s in secs[:-1]], [s.start for s in secs[1:]])

    def test_breaks_at_headings_and_sheets(self) -> None:
        secs = split_sections(doc("a.docx", "Section 1: Pay\n" + "a" * 80 + "\nSection 2: Bank\n" + "b" * 80), 120)
        self.assertEqual([s.headings for s in secs], [["Section 1: Pay"], ["Section 2: Bank"]])
        secs = split_sections(doc("a.xlsx", "[Sheet: P&L | R1] a: 1\n[Sheet: Fleet | R1] b: 2"), 30)
        self.assertEqual([s.headings for s in secs], [["P&L"], ["Fleet"]])


class CoverTest(unittest.TestCase):
    ROOM = room(
        cim="Adjusted EBITDA was high. The workforce is happy.",
        qoe="Management adjusted EBITDA differs from the brochure.",
        lease="The landlord of the depot must consent.",
        permit="The depot permit names the landlord.",
    )

    def setUp(self) -> None:
        self.addCleanup(setattr, cross_doc_qa, "_RETRY_WAIT_SECONDS", cross_doc_qa._RETRY_WAIT_SECONDS)
        cross_doc_qa._RETRY_WAIT_SECONDS = 0

    def run_with(self, lm: Any, docs: Any = None, search: Any = None, **cfg: Any) -> Any:
        return adapters.run_beamsearch_cover(docs or self.ROOM, search or (lambda q, k=8: []), lm, config=CoverConfig(**{"section_chars": 60, "max_workers": 1, **cfg}))

    def test_every_section_is_read_and_links_hold_both_sides(self) -> None:
        r = self.run_with(lambda m: EMPTY)
        first = "\n".join(c["messages"][1]["content"] for c in r.contexts if c["beam_id"].startswith("s"))
        for d in self.ROOM.values():
            for line in d.text.split("\n"):
                self.assertIn(line, first)
        pairs = [c["messages"][1]["content"] for c in r.contexts if c["beam_id"].startswith("p")]
        self.assertTrue(any("cim.docx" in p and "qoe.docx" in p for p in pairs))
        self.assertTrue(any("lease.docx" in p and "permit.docx" in p for p in pairs))
        self.assertEqual((r.coverage["unread"], r.coverage["unexamined"]), ([], []))

    def test_links_never_join_a_file_to_itself(self) -> None:
        secs = [s for d in self.ROOM.values() for s in split_sections(d, 60)]
        self.assertTrue(all(secs[i].doc_id != secs[j].doc_id for _, i, j in link_sections(secs)))

    def test_failed_section_is_read_again_in_halves(self) -> None:
        docs = room(a="alpha one\nbeta two", b="gamma")

        def lm(messages: Any) -> str:
            if "alpha one\nbeta two" in messages[1]["content"]:
                raise TimeoutError("timed out")
            return EMPTY

        r = self.run_with(lm, docs)
        self.assertEqual([b["beam_id"] for b in r.frontier_history[0]], ["s1a", "s1b", "s2"])
        self.assertEqual(r.coverage["unread"], [])

    def test_gaps_are_reported(self) -> None:
        def down(messages: Any) -> str:
            raise TimeoutError("timed out")

        r = self.run_with(down)
        self.assertEqual(len(r.coverage["unread"]), r.coverage["sections"])
        self.assertEqual(len(r.coverage["unexamined"]), r.coverage["links"])
        r = self.run_with(lambda m: EMPTY, max_sections=2, max_links=1)
        self.assertEqual(len(r.coverage["unread"]), r.coverage["sections"] - 2)

        def broke(messages: Any) -> str:
            raise BudgetExceeded("cap")

        self.assertTrue(self.run_with(broke).budget_stopped)

    def test_look_ups_reach_round_two(self) -> None:
        def lm(messages: Any) -> str:
            return json.dumps({"findings": [], "look_up": ["union petition"]})

        def search(q: str, k: int = 8) -> List[Dict[str, Any]]:
            return [{"doc_id": "benefits.docx", "start_line": 9, "score": 1.0, "snippet": f"hit for {q}"}]

        r = self.run_with(lm, search=search)
        self.assertTrue(all("hit for union petition" in c["messages"][1]["content"] for c in r.contexts if c["beam_id"].startswith("p")))

    def test_ledger_accounts_for_every_finding(self) -> None:
        def lm(messages: Any) -> str:
            text = messages[1]["content"]
            if text.startswith("PART: cim"):
                return json.dumps({"findings": [finding("EBITDA figures do not match", ["cim.docx"]), finding("Vague worry", [], status="maybe")]})
            if text.startswith("PART: qoe"):
                return json.dumps({"findings": [finding("EBITDA figures do not match here", ["qoe.docx"], summary="A longer summary of the same EBITDA problem")]})
            if text.startswith("PART: lease"):
                return json.dumps({"findings": [finding("Landlord consent missing", ["lease.docx"], severity="Low")]})
            return EMPTY

        r = self.run_with(lm, section_chars=9999, max_findings=1)
        self.assertEqual([f.title for f in r.findings], ["EBITDA figures do not match"])
        self.assertEqual((r.findings[0].support_docs, r.findings[0].summary), (["cim.docx", "qoe.docx"], "A longer summary of the same EBITDA problem"))
        self.assertEqual(sorted(row["fate"].split(":")[0] for row in r.ledger), ["kept", "left out", "left out", "merged into"])

    def test_odd_replies_do_not_crash(self) -> None:
        for reply in ('{"findings": "x"}', '{"findings": [1, {}], "look_up": 3}', "not json", ""):
            self.assertEqual(self.run_with(lambda m, reply=reply: reply).findings, [])


if __name__ == "__main__":
    unittest.main()
