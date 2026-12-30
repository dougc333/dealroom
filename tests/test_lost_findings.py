"""Issue #36: timeouts and invalid JSON must not silently turn a check into "unproven"."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from dealroom_harness.llm import BudgetExceeded, ScriptedLM
from dealroom_harness.pipelines import cross_doc_qa as qa
from dealroom_harness.pipelines.beam_explorer import BeamConfig, run_beam_exploration
from dealroom_harness.pipelines.mcts_explorer import MCTSConfig, run_mcts_exploration
from dealroom_harness.types import DealBaselineCard

GOOD = json.dumps({"action": "conclude", "title": "Permit", "status": "confirmed_red_flag", "summary": "ok"})
STRAY_QUOTES = """{
  "action": "conclude",
  "title": "Untransferred Permit",
  "status": "confirmed_red_flag",
  "summary": "Filed with the Department of Public Health and Environment ("CDPHE") regarding a violation, see "Notice", item 2.",
  "support_docs": ["a.docx", "b.docx",],
  "exposure_usd": 450000
}"""


def _verify(lm):
    return qa.verify_cross_doc("Check the permit", lambda q, k=8: [], lambda d, s=1: {}, {}, lm, hop_budget=1)


@mock.patch.object(qa, "_RETRY_WAIT_SECONDS", 0)
class TestLostFindings(unittest.TestCase):
    def test_stray_quotes_are_repaired_without_another_call(self) -> None:
        lm = ScriptedLM([STRAY_QUOTES])
        f = _verify(lm)
        self.assertEqual((f.title, f.status, f.exposure_usd, f.error), ("Untransferred Permit", "confirmed_red_flag", 450000.0, ""))
        self.assertIn('("CDPHE")', f.summary)
        self.assertIn('"Notice", item 2.', f.summary)
        self.assertEqual(len(lm.calls), 1)

    def test_unrepairable_json_is_asked_for_again(self) -> None:
        lm = ScriptedLM(["Sorry, here it is: title = Permit", GOOD])
        self.assertEqual(_verify(lm).status, "confirmed_red_flag")
        self.assertIn("not valid JSON", lm.calls[1][-1]["content"])

    def test_timeout_is_retried_once(self) -> None:
        for exc in (TimeoutError("timed out"), RuntimeError("LLM network error calling x: refused"), RuntimeError("LLM HTTP 524 from x: ")):
            self.assertEqual(_verify(ScriptedLM([exc, GOOD])).status, "confirmed_red_flag")

    def test_repeated_timeout_is_reported_as_an_error(self) -> None:
        lm = ScriptedLM([TimeoutError("timed out"), TimeoutError("timed out"), GOOD])
        f = _verify(lm)
        self.assertEqual((f.status, f.error), ("unsubstantiated", "TimeoutError: timed out"))
        self.assertEqual(len(lm.calls), 2)

    def test_budget_and_client_errors_are_not_retried(self) -> None:
        for exc in (BudgetExceeded("cap"), RuntimeError("LLM HTTP 401 from x: bad key")):
            lm = ScriptedLM([exc, GOOD])
            self.assertTrue(_verify(lm).error)
            self.assertEqual(len(lm.calls), 1)

    def test_genuine_unproven_result_is_not_an_error(self) -> None:
        self.assertEqual(_verify(ScriptedLM([GOOD.replace("confirmed_red_flag", "unsubstantiated")])).error, "")

    def test_beam_and_mcts_count_lost_checks(self) -> None:
        args = (DealBaselineCard(), {}, lambda q, k=8, folder=None: [], lambda d, s=1: {})
        fail = [TimeoutError("timed out")] * 2
        beam = run_beam_exploration(*args, ScriptedLM(fail), config=BeamConfig(beam_width=1, max_depth=1), seed_queries=["q"])
        self.assertEqual(beam.to_dict()["lost_to_errors"], 1)
        self.assertEqual(beam.frontier_history[0][0]["status"], "error")
        mcts = run_mcts_exploration(*args, ScriptedLM(fail), config=MCTSConfig(rollouts=1), focus_query="q")
        self.assertEqual(mcts.to_dict()["lost_to_errors"], 1)


if __name__ == "__main__":
    unittest.main()
