from functools import lru_cache

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class SymbolRule(BaseModel):
    """A regex replacement for a symbol that PDF extraction decodes wrongly."""

    pattern: str
    replacement: str


# Some PDF fonts map the rupee sign to a backtick, e.g. "`5,500".
DEFAULT_SYMBOL_RULES = [SymbolRule(pattern=r"`(?=\s?\d)", replacement="₹")]


class Settings(BaseSettings):
    """Application settings, loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    openai_api_key: SecretStr

    symbol_rules: list[SymbolRule] = DEFAULT_SYMBOL_RULES
    repeated_line_threshold: float = Field(default=0.6, gt=0, le=1)
    repeated_line_edge_lines: int = Field(default=3, ge=1)


@lru_cache
def get_settings() -> Settings:
    """Return the settings, built once and reused on every later call."""
    return Settings()
