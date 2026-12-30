"""The whole load in one command, for the Kubernetes ingestion Job (phase 7).

Run: python -m contract_graphrag.ingestion.pipeline

What: wait until OpenArch and Neo4j answer, run the ingestion (phase 1),
run the graph load (phase 3), then check that every contract is in Neo4j.
It ends with exit code 1 on any failure, so the Job is marked as failed.

Why one command: by hand, the two steps are run one after the other once
the services are up. In the cluster nobody types them, every pod starts at
the same time, and OpenArch needs about a minute before it answers.

It does not extract facts again (no LLM call): the load reads the saved
graphs. The embeddings come from the cache, so a normal run calls no
OpenAI model either.
"""

import subprocess
import sys
import time
from collections.abc import Callable

from neo4j import GraphDatabase

from contract_graphrag.http_client import open_http_client
from contract_graphrag.ingestion.graph.neo4j_load import graph_counts
from contract_graphrag.neo4j_db.config import get_neo4j_settings
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.config import get_openarch_settings

INGEST = "contract_graphrag.ingestion.ingest"
LOAD = "contract_graphrag.ingestion.graph.load"
EXPECTED_CONTRACTS = 30  # the subset chosen in phase 1 (ingestion/subset.py)
WAIT_TIMEOUT_S = 300
WAIT_INTERVAL_S = 5


class PipelineError(RuntimeError):
    """The load did not finish with every contract in place."""


def wait_for(
    name: str,
    check: Callable[[], None],
    timeout_s: float = WAIT_TIMEOUT_S,
    interval_s: float = WAIT_INTERVAL_S,
    *,
    sleep=time.sleep,
    clock=time.monotonic,
) -> None:
    """Call `check` until it stops raising; give up after `timeout_s` with the
    last error. `sleep` and `clock` are for tests."""
    deadline = clock() + timeout_s
    while True:
        try:
            check()
            return
        except Exception as error:  # not up yet: any error means "try again"
            if clock() >= deadline:
                raise PipelineError(f"{name} did not answer within {timeout_s:g} s: {error}") from error
            print(f"waiting for {name}: {error}")
            sleep(interval_s)


def run_step(module: str, runner=subprocess.run) -> None:
    """Run one existing command (`python -m module`), exactly as by hand; its
    output goes straight to the Job's log."""
    print(f"\n=== {module} ===", flush=True)
    if runner([sys.executable, "-m", module]).returncode != 0:
        raise PipelineError(f"{module} failed")


def pipeline(
    checks: dict[str, Callable[[], None]], count_contracts: Callable[[], int], *, runner=subprocess.run, wait=wait_for
) -> None:
    """Wait for every service, ingest, load, and check the contract count."""
    for name, check in checks.items():
        wait(name, check)
    # The load needs the OpenArch ids written by the ingestion: order matters.
    for module in (INGEST, LOAD):
        run_step(module, runner)
    found = count_contracts()
    if found != EXPECTED_CONTRACTS:
        raise PipelineError(f"Neo4j holds {found} contracts, expected {EXPECTED_CONTRACTS}")


def main() -> None:
    neo4j = get_neo4j_settings()
    auth = (neo4j.neo4j_user, neo4j.neo4j_password.get_secret_value())
    with open_http_client() as http, GraphDatabase.driver(neo4j.neo4j_uri, auth=auth) as driver:
        oa = OpenArchClient.from_settings(get_openarch_settings(), http)
        try:
            pipeline(
                {"OpenArch": oa.ping, "Neo4j": driver.verify_connectivity}, lambda: graph_counts(driver)["Contract"]
            )
        except PipelineError as error:
            raise SystemExit(f"\nPIPELINE FAILED: {error}") from error
    print(f"\npipeline done: {EXPECTED_CONTRACTS} contracts in OpenArch and Neo4j")


if __name__ == "__main__":
    main()
