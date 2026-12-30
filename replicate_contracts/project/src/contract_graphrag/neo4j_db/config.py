"""Neo4j settings: only the NEO4J_* variables, read from the environment or .env."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Neo4jSettings(BaseSettings):
    """Where the knowledge graph answers (neo4j_uri <- NEO4J_URI). Bolt is the
    driver's protocol; the password must match the one the Neo4j volume was
    created with."""

    # Same .env as the global settings; every other variable in it is ignored.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr
    # Limit per query of the tools (phase 7): a stuck query fails, it does
    # not hold the question.
    neo4j_query_timeout_s: float = 10


@lru_cache
def get_neo4j_settings() -> Neo4jSettings:
    """Return the Neo4j settings; .env is read on the first call only (cached)."""
    return Neo4jSettings()
