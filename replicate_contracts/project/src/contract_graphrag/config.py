"""Project settings, read from the environment or the .env file.

Keys and passwords live only in .env (ignored by Git), never in code.
Secret fields are SecretStr: printing them shows "**********", and the real
value is only read with .get_secret_value() where it is needed.
"""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field is filled from the variable with the same name in upper case
    (openai_api_key <- OPENAI_API_KEY). A field without a default is required:
    if it is missing, creating Settings fails at once with a clear message."""

    # Read .env from the current folder (the repository root); variables
    # read by other tools (POSTGRES_PASSWORD for Docker, LANGSMITH_*) are
    # ignored here.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: SecretStr
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1024  # the OpenArch index is fixed at 1024
    # Chat model that extracts graph facts from chunks (phase 2). Chosen at the
    # Task 4 review: it follows the structured output and accepts temperature=0.
    llm_model: str = "gpt-5.4-mini"


@lru_cache
def get_settings() -> Settings:
    """Return the settings; .env is read on the first call only (cached)."""
    return Settings()
