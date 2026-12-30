"""A time limit on every Neo4j query the tools run (phase 7).

Without it, a stuck query holds the question until the agent's own limit,
and keeps Neo4j busy after that. The tools call `driver.execute_query`
directly; the API hands them this wrapper instead of the driver, so none
of them changes.
"""

from neo4j import Driver, Query
from neo4j.exceptions import Neo4jError

from contract_graphrag.neo4j_db.exceptions import GraphQueryTimeout


class TimedDriver:
    """The Neo4j driver, with `timeout_s` on each execute_query."""

    def __init__(self, driver: Driver, timeout_s: float):
        self._driver = driver
        self.timeout_s = timeout_s

    def execute_query(self, query, *args, **kwargs):
        # Neo4j stops the transaction itself when the limit passes.
        if isinstance(query, str):
            query = Query(query, timeout=self.timeout_s)
        try:
            return self._driver.execute_query(query, *args, **kwargs)
        except Neo4jError as error:
            if "TransactionTimedOut" in (error.code or ""):
                raise GraphQueryTimeout(f"a graph query did not finish within {self.timeout_s:g} s") from error
            raise

    def __getattr__(self, name):
        # Anything else (verify_connectivity, session, ...) goes to the driver.
        return getattr(self._driver, name)
