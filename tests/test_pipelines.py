"""Deterministic ($0, offline) unit tests for Phase 0 core and Part 1 workflow pipelines."""

from __future__ import annotations

import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dealroom_harness.data import (
    load_eval_answer_key,
    load_task_for_solver,
    load_vdr_corpus,
    verify_quote_in_text,
)
from dealroom_harness.llm import (
    LM,
    BudgetExceeded,
    OutputTruncated,
    ScriptedLM,
    ScriptExhausted,
    ledger_total_usd,
    summarize_ledger,
)
from dealroom_harness.pipelines.anchor_digest import (
    build_anchor_digest,
    build_folder_digest,
)
from dealroom_harness.pipelines.bm25 import build_bm25, search_bm25
from dealroom_harness.pipelines.cross_doc_qa import (
    build_verification_questions,
    verify_cross_doc,
)
from dealroom_harness.pipelines.doc_triage import triage_document, triage_room
from dealroom_harness.pipelines.room_index import (
    build_room_index,
    read_doc,
    search_room,
)
from dealroom_harness.tokens import count_tokens
from dealroom_harness.types import DealBaselineCard, DocRecord, TriageCard

RIDGELINE_TASK_DIR = (
    Path(__file__).resolve().parent.parent
    / "dealroom_data"
    / "harvey-labs"
    / "tasks"
    / "corporate-ma"
    / "review-data-room-red-flag-review"
)
RIDGELINE_TASK_JSON = RIDGELINE_TASK_DIR / "task.json"
RIDGELINE_DOCS_DIR = RIDGELINE_TASK_DIR / "documents"


class TestTaskSplitAndCorpus(unittest.TestCase):
    def test_load_task_for_solver_strips_criteria(self) -> None:
        solver_task = load_task_for_solver(RIDGELINE_TASK_JSON)
        self.assertFalse(hasattr(solver_task, "criteria"))
        self.assertNotIn("criteria", solver_task.__dict__)
        self.assertEqual(solver_task.documents_dir, str(RIDGELINE_DOCS_DIR.resolve()))
        self.assertIn("red-flag-memo.docx", solver_task.deliverables)
        self.assertIn("red-flag-tracker.xlsx", solver_task.deliverables)

        answer_key = load_eval_answer_key(RIDGELINE_TASK_JSON)
        self.assertEqual(len(answer_key.criteria), 50)
        self.assertEqual(answer_key.criteria[0].id, "C-001")

    def test_load_vdr_corpus_ridgeline_all_13_files(self) -> None:
        docs, emails = load_vdr_corpus(RIDGELINE_DOCS_DIR)
        self.assertEqual(len(docs), 13)
        self.assertEqual(len(emails), 0)

        by_ext = {}
        for d in docs:
            by_ext[d.ext] = by_ext.get(d.ext, 0) + 1
        self.assertEqual(by_ext.get(".docx"), 11)
        self.assertEqual(by_ext.get(".xlsx"), 2)

        qoe = next(d for d in docs if d.doc_id == "qoe-data-request-response.xlsx")
        self.assertIsNotNone(qoe.sheets)
        self.assertGreaterEqual(len(qoe.sheets or []), 1)
        self.assertIn("[Sheet:", qoe.text)
        self.assertIn("RECONCILIATION NOTE", qoe.text.upper())

        anchor_ids = {d.doc_id for d in docs if d.is_anchor}
        self.assertIn("executed-loi.docx", anchor_ids)
        self.assertIn("confidential-information-memorandum.docx", anchor_ids)

    def test_load_vdr_corpus_eml_inner_headers_and_txt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / ".DS_Store").write_bytes(b"ignored")
            (root / "task.json").write_text('{"criteria": ["secret"]}', encoding="utf-8")
            (root / "notes.txt").write_text("Line one\n\nLine two\n", encoding="utf-8")
            eml_content = (
                "MIME-Version: 1.0\r\n"
                "Content-Type: text/plain; charset=utf-8\r\n"
                "Content-Transfer-Encoding: quoted-printable\r\n"
                "\r\n"
                "From: alice@example.com\r\n"
                "To: bob@example.com, carol@example.com\r\n"
                "Date: Mon, 14 Oct 2024 10:00:00 -0600\r\n"
                "Subject: Permit UTH-0441 Delay\r\n"
                "\r\n"
                "Utah DEQ still has not finalized the transfer=2E\r\n"
            )
            (root / "thread.eml").write_text(eml_content, encoding="utf-8")

            docs, emails = load_vdr_corpus(root)
            self.assertEqual([d.doc_id for d in docs], ["notes.txt", "thread.eml"])
            self.assertEqual(len(emails), 1)
            self.assertEqual(emails[0].subject, "Permit UTH-0441 Delay")
            self.assertEqual(emails[0].sender, "alice@example.com")
            self.assertEqual(len(emails[0].to), 2)
            self.assertIn("finalized the transfer.", emails[0].body)


class TestQuoteVerifier(unittest.TestCase):
    def test_exact_normalized_fuzzy_and_short(self) -> None:
        src = "The Salt Lake City facility operates under Permit\u00a0\u201cUTH-0441\u201d — issued in 2019."
        self.assertTrue(
            verify_quote_in_text('operates under permit "UTH-0441" - issued in 2019.', src)
        )
        # Slightly noisy fuzzy match >= 0.88
        self.assertTrue(
            verify_quote_in_text(
                "Salt Lake City facility operates under Permit UTH-0441 issued in 2019", src
            )
        )
        # Too short (< 8 chars)
        self.assertFalse(verify_quote_in_text("UTH04", src))
        self.assertFalse(verify_quote_in_text("", src))
        # Hallucinated quote
        self.assertFalse(
            verify_quote_in_text(
                "completely unrelated sentence regarding maritime shipping tariffs", src
            )
        )


class TestBM25AndRoomIndex(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.docs, _ = load_vdr_corpus(RIDGELINE_DOCS_DIR)
        cls.index = build_room_index(cls.docs)

    def test_bm25_exact_math_empty_docs_and_ties(self) -> None:
        idx = build_bm25(["", "alpha beta", "alpha beta", "gamma"])
        self.assertEqual(idx.n_docs, 4)
        self.assertAlmostEqual(idx.avgdl, 5.0 / 4.0)
        # Ties broken by lower doc_id
        hits = search_bm25(idx, "alpha alpha", k=5)
        self.assertEqual([doc_id for doc_id, _ in hits], [1, 2])
        self.assertAlmostEqual(hits[0][1], hits[1][1])
        # Distinct query terms: repeating 'alpha' does not double the score
        single = search_bm25(idx, "alpha", k=5)
        self.assertAlmostEqual(hits[0][1], single[0][1])
        # Verify Lucene IDF formula for term 'gamma' (df=1, N=4)
        expected_idf = math.log(1.0 + (4 - 1 + 0.5) / (1 + 0.5))
        self.assertAlmostEqual(idx.idf["gamma"], expected_idf)

    def test_long_paragraph_is_not_cut(self) -> None:
        hits = search_room(self.index, "employment agreements summary severance change of control", k=8)
        para = next(h for h in hits if h["doc_id"] == "credit-agreement-summary.docx" and h["start_line"] == 78)
        self.assertIn("five (5) business days", para["snippet"])
        self.assertIn("$38,700,000", para["snippet"])

    def test_search_room_key_ridgeline_identifiers(self) -> None:
        probes = [
            ("UTH-0441", "environmental-permit-schedule.docx"),
            ("DE-EM-0005523", "customer-contract-summary.xlsx"),
            ("CDPHE-HW-2024-0093", "litigation-regulatory-summary.docx"),
            ("2:24-cv-00187", "litigation-regulatory-summary.docx"),
            ("RECONCILIATION NOTE", "qoe-data-request-response.xlsx"),
            ("3,775,000", "employment-agreements-summary.docx"),
            ("safe harbor", "employee-benefits-summary.docx"),
        ]
        for query, expected_doc in probes:
            hits = search_room(self.index, query, k=5)
            self.assertTrue(hits, f"No hits for {query!r}")
            top_ids = [h["doc_id"] for h in hits]
            self.assertIn(expected_doc, top_ids, f"{query!r} missed {expected_doc}; got {top_ids}")
            for h in hits:
                self.assertLessEqual(count_tokens(h["snippet"]), 400)
                self.assertGreaterEqual(h["start_line"], 1)

    def test_search_room_folder_filter(self) -> None:
        d1 = DocRecord(
            doc_id="legal/a.txt",
            rel_path="legal/a.txt",
            title="a.txt",
            ext=".txt",
            doc_type="general_document",
            is_anchor=False,
            text="change of control consent required",
            lines=["change of control consent required"],
        )
        d2 = DocRecord(
            doc_id="finance/b.txt",
            rel_path="finance/b.txt",
            title="b.txt",
            ext=".txt",
            doc_type="general_document",
            is_anchor=False,
            text="change of control prepayment penalty",
            lines=["change of control prepayment penalty"],
        )
        idx = build_room_index([d1, d2])
        hits = search_room(idx, "change of control", k=5, folder="finance")
        self.assertEqual([h["doc_id"] for h in hits], ["finance/b.txt"])

    def test_read_doc_bounds_and_continuation(self) -> None:
        cim = next(d for d in self.docs if d.doc_id == "confidential-information-memorandum.docx")
        w1 = read_doc(self.index, cim.doc_id, start_line=1, max_window_tokens=1500)
        self.assertEqual(w1["start_line"], 1)
        self.assertLessEqual(count_tokens(w1["text"]), 1500)
        self.assertGreaterEqual(w1["end_line"], 1)
        self.assertEqual(w1["total_lines"], len(cim.lines))

        if w1["end_line"] < w1["total_lines"]:
            w2 = read_doc(
                self.index, cim.doc_id, start_line=w1["end_line"] + 1, max_window_tokens=1500
            )
            self.assertEqual(w2["start_line"], w1["end_line"] + 1)
            self.assertLessEqual(count_tokens(w2["text"]), 1500)

        with self.assertRaises(LookupError):
            read_doc(self.index, "does-not-exist.docx", start_line=1)
        with self.assertRaises(ValueError):
            read_doc(self.index, cim.doc_id, start_line=0)
        with self.assertRaises(ValueError):
            read_doc(self.index, cim.doc_id, start_line=w1["total_lines"] + 1)


class TestLLMClient(unittest.TestCase):
    def test_scripted_lm_behaviors(self) -> None:
        lm = ScriptedLM(
            [
                "first",
                lambda msgs: f"echo:{msgs[-1]['content']}",
                OutputTruncated("partial", model="m", max_tokens=10, output_tokens=10, reasoning_tokens=2),
            ]
        )
        self.assertEqual(lm([{"role": "user", "content": "hi"}]), "first")
        self.assertEqual(lm([{"role": "user", "content": "yo"}]), "echo:yo")
        with self.assertRaises(OutputTruncated) as ctx:
            lm([{"role": "user", "content": "cut"}])
        self.assertEqual(ctx.exception.text, "partial")
        self.assertEqual(ctx.exception.model, "m")
        self.assertEqual(ctx.exception.max_tokens, 10)
        self.assertEqual(ctx.exception.output_tokens, 10)
        self.assertEqual(ctx.exception.reasoning_tokens, 2)
        with self.assertRaises(ScriptExhausted):
            lm([{"role": "user", "content": "extra"}])
        self.assertEqual(len(lm.calls), 4)

    def test_lm_cache_budget_and_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td)
            lm = LM("openai/gpt-4.1-mini", cache_dir=cache_dir, tag="unit_test")
            msgs = [{"role": "user", "content": "Return ok."}]

            fake_resp = {
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.005},
            }
            with mock.patch.object(lm, "_post_completion", return_value=fake_resp) as post_mock:
                with mock.patch.dict(os.environ, {"DEALROOM_BUDGET_USD": "0.10"}, clear=False):
                    r1 = lm(msgs)
                    self.assertEqual(r1, "ok")
                    self.assertFalse(lm.last_cached)
                    self.assertEqual(post_mock.call_count, 1)

                    # Second call hits disk cache ($0, no network call)
                    r2 = lm(msgs)
                    self.assertEqual(r2, "ok")
                    self.assertTrue(lm.last_cached)
                    self.assertEqual(post_mock.call_count, 1)

            self.assertAlmostEqual(ledger_total_usd(cache_dir), 0.005)
            summary = summarize_ledger(cache_dir)
            self.assertEqual(summary["total_calls"], 1)

            # Truncated response logs to ledger and raises OutputTruncated (not cached)
            trunc_resp = {
                "choices": [{"message": {"content": "half..."}, "finish_reason": "length"}],
                "usage": {
                    "prompt_tokens": 50,
                    "completion_tokens": 100,
                    "completion_tokens_details": {"reasoning_tokens": 10},
                    "cost": 0.01,
                },
            }
            trunc_msgs = [{"role": "user", "content": "Long output"}]
            with mock.patch.object(lm, "_post_completion", return_value=trunc_resp) as post_mock:
                with mock.patch.dict(os.environ, {"DEALROOM_BUDGET_USD": "0.10"}, clear=False):
                    with self.assertRaises(OutputTruncated) as ctx:
                        lm(trunc_msgs)
                    self.assertEqual(ctx.exception.text, "half...")
                    self.assertEqual(ctx.exception.reasoning_tokens, 10)
                    # Calling again hits network because truncated output was NOT cached
                    with self.assertRaises(OutputTruncated):
                        lm(trunc_msgs)
                    self.assertEqual(post_mock.call_count, 2)

            # Exceeding budget blocks new uncached calls
            with mock.patch.dict(os.environ, {"DEALROOM_BUDGET_USD": "0.02"}, clear=False):
                with self.assertRaises(BudgetExceeded):
                    lm([{"role": "user", "content": "Brand new uncached prompt"}])


class TestWorkflowPipelines(unittest.TestCase):
    def _sample_docs(self) -> list:
        return [
            DocRecord(
                doc_id="executed-loi.docx",
                rel_path="executed-loi.docx",
                title="executed-loi.docx",
                ext=".docx",
                doc_type="loi_or_term_sheet",
                is_anchor=True,
                text="Sycamore Capital Partners proposes 100% stock purchase of Ridgeline Environmental Services at 8.0x-9.0x EBITDA ($182M-$205M EV).",
                lines=["Sycamore Capital Partners proposes 100% stock purchase of Ridgeline Environmental Services at 8.0x-9.0x EBITDA ($182M-$205M EV)."],
            ),
            DocRecord(
                doc_id="environmental-permit-schedule.docx",
                rel_path="environmental-permit-schedule.docx",
                title="environmental-permit-schedule.docx",
                ext=".docx",
                doc_type="permits_or_licenses",
                is_anchor=False,
                text="Permit UTH-0441 remains in the name of Pinnacle Waste Solutions, LLC and the transfer application is pending transfer after 2.5 years.",
                lines=["Permit UTH-0441 remains in the name of Pinnacle Waste Solutions, LLC and the transfer application is pending transfer after 2.5 years."],
            ),
            DocRecord(
                doc_id="ip/summary.txt",
                rel_path="ip/summary.txt",
                title="summary.txt",
                ext=".txt",
                doc_type="ip_privacy_or_security",
                is_anchor=False,
                text="All internal software was written by full-time employees within scope of employment with automatic copyright vesting.",
                lines=["All internal software was written by full-time employees within scope of employment with automatic copyright vesting."],
            ),
        ]

    def test_anchor_digest_valid_malformed_and_truncated(self) -> None:
        docs = self._sample_docs()
        manifest = {"compact_markdown": "# Manifest\n3 docs"}

        valid_reply = "```json\n" + json.dumps(
            {
                "deal_name": "Project Ridgeline",
                "buyer": "Sycamore Capital Partners, LP",
                "target": "Ridgeline Environmental Services, Inc.",
                "subsidiaries": ["Pinnacle Waste Solutions, LLC"],
                "structure": "100% stock acquisition",
                "enterprise_value": "$182M-$205M",
                "valuation_multiple": "8.0x-9.0x",
                "headline_claims": ["Adjusted EBITDA of $22.8M"],
            }
        ) + "\n```"
        card = build_anchor_digest(docs, manifest, ScriptedLM([valid_reply]))
        self.assertEqual(card.deal_name, "Project Ridgeline")
        self.assertEqual(card.buyer, "Sycamore Capital Partners, LP")
        self.assertEqual(card.anchor_docs_used, ["executed-loi.docx"])

        bad = build_anchor_digest(docs, manifest, ScriptedLM(["not json at all"]))
        self.assertIn("not json", bad.raw_summary)

        trunc = build_anchor_digest(
            docs,
            manifest,
            ScriptedLM([OutputTruncated('{"deal_name": "cut', model="m", max_tokens=10, output_tokens=10)]),
        )
        self.assertTrue(trunc.raw_summary.startswith("[TRUNCATED]"))

        fdig = build_folder_digest(docs, "ip", ScriptedLM(["IP folder summary."]))
        self.assertEqual(fdig, "IP folder summary.")
        self.assertIn("No documents found", build_folder_digest(docs, "missing", ScriptedLM([])))

    def test_doc_triage_quotes_distractors_errors_and_large_vdr_filter(self) -> None:
        docs = self._sample_docs()
        baseline = DealBaselineCard(deal_name="Project Ridgeline", target="RES")

        reply = json.dumps(
            {
                "items": [
                    {
                        "classification": "candidate_red_flag",
                        "risk_category": "Environmental/Regulatory",
                        "title": "Untransferred permit UTH-0441",
                        "entities": ["Pinnacle Waste Solutions, LLC"],
                        "numbers": ["UTH-0441", "2.5 years"],
                        "location": "Section 2.2",
                        "verbatim_quote": "Permit UTH-0441 remains in the name of Pinnacle Waste Solutions, LLC",
                        "reason": "Pending transfer.",
                    },
                    {
                        "classification": "cleared_non_issue",
                        "risk_category": "IP/Technology",
                        "title": "Hallucinated quote check",
                        "verbatim_quote": "this quote does not exist anywhere in the source text",
                        "reason": "Should mark quote_verified=False.",
                    },
                ]
            }
        )
        cards = triage_document(docs[1], baseline, ScriptedLM([reply]))
        self.assertEqual(len(cards), 2)
        self.assertTrue(cards[0].quote_verified)
        self.assertFalse(cards[1].quote_verified)

        # Malformed & OutputTruncated never raise
        self.assertEqual(triage_document(docs[1], baseline, ScriptedLM(["oops"])), [])
        self.assertEqual(
            triage_document(
                docs[1],
                baseline,
                ScriptedLM([OutputTruncated("truncated", model="m", max_tokens=5, output_tokens=5)]),
            ),
            [],
        )

        # Large VDR (> 50 docs) applies $0 Hop-0 trigger filter
        many_docs = [
            DocRecord(
                doc_id=f"routine_{i}.txt",
                rel_path=f"routine_{i}.txt",
                title=f"routine_{i}.txt",
                ext=".txt",
                doc_type="general_document",
                is_anchor=False,
                text="Standard office supplies invoice for paper clips and toner.",
                lines=["Standard office supplies invoice for paper clips and toner."],
            )
            for i in range(55)
        ]
        many_docs.append(docs[1])  # Contains "pending transfer" trigger
        slm = ScriptedLM([json.dumps({"items": []})])
        triage_room(many_docs, baseline, slm)
        # Only 1 doc had a risk trigger; the 55 routine docs made zero LM calls.
        self.assertEqual(len(slm.calls), 1)

    def test_cross_doc_qa_hops_clean_support_and_resilience(self) -> None:
        docs = self._sample_docs()
        idx = build_room_index(docs)
        baseline = DealBaselineCard(
            deal_name="Project Ridgeline",
            headline_claims=["Adjusted EBITDA is $22.8M"],
        )
        triage_cards = [
            TriageCard(
                doc_id="environmental-permit-schedule.docx",
                classification="candidate_red_flag",
                risk_category="Environmental/Regulatory",
                title="Untransferred permit UTH-0441",
                entities=["Pinnacle Waste Solutions, LLC"],
                numbers=["UTH-0441"],
            )
        ]
        qs = build_verification_questions(baseline, triage_cards, {})
        self.assertGreaterEqual(len(qs), 2)

        def s_fn(q: str, k: int) -> list:
            return search_room(idx, q, k=k)

        def r_fn(doc_id: str, start_line: int) -> dict:
            return read_doc(idx, doc_id, start_line=start_line)

        # Normal search -> read -> conclude, verifying _clean_support strips hallucinated & unseen docs
        lm = ScriptedLM(
            [
                json.dumps({"action": "search", "query": "UTH-0441"}),
                json.dumps(
                    {
                        "action": "read",
                        "doc_id": "environmental-permit-schedule.docx",
                        "start_line": 1,
                    }
                ),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "Untransferred Permit UTH-0441",
                        "status": "confirmed_red_flag",
                        "category": "Environmental/Regulatory",
                        "severity": "Critical",
                        "summary": "Permit UTH-0441 remains in Pinnacle's name.",
                        "financial_exposure": "Regulatory fines / shutdown risk",
                        "exposure_usd": None,
                        "support_docs": [
                            "environmental-permit-schedule.docx",
                            "hallucinated-ghost.docx",
                            "ip/summary.txt",  # exists in corpus, NOT retrieved!
                        ],
                        "quotes": [
                            {
                                "doc_id": "environmental-permit-schedule.docx",
                                "location": "Line 1",
                                "quote": "Permit UTH-0441 remains in the name of Pinnacle Waste Solutions, LLC",
                            },
                            {
                                "doc_id": "environmental-permit-schedule.docx",
                                "location": "Line 99",
                                "quote": "fabricated quote that is not in the document",
                            },
                        ],
                        "recommended_action": "Complete transfer prior to closing.",
                    }
                ),
            ]
        )
        finding = verify_cross_doc(
            qs[0], s_fn, r_fn, idx.docs_by_id, lm, hop_budget=3, issue_id="RF-01"
        )
        self.assertEqual(finding.status, "confirmed_red_flag")
        self.assertEqual(finding.severity, "Critical")
        self.assertEqual(finding.support_docs, ["environmental-permit-schedule.docx"])
        self.assertEqual(len(finding.verified_quotes), 1)

        # Enforce hop_budget=3: 3 searches followed by forced conclude call
        lm_budget = ScriptedLM(
            [
                json.dumps({"action": "search", "query": "UTH-0441"}),
                json.dumps({"action": "read", "doc_id": "missing.docx", "start_line": 1}),
                json.dumps({"action": "search", "query": "Sycamore"}),
                json.dumps(
                    {
                        "action": "conclude",
                        "title": "Forced conclusion after 3 hops",
                        "status": "cleared_non_issue",
                        "category": "Other",
                        "severity": "Low",
                        "summary": "Wrapped up on forced conclude turn.",
                        "support_docs": ["executed-loi.docx"],
                    }
                ),
            ]
        )
        f2 = verify_cross_doc(
            "Check hops", s_fn, r_fn, idx.docs_by_id, lm_budget, hop_budget=3, issue_id="RF-02"
        )
        self.assertEqual(len(lm_budget.calls), 4)
        self.assertIn("Hop budget exhausted", lm_budget.calls[-1][-1]["content"])
        self.assertEqual(f2.status, "cleared_non_issue")

        # Malformed & OutputTruncated never raise
        f_bad = verify_cross_doc(
            "Bad reply", s_fn, r_fn, idx.docs_by_id, ScriptedLM(["garbage"]), hop_budget=3
        )
        self.assertEqual(f_bad.status, "unsubstantiated")

        f_trunc = verify_cross_doc(
            "Truncated reply",
            s_fn,
            r_fn,
            idx.docs_by_id,
            ScriptedLM([OutputTruncated("cut", model="m", max_tokens=5, output_tokens=5)]),
            hop_budget=3,
        )
        self.assertEqual(f_trunc.status, "unsubstantiated")


if __name__ == "__main__":
    unittest.main()
