"""Conversation memory: LangGraph's checkpointer on the Compose Postgres.

LangGraph saves the conversation of each thread_id after every graph step
and loads it again when the next question of that thread arrives (spec 5.4).
The agent never calls it as a tool; it is handed to build_agent.
"""

import threading
from collections.abc import Generator
from contextlib import contextmanager
from functools import lru_cache
from typing import cast

import psycopg
import structlog
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

log = structlog.get_logger(__name__)

# Our own classes that end up in a checkpoint: the structured answer is saved
# with the conversation. LangGraph only rebuilds classes it was told about
# (a checkpoint row could otherwise make Python build any object), and will
# refuse unlisted ones in a future version.
SAVED_TYPES = [("contract_graphrag.chat.agent.agent", "FinalAnswer"), ("contract_graphrag.chat.agent.agent", "Source")]


class PostgresSettings(BaseSettings):
    """Where the conversation memory lives (postgres_url <- POSTGRES_URL).
    Required: only the API asks for it, so the ingestion Job never needs it.
    Secret because the URL holds the password."""

    # Same .env as the global settings; every other variable in it is ignored.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_url: SecretStr


@lru_cache
def get_postgres_settings() -> PostgresSettings:
    """Return the Postgres settings; .env is read on the first call only (cached)."""
    return PostgresSettings()


class LazyPostgresSaver(PostgresSaver):
    """The checkpointer, with its tables created the first time Postgres
    answers rather than at startup (phase 7): in Kubernetes the API may start
    before Postgres, and must still start."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._tables_ready = False
        self._tables_lock = threading.Lock()

    def ensure_tables(self) -> None:
        """Create or migrate the tables once; raise while Postgres is down."""
        if self._tables_ready:
            return
        with self._tables_lock:  # two first questions at once: one setup
            if not self._tables_ready:
                self.setup()
                self._tables_ready = True


@contextmanager
def open_checkpointer(settings: PostgresSettings, connect_timeout_s: float = 5) -> Generator[LazyPostgresSaver]:
    """A checkpointer on POSTGRES_URL; the connections close when the `with`
    block ends. It opens even while Postgres is down: the tables are created
    now if Postgres answers, otherwise on the first health check or question.

    It holds a pool of connections, not one: the pool checks a connection
    before lending it and replaces a broken one, so a Postgres restart costs
    one failed question at most, not every question until the API restarts.
    It also lets two threads' questions use Postgres at the same time.
    A question waits at most `connect_timeout_s` for a connection."""
    # The same connection options as PostgresSaver.from_conn_string, which
    # cannot take a serializer.
    options = {"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}
    # The pool opens without waiting for Postgres; it keeps trying to connect.
    with ConnectionPool(
        settings.postgres_url.get_secret_value(),
        kwargs=options,
        min_size=1,
        max_size=4,
        check=ConnectionPool.check_connection,
        timeout=connect_timeout_s,
    ) as pool:
        saver = LazyPostgresSaver(pool, serde=JsonPlusSerializer(allowed_msgpack_modules=SAVED_TYPES))
        try:
            saver.ensure_tables()
        except psycopg.OperationalError as error:
            log.warning("postgres_not_ready", detail="the memory tables will be created later", error=str(error))
        yield saver


def ping_postgres(saver: LazyPostgresSaver, timeout_s: float = 2) -> None:
    """Raise unless Postgres answers within `timeout_s`, on a connection from
    the saver's pool (the API's /health: a probe must get a quick answer).
    The first time it answers, the tables are created."""
    pool = cast(ConnectionPool, saver.conn)  # open_checkpointer always gives the saver a pool
    with pool.connection(timeout=timeout_s) as conn:
        conn.execute("SELECT 1")
    saver.ensure_tables()
