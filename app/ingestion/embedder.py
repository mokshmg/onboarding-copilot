"""Turn texts into embedding vectors with the OpenAI API, retrying transient errors."""

import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import openai

from app.core.config import Settings

# Worth retrying: rate limits, server errors, dropped connections and timeouts
# (APITimeoutError is a subclass of APIConnectionError; it is listed to be explicit).
_RETRYABLE = (
    openai.RateLimitError,
    openai.InternalServerError,
    openai.APIConnectionError,
    openai.APITimeoutError,
)


class EmbeddingError(Exception):
    """The API returned something other than one vector per input text."""


class EmbeddingDimensionError(EmbeddingError):
    """A vector does not have the configured number of dimensions."""


class EmbeddingsAPI(Protocol):
    def create(self, *, model: str, input: list[str]) -> Any: ...


class EmbeddingClient(Protocol):
    """The part of `openai.OpenAI` the embedder uses, so tests can pass a fake."""

    @property
    def embeddings(self) -> EmbeddingsAPI: ...


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    total_tokens: int


@dataclass
class Embedder:
    client: EmbeddingClient
    model: str
    dim: int
    batch_size: int
    max_attempts: int
    backoff_base_seconds: float
    sleep: Callable[[float], None] = time.sleep
    rand: Callable[[], float] = random.random

    def embed(self, texts: Sequence[str]) -> EmbeddingResult:
        """Return one vector per text, in order, and the tokens used."""
        vectors: list[list[float]] = []
        tokens = 0
        for start in range(0, len(texts), self.batch_size):
            batch = list(texts[start : start + self.batch_size])
            response = self._create_with_retry(batch)
            vectors += self._vectors(response, len(batch))
            tokens += response.usage.total_tokens
        return EmbeddingResult(vectors, tokens)

    def _create_with_retry(self, batch: list[str]) -> Any:
        for attempt in range(self.max_attempts):
            try:
                return self.client.embeddings.create(model=self.model, input=batch)
            except _RETRYABLE as error:
                if attempt == self.max_attempts - 1 or _is_out_of_credit(error):
                    raise
                self.sleep(self._backoff(attempt))
        raise AssertionError("unreachable: max_attempts is at least 1")

    def _backoff(self, attempt: int) -> float:
        """Exponential backoff with full jitter: random in [0, base * 2**attempt)."""
        return self.rand() * self.backoff_base_seconds * 2**attempt

    def _vectors(self, response: Any, expected: int) -> list[list[float]]:
        items = sorted(response.data, key=lambda item: item.index)
        if len(items) != expected:
            raise EmbeddingError(f"expected {expected} vectors, got {len(items)}")
        for item in items:
            if len(item.embedding) != self.dim:
                raise EmbeddingDimensionError(
                    f"expected {self.dim} dimensions, got {len(item.embedding)} "
                    f"(model {self.model!r}; check EMBEDDING_DIM)"
                )
        return [list(item.embedding) for item in items]


def _is_out_of_credit(error: Exception) -> bool:
    """A 429 for an empty account: waiting will not help."""
    return getattr(error, "code", None) == "insufficient_quota"


def build_embedder(settings: Settings) -> Embedder:
    """Return an embedder for the real API.

    The SDK's own retries are turned off, so they do not stack with ours.
    """
    client = openai.OpenAI(api_key=settings.openai_api_key.get_secret_value(), max_retries=0)
    return Embedder(
        client=client,
        model=settings.embedding_model,
        dim=settings.embedding_dim,
        batch_size=settings.embedding_batch_size,
        max_attempts=settings.embedding_max_attempts,
        backoff_base_seconds=settings.embedding_backoff_base_seconds,
    )
