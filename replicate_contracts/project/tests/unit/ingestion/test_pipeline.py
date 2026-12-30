"""The one-command load run by the Kubernetes Job (phase 7): wait for the
services, ingest, load, then check that every contract is in the graph."""

import importlib.util
import subprocess
from collections.abc import Callable

import pytest

from contract_graphrag.ingestion.pipeline import EXPECTED_CONTRACTS, INGEST, LOAD, PipelineError, pipeline, wait_for


class FakeClock:
    """time.monotonic and time.sleep, without waiting: sleep moves the clock."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def failing(times: int):
    """A service check that fails `times` times, then answers."""
    calls = {"n": 0}

    def check():
        calls["n"] += 1
        if calls["n"] <= times:
            raise ConnectionError("connection refused")

    return check


def test_wait_for_returns_once_the_service_answers():
    clock = FakeClock()
    wait_for("OpenArch", failing(3), timeout_s=60, interval_s=5, sleep=clock.sleep, clock=clock.monotonic)
    assert clock.now == 15  # three failures, five seconds apart


def test_wait_for_gives_up_after_the_time_limit_and_names_the_service():
    clock = FakeClock()
    with pytest.raises(PipelineError, match=r"OpenArch.*60 s.*connection refused"):
        wait_for("OpenArch", failing(1000), timeout_s=60, interval_s=5, sleep=clock.sleep, clock=clock.monotonic)


class Runner:
    """subprocess.run stand-in: records the modules run, fails the ones asked."""

    def __init__(self, fail: str | None = None):
        self.fail = fail
        self.modules: list[str] = []

    def __call__(self, command, **kwargs):
        module = command[-1]
        self.modules.append(module)
        return subprocess.CompletedProcess(command, 1 if module == self.fail else 0)


def no_wait(name, check):
    check()


def test_it_waits_for_every_service_then_ingests_then_loads():
    events = []
    checks: dict[str, Callable[[], None]] = {
        "OpenArch": lambda: events.append("wait OpenArch"),
        "Neo4j": lambda: events.append("wait Neo4j"),
    }
    runner = Runner()
    pipeline(checks, lambda: EXPECTED_CONTRACTS, runner=runner, wait=no_wait)
    assert events == ["wait OpenArch", "wait Neo4j"]
    assert runner.modules == [INGEST, LOAD]


def test_a_failed_ingestion_stops_before_the_load():
    runner = Runner(fail=INGEST)
    with pytest.raises(PipelineError, match="ingest"):
        pipeline({}, lambda: EXPECTED_CONTRACTS, runner=runner, wait=no_wait)
    assert runner.modules == [INGEST]


def test_it_fails_unless_every_contract_is_in_the_graph():
    with pytest.raises(PipelineError, match=r"29 contracts.*expected 30"):
        pipeline({}, lambda: 29, runner=Runner(), wait=no_wait)


@pytest.mark.parametrize("module", [INGEST, LOAD])
def test_every_step_names_a_module_that_exists(module):
    # The steps run as `python -m module` in a subprocess, which the tests above
    # fake; a module that was moved or renamed would only fail in the real Job.
    assert importlib.util.find_spec(module) is not None
