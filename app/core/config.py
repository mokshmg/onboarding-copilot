from functools import lru_cache
from pathlib import Path
from typing import Self

from pydantic import BaseModel, Field, SecretStr, model_validator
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
    # Only for DB tests; they refuse to run against database_url.
    test_database_url: str | None = None
    openai_api_key: SecretStr

    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = Field(default=1536, gt=0)
    embedding_batch_size: int = Field(default=64, gt=0)
    embedding_price_per_million_tokens: float = Field(default=0.02, ge=0)
    embedding_max_attempts: int = Field(default=5, ge=1)
    embedding_backoff_base_seconds: float = Field(default=1.0, ge=0)

    symbol_rules: list[SymbolRule] = DEFAULT_SYMBOL_RULES
    repeated_line_threshold: float = Field(default=0.6, gt=0, le=1)
    repeated_line_edge_lines: int = Field(default=3, ge=1)

    sources_csv: Path = Path("data/sources.csv")
    chunk_target_chars: int = Field(default=1600, gt=0)
    chunk_max_chars: int = Field(default=2000, gt=0)
    chunk_overlap_chars: int = Field(default=200, ge=0)

    @model_validator(mode="after")
    def check_chunk_sizes(self) -> Self:
        """Reject sizes that would stop the chunker from moving forward."""
        if self.chunk_target_chars > self.chunk_max_chars:
            raise ValueError("chunk_target_chars must not exceed chunk_max_chars")
        if self.chunk_overlap_chars * 2 >= self.chunk_target_chars:
            raise ValueError("chunk_overlap_chars must be less than half of chunk_target_chars")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the settings, built once and reused on every later call."""
    return Settings()
