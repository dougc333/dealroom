"""Neo4j reads only its own variables (NEO4J_*), with today's defaults."""

from contract_graphrag.config import Settings
from contract_graphrag.neo4j_db.config import Neo4jSettings


def test_defaults_and_a_hidden_password(monkeypatch):
    for name in ("NEO4J_URI", "NEO4J_USER", "NEO4J_QUERY_TIMEOUT_S"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NEO4J_PASSWORD", "s3cret")
    # _env_file=None: the test must not read the developer's .env.
    settings = Neo4jSettings(_env_file=None)
    assert settings.neo4j_uri == "bolt://localhost:7687"
    assert settings.neo4j_user == "neo4j"
    assert settings.neo4j_query_timeout_s == 10
    assert "s3cret" not in repr(settings)
    assert settings.neo4j_password.get_secret_value() == "s3cret"


def test_global_settings_load_without_neo4j(monkeypatch):
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)
    settings = Settings(_env_file=None, openai_api_key="k")
    assert not hasattr(settings, "neo4j_password")
