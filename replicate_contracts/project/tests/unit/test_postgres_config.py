"""Postgres reads only POSTGRES_URL; the API's memory cannot work without it."""

import pytest
from pydantic import ValidationError

from contract_graphrag.config import Settings
from contract_graphrag.database import PostgresSettings

URL = "postgresql://graphrag:s3cret@localhost:5432/graphrag"


def test_reads_the_url_and_hides_the_password(monkeypatch):
    monkeypatch.setenv("POSTGRES_URL", URL)
    # _env_file=None: the test must not read the developer's .env.
    settings = PostgresSettings(_env_file=None)
    # The URL carries the password: printing the settings must not show it.
    assert "s3cret" not in repr(settings)
    assert settings.postgres_url.get_secret_value() == URL


def test_without_the_url_it_fails_at_once(monkeypatch):
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    with pytest.raises(ValidationError, match="postgres_url"):
        PostgresSettings(_env_file=None)


def test_global_settings_have_no_postgres_url():
    assert not hasattr(Settings(_env_file=None, openai_api_key="k"), "postgres_url")
