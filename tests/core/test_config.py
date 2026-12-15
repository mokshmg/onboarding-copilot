import pytest

from app.core.config import Settings


def test_settings_load_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")

    settings = Settings(_env_file=None)

    assert settings.database_url == "postgresql://user:pass@localhost:5432/test"
    assert settings.openai_api_key.get_secret_value() == "sk-test-key"


def test_api_key_is_hidden_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")

    settings = Settings(_env_file=None)

    assert "sk-test-key" not in repr(settings)


def test_symbol_rules_can_be_set_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    monkeypatch.setenv("SYMBOL_RULES", '[{"pattern": "~", "replacement": "₹"}]')

    settings = Settings(_env_file=None)

    assert [(rule.pattern, rule.replacement) for rule in settings.symbol_rules] == [("~", "₹")]


@pytest.mark.parametrize(
    ("name", "value"), [("CHUNK_TARGET_CHARS", "3000"), ("CHUNK_OVERLAP_CHARS", "800")]
)
def test_inconsistent_chunk_sizes_are_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError, match=name.lower()):
        Settings(_env_file=None)
