"""The limits per question belong to the chat: defaults from spec 9.1."""

from contract_graphrag.chat.config import ChatSettings
from contract_graphrag.config import Settings


def test_agent_limits_default_to_the_spec(monkeypatch):
    for name in ("AGENT_RECURSION_LIMIT", "AGENT_TIMEOUT_S"):
        monkeypatch.delenv(name, raising=False)
    # _env_file=None: the test must not read the developer's .env.
    settings = ChatSettings(_env_file=None)
    assert settings.agent_recursion_limit == 12
    assert settings.agent_timeout_s == 60


def test_reads_the_limits_from_the_environment(monkeypatch):
    monkeypatch.setenv("AGENT_RECURSION_LIMIT", "6")
    monkeypatch.setenv("AGENT_TIMEOUT_S", "7.5")
    settings = ChatSettings(_env_file=None)
    assert settings.agent_recursion_limit == 6
    assert settings.agent_timeout_s == 7.5


def test_global_settings_have_no_agent_limits():
    settings = Settings(_env_file=None, openai_api_key="k")
    assert not hasattr(settings, "agent_timeout_s")
    assert not hasattr(settings, "agent_recursion_limit")
