"""OpenArch reads only its own variables (OPENARCH_*), and hides its password."""

from contract_graphrag.config import Settings
from contract_graphrag.openarch.config import OpenArchSettings


def test_reads_openarch_variables_and_hides_the_password(monkeypatch):
    monkeypatch.setenv("OPENARCH_URL", "http://openarch.test")
    monkeypatch.setenv("OPENARCH_USER", "admin")
    monkeypatch.setenv("OPENARCH_PASSWORD", "s3cret")
    # _env_file=None: the test must not read the developer's .env.
    settings = OpenArchSettings(_env_file=None)
    assert settings.openarch_url == "http://openarch.test"
    assert settings.openarch_user == "admin"
    assert "s3cret" not in repr(settings)
    assert settings.openarch_password.get_secret_value() == "s3cret"


def test_global_settings_load_without_openarch(monkeypatch):
    for name in ("OPENARCH_URL", "OPENARCH_USER", "OPENARCH_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None, openai_api_key="k")
    assert not hasattr(settings, "openarch_url")
