"""OpenArch settings: only the OPENARCH_* variables, read from the environment or .env."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class OpenArchSettings(BaseSettings):
    """Where OpenArch answers and how to log in (openarch_url <- OPENARCH_URL).
    Only the code that talks to OpenArch asks for these."""

    # Same .env as the global settings; every other variable in it is ignored.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openarch_url: str
    openarch_user: str
    openarch_password: SecretStr


@lru_cache
def get_openarch_settings() -> OpenArchSettings:
    """Return the OpenArch settings; .env is read on the first call only (cached)."""
    return OpenArchSettings()
