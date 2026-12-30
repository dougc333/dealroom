"""Chat settings: the limits of one question (spec 9.1), read from the environment or .env."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class ChatSettings(BaseSettings):
    """Steps of the agent loop and seconds per question (agent_timeout_s <-
    AGENT_TIMEOUT_S). The timeout also bounds each OpenAI call, so one hung
    call cannot outlast the question."""

    # Same .env as the global settings; every other variable in it is ignored.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    agent_recursion_limit: int = 12
    agent_timeout_s: float = 60


# The spec defaults, built without reading the environment: the limits tests
# pass, so a developer's .env cannot change them.
DEFAULT_LIMITS = ChatSettings.model_construct()


@lru_cache
def get_chat_settings() -> ChatSettings:
    """Return the chat settings; .env is read on the first call only (cached)."""
    return ChatSettings()
