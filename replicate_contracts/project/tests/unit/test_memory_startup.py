"""The API must start while Postgres is still down (phase 7: in Kubernetes
every pod starts at once). Offline: nothing listens on port 1."""

import time

import psycopg
import pytest

from contract_graphrag.database import LazyPostgresSaver, PostgresSettings, open_checkpointer, ping_postgres

DOWN = "postgresql://graphrag:x@127.0.0.1:1/graphrag"  # connection refused at once


def settings() -> PostgresSettings:
    return PostgresSettings(_env_file=None, postgres_url=DOWN)


def test_the_checkpointer_opens_while_postgres_is_down():
    start = time.monotonic()
    with open_checkpointer(settings(), connect_timeout_s=0.5) as saver:
        assert time.monotonic() - start < 5  # it does not wait for Postgres
        # The health check says "down" quickly instead of hanging.
        with pytest.raises(psycopg.OperationalError):
            ping_postgres(saver, timeout_s=0.5)


class Counting(LazyPostgresSaver):
    """setup() fails while Postgres is "down", then counts the real runs."""

    def __init__(self, failures: int):
        super().__init__(conn=None)
        self.failures = failures
        self.runs = 0

    def setup(self):
        if self.failures:
            self.failures -= 1
            raise psycopg.OperationalError("connection refused")
        self.runs += 1


def test_the_tables_are_set_up_once_postgres_answers_and_only_once():
    saver = Counting(failures=2)
    for _ in range(2):
        with pytest.raises(psycopg.OperationalError):
            saver.ensure_tables()
    saver.ensure_tables()
    saver.ensure_tables()
    assert saver.runs == 1
