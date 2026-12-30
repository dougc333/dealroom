"""Tests for the three Beam Search stages: beamsearch_qa, beamsearch_digest and beamsearch_review ($0, scripted)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

from dealroom_harness import adapters
from dealroom_harness.llm import ScriptedLM
from dealroom_harness.pipelines import cross_doc_qa
from dealroom_harness.types import DocRecord, FindingRecord


def doc(name: str, text: str) -> DocRecord:
    return DocRecord(doc_id=name, rel_path=name, title=name, ext=".docx", doc_type="docx", is_anchor=False, text=text, lines=text.split("\n"))


DOCS = {
    d.doc_id: d
    for d in (
        doc("pay.docx", "Total severance on a sale is $3,775,000."),
        doc("bank.docx", "Adjusted EBITDA excludes owner pay."),
        doc("benefits.docx", "The 401(k) match was suspended."),
    )
}
QUOTE = {"doc_id": "pay.docx", "location": "8", "quote": "Total severance on a sale is $3,775,000."}


def finding(title: str, docs: List[str], **kw: Any) -> FindingRecord:
    base: Dict[str, Any] = dict(
        issue_id="RF-00", title=title, status="confirmed_red_flag", category="Financial/Valuation", severity="High",
        summary=f"{title} summary.", support_docs=docs,
    )
    return FindingRecord(**{**base, **kw})


def three() -> List[FindingRecord]:
    return [
        finding("EBITDA gap", ["bank.docx", "pay.docx"], financial_exposure="$4.775 million, including $3.775 million severance", exposure_usd=4775000.0),
        finding("Severance", ["pay.docx"], financial_exposure="$3,775,000", exposure_usd=3775000.0, verified_quotes=[QUOTE]),
        finding("Add-backs", ["bank.docx"], severity="Critical", summary="Add-backs of $5.4 million.", recommended_action="Reconcile."),
    ]


def reply(**kw: Any) -> str:
    return json.dumps({"merge": [], "double_counted": [], "contradictions": [], "summary": "s", **kw})


class RecordingLM:
    def __init__(self, replies: List[str]) -> None:
        self.replies, self.calls = list(replies), []  # type: ignore[var-annotated]

    def __call__(self, messages: Any) -> str:
        self.calls.append([dict(m) for m in messages])
        return self.replies.pop(0)


def search(query: str, k: int = 8, folder: Any = None) -> List[Dict[str, Any]]:
    return [{"doc_id": "bank.docx", "start_line": 1, "score": 1.0, "snippet": DOCS["bank.docx"].text}]


def read(doc_id: str, start_line: int = 1) -> Dict[str, Any]:
    return {"doc_id": doc_id, "start_line": 1, "end_line": 1, "total_lines": 1, "text": DOCS[doc_id].text}


CONCLUDE = json.dumps({"action": "conclude", "title": "T", "status": "confirmed_red_flag", "support_docs": ["pay.docx"], "quotes": [QUOTE]})


class QATest(unittest.TestCase):
    def test_first_call_already_has_the_evidence(self) -> None:
        lm = RecordingLM([CONCLUDE])
        f = adapters.run_beamsearch_qa("Check pay", search, read, DOCS, lm, query="severance", doc_id="pay.docx")
        first = lm.calls[0][-1]["content"]
        self.assertIn("$3,775,000", first)
        self.assertIn("bank.docx", first)
        self.assertIn("maximum of 2", first)  # the first look is free
        self.assertEqual((f.support_docs, len(f.verified_quotes)), (["pay.docx"], 1))

    def test_can_be_switched_off(self) -> None:
        lm = RecordingLM([CONCLUDE])
        f = adapters.run_beamsearch_qa("Check pay", search, read, DOCS, lm, doc_id="pay.docx", search_first=False)
        self.assertNotIn("Already retrieved", lm.calls[0][-1]["content"])
        self.assertEqual(f.support_docs, [])  # nothing was retrieved, so nothing can be cited

    def test_failed_lookups_do_not_stop_the_beam(self) -> None:
        def broken(*a: Any, **k: Any) -> Any:
            raise ValueError("no index")

        f = adapters.run_beamsearch_qa("Check pay", broken, broken, DOCS, RecordingLM([CONCLUDE]), doc_id="pay.docx")
        self.assertEqual((f.title, f.error), ("T", ""))


class DigestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.wait, cross_doc_qa._RETRY_WAIT_SECONDS = cross_doc_qa._RETRY_WAIT_SECONDS, 0
        self.addCleanup(setattr, cross_doc_qa, "_RETRY_WAIT_SECONDS", self.wait)

    def test_merge_keeps_all_evidence(self) -> None:
        d = adapters.run_beamsearch_digest(three(), DOCS, ScriptedLM([reply(merge=[{"keep": "F1", "absorb": ["F3"]}])]))
        self.assertEqual([f.title for f in d.findings], ["EBITDA gap", "Severance"])
        self.assertIn("Add-backs of $5.4 million.", d.findings[0].summary)
        self.assertEqual((d.findings[0].severity, d.findings[0].recommended_action), ("Critical", "Reconcile."))

    def test_merge_needs_a_shared_file(self) -> None:
        d = adapters.run_beamsearch_digest(three(), DOCS, ScriptedLM([reply(merge=[{"keep": "F2", "absorb": ["F3"]}])]))
        self.assertEqual((len(d.findings), len(d.rejected)), (3, 1))

    def test_chained_and_self_merges_lose_nothing(self) -> None:
        plan = [{"keep": "F1", "absorb": ["F2", "F1"]}, {"keep": "F3", "absorb": ["F1"]}, {"keep": "F2", "absorb": ["F3"]}]
        d = adapters.run_beamsearch_digest(three(), DOCS, ScriptedLM([reply(merge=plan)]))
        self.assertEqual([f.title for f in d.findings], ["EBITDA gap", "Add-backs"])

    def test_double_count_must_be_in_both(self) -> None:
        good = {"amount_usd": 3775000, "findings": ["F1", "F2"], "reason": "same payout"}
        bad = {"amount_usd": 3775000, "findings": ["F2", "F3"], "reason": "wrong"}
        d = adapters.run_beamsearch_digest(three(), DOCS, ScriptedLM([reply(double_counted=[good, bad])]))
        self.assertEqual((len(d.double_counted), len(d.rejected)), (1, 1))
        self.assertIn("$3,775,000 is also counted in: Severance", d.findings[0].open_questions)
        self.assertEqual(d.findings[2].open_questions, "")

    def test_contradiction_cannot_bring_in_a_number(self) -> None:
        ok = {"findings": ["F1", "F3"], "issue": "One says $4.775 million, the other $5.4 million."}
        made_up = {"findings": ["F1", "F3"], "issue": "It should be $9.9 million."}
        d = adapters.run_beamsearch_digest(three(), DOCS, ScriptedLM([reply(contradictions=[ok, made_up])]))
        self.assertEqual((len(d.contradictions), len(d.rejected)), (1, 1))

    def test_bad_replies_leave_findings_unchanged(self) -> None:
        def down(messages: Any) -> str:
            raise TimeoutError("timed out")

        for lm in (down, ScriptedLM(["not json", "still not json"])):
            d = adapters.run_beamsearch_digest(three(), DOCS, lm)
            self.assertEqual(d.findings, three())
            self.assertTrue(d.error)
        odd = json.dumps({"merge": "x", "double_counted": [{"amount_usd": None}], "contradictions": [3]})
        self.assertEqual(adapters.run_beamsearch_digest(three(), DOCS, ScriptedLM([odd])).findings, three())

    def test_lists_files_nobody_used(self) -> None:
        d = adapters.run_beamsearch_digest(three()[:1], DOCS, ScriptedLM([]))
        self.assertEqual(d.uncited_files, ["benefits.docx"])


def call(name: str, **args: Any) -> str:
    return f"<TOOL_CALL>{json.dumps({'name': name, 'args': args})}</TOOL_CALL>"


class ReviewTest(unittest.TestCase):
    def review(self, lm: Any) -> Any:
        d = adapters.run_beamsearch_digest(three(), DOCS, ScriptedLM([reply(double_counted=[{"amount_usd": 3775000, "findings": ["F1", "F2"], "reason": "same"}])]))
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "x.txt").write_text("The severance is $3,775,000.\nThe 401(k) match is suspended.", encoding="utf-8")
            return adapters.run_beamsearch_review(d, tmp, lm, instructions="Review it")

    def test_add_and_update_keep_the_old_evidence(self) -> None:
        r = self.review(ScriptedLM([
            call("upsert_finding", title="Severance corrected", category="Employment/Labor", severity="High", summary="New text", issue_id="RF-02", quotes=[{"file": "x.txt", "quote": "The severance is $3,775,000"}]),
            call("upsert_finding", title="401(k) match suspended", category="Employment/Labor", severity="High", summary="s", support_docs=["benefits.docx"], quotes=[{"file": "x.txt", "quote": "The 401(k) match is suspended"}]),
            "Done.",
        ]))
        self.assertEqual([c["kind"] for c in r.changes], ["updated", "added"])
        sev = next(f for f in r.findings if f.issue_id == "RF-02")
        self.assertEqual((sev.summary, [q["quote"] for q in sev.verified_quotes], sev.exposure_usd), ("New text", ["The severance is $3,775,000", QUOTE["quote"]], 3775000.0))
        self.assertEqual(len(r.findings), 4)

    def test_prompt_lists_open_points_and_unused_files(self) -> None:
        r = self.review(ScriptedLM(["Done."]))
        self.assertIn("$3,775,000 is counted in more than one finding", r.prompt)
        self.assertIn("- benefits.docx", r.prompt)
        self.assertEqual((r.changes, len(r.findings)), ([], 3))

    def test_failure_keeps_the_digest(self) -> None:
        def down(messages: Any) -> str:
            raise TimeoutError("timed out")

        r = self.review(down)
        self.assertEqual((r.status, len(r.findings), r.changes), ("error", 3, []))


if __name__ == "__main__":
    unittest.main()
