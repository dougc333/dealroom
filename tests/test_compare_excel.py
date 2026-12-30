"""The comparison with and without Excel: nothing is run twice, and a lost connection never counts as a bad result. No model is called."""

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
from dealroom_harness.eval import compare_excel as ce


class FakeLM:
    """Stands for llm.LM: answers, or raises what it is told to."""

    fail: list = []

    def __init__(self, role: str = "solver", **kw) -> None:
        self.model, self.cache_dir = role, kw.get("cache_dir")

    def __call__(self, messages):
        if FakeLM.fail:
            e = FakeLM.fail.pop(0)
            if e:
                raise e
        return "OK"


AWAY = RuntimeError("LLM network error: refused")


class GuardTest(unittest.TestCase):
    def setUp(self) -> None:
        FakeLM.fail = []
        self.stop, self.waits = ce.Stop(), []

    def guard(self, spent=0.0, limit=5.0):
        return ce.Guard(FakeLM(), self.stop, lambda: spent, limit, self.waits.append)

    def test_a_short_break_is_waited_out(self) -> None:
        FakeLM.fail = [AWAY, RuntimeError("LLM HTTP 503: busy")]
        self.assertEqual(self.guard()([]), "OK")
        self.assertEqual((self.waits, self.stop.why), ([5, 15], ""))

    def test_a_long_break_stops_everything(self) -> None:
        FakeLM.fail = [AWAY] * 9
        g = self.guard()
        with self.assertRaises(RuntimeError):
            g([])
        self.assertIn("doesn't answer", self.stop.why)
        with self.assertRaises(llm.BudgetExceeded):
            g([])

    def test_the_money_and_the_key(self) -> None:
        with self.assertRaises(llm.BudgetExceeded):
            self.guard(spent=5.0)([])
        self.assertIn("$5.00", self.stop.why)
        self.stop.why, FakeLM.fail = "", [RuntimeError("LLM HTTP 401: no")]
        with self.assertRaises(RuntimeError):
            self.guard()([])
        self.assertEqual((self.waits, "key" in self.stop.why), ([], True))

    def test_a_copy_without_thinking_keeps_to_the_money(self) -> None:
        g = self.guard(spent=5.0)
        g.lm.with_reasoning_effort = lambda effort: FakeLM()
        with self.assertRaises(llm.BudgetExceeded):
            g.with_reasoning_effort("none")([])

    def test_a_prompt_that_is_too_long_is_a_real_result(self) -> None:
        FakeLM.fail = [RuntimeError("LLM HTTP 400: too long")]
        with self.assertRaises(RuntimeError):
            self.guard()([])
        self.assertEqual((self.waits, self.stop.why), ([], ""))


class Runs(unittest.TestCase):
    def setUp(self) -> None:
        FakeLM.fail = []
        self.seen, self.break_at = [], None
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for p in (
            mock.patch.object(ce, "RESULTS", self.root),
            mock.patch.object(ce.llm, "LM", FakeLM),
            mock.patch.object(ce.llm, "_resolve_base_url", lambda *a: "https://x.trycloudflare.com/v1"),
            mock.patch.object(ce.runner, "evaluate_task", self.evaluate),
        ):
            p.start()
            self.addCleanup(p.stop)

    def evaluate(self, task, run_id, lm, **kw):
        self.seen.append((run_id, os.environ["DEALROOM_EXCEL_SEARCH"], os.environ["DEALROOM_STRATEGY"], lm.cache_dir.parent.name, kw["eval_slice"]))
        if len(self.seen) == self.break_at:
            FakeLM.fail = [AWAY] * 5
            with contextlib.suppress(RuntimeError):  # the harness hides failed calls
                lm([])
        passed = 3 if os.environ["DEALROOM_EXCEL_SEARCH"] == "1" else 1
        verdicts = [{"id": f"C-{i}", "title": f"Point {i}", "passed": i < passed, "reason": ""} for i in range(4)]
        return {"verdicts": verdicts, "solver_meta": {"findings_count": 7}, "task_slug": "t", "summary": {}}

    def main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ce.main(["--room", "ridgeline", *argv], sleep=lambda s: None)
        return code, out.getvalue()

    def test_six_runs_that_differ_only_in_excel(self) -> None:
        before = dict(os.environ)
        code, out = self.main()
        self.assertEqual(code, 0)
        self.assertEqual([s[0] for s in self.seen], ["with-1", "without-1", "without-2", "with-2", "with-3", "without-3"])
        for run, excel, strategy, cache, points in self.seen:
            self.assertEqual((excel, strategy, cache, points), ("1" if run.startswith("with-") else "0", "beam_search", run, None))
        self.assertIn("2.0 points more", out)
        self.assertIn("hardly chance", out)
        self.assertIn("- C-1: Point 1", out)
        self.assertEqual(dict(os.environ), before)

    def test_a_broken_run_is_not_counted_and_the_rest_goes_on_later(self) -> None:
        self.break_at = 3
        code, out = self.main()
        self.assertEqual(code, 1)
        self.assertIn("isn't counted", out)
        folder = next(self.root.iterdir())
        self.assertEqual([p.parent.name for p in sorted(folder.glob("*/result.json"))], ["with-1", "without-1"])
        self.break_at, self.seen = None, []
        self.assertEqual(self.main()[0], 0)
        self.assertEqual([s[0] for s in self.seen], ["without-2", "with-2", "with-3", "without-3"])
        self.seen = []
        self.assertEqual(self.main()[0], 0)
        self.assertEqual(self.seen, [])

    def test_no_model_no_run(self) -> None:
        FakeLM.fail = [AWAY] * 5
        code, out = self.main()
        self.assertEqual((code, self.seen), (1, []))
        self.assertIn("Colab", out)

    def test_other_settings_are_not_mixed(self) -> None:
        self.main("--runs", "1")
        code, out = self.main("--runs", "1", "--temperature", "0.9")
        self.assertEqual(code, 2)
        self.assertIn("temperature was 0.3, is 0.9", out)


class Hyperbolic(unittest.TestCase):
    URL = "https://api.hyperbolic.ai/inference/v1"

    def test_only_its_own_key_is_sent_there(self) -> None:
        env = {"DEALROOM_BASE_URL": self.URL, "DEALROOM_API_KEY": "other", "FIREWORKS_API_KEY": "other"}
        with mock.patch.dict(os.environ, env), mock.patch.object(llm, "_load_dotenv"):
            os.environ.pop("HYPERBOLIC_API_KEY", None)
            self.assertEqual(llm._resolve_api_key(), "")
            os.environ["HYPERBOLIC_API_KEY"] = "mine"
            self.assertEqual(llm._resolve_api_key(), "mine")
            os.environ["DEALROOM_BASE_URL"] = "https://x.trycloudflare.com/v1"
            self.assertEqual(llm._resolve_api_key(), "other")

    def test_the_calls_have_a_price(self) -> None:
        self.assertAlmostEqual(llm._estimate_cost_usd("deepseek-v4-flash-0731", 1_000_000, 1_000_000), 0.24)

    def test_no_key_no_run(self) -> None:
        out = io.StringIO()
        with mock.patch.dict(os.environ), contextlib.redirect_stdout(out):
            os.environ.pop("HYPERBOLIC_API_KEY", None)
            self.assertEqual(ce.main(["--room", "ridgeline", "--on", "hyperbolic"]), 2)
        self.assertIn("export HYPERBOLIC_API_KEY=", out.getvalue())

    def test_the_limit_counts_there(self) -> None:
        """An unknown address was taken for free, and then the limit did nothing."""
        out, bodies = io.StringIO(), []

        def reply(lm, messages):
            bodies.append((lm.model, lm.reasoning_effort))
            return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 90_000_000, "completion_tokens": 0}}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HYPERBOLIC_API_KEY": "k"}), mock.patch.object(ce, "RESULTS", Path(tmp)), mock.patch.object(llm.LM, "_post_completion", reply), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = ce.main(["--room", "ridgeline", "--on", "hyperbolic", "--runs", "1"], sleep=lambda s: None)
        self.assertEqual(code, 1)
        self.assertIn("The limit of $5.00 is reached", out.getvalue())
        self.assertLess(len(bodies), 12)
        self.assertEqual(set(bodies), {("deepseek-v4-flash-0731", "none")})


class Table(unittest.TestCase):
    def test_what_it_dares_to_say(self) -> None:
        self.assertIn("hardly chance", ce.verdict([10, 11, 12], [5, 6, 9]))
        self.assertIn("can be chance", ce.verdict([10, 11, 12], [5, 6, 10]))
        self.assertIn("worse", ce.verdict([1, 2, 3], [5, 6, 9]))
        self.assertIn("Too few", ce.verdict([10], [5]))
        self.assertIn("Not complete", ce.verdict([10], []))

    def test_it_counts_the_new_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            msgs = [{"role": "user", "content": '{"action": "sql"}'}, {"role": "assistant", "content": '{"action": "sql", "query": "x"}'}]
            Path(tmp, "beamsearch_qa.json").write_text(json.dumps([{"messages": msgs}]), encoding="utf-8")
            self.assertEqual(ce.excel_actions(Path(tmp)), {"sql": 1, "audit": 0})


if __name__ == "__main__":
    unittest.main()
