from types import SimpleNamespace

import openai
import pytest

from app.ingestion.embedder import Embedder, EmbeddingDimensionError, EmbeddingError
from tests.ingestion.fakes import FakeClient, status_error, timeout_error


def make_embedder(client: FakeClient, dim: int = 3, sleeps: list[float] | None = None) -> Embedder:
    return Embedder(
        client=client,
        model="fake-model",
        dim=dim,
        batch_size=2,
        max_attempts=3,
        backoff_base_seconds=1.0,
        sleep=(sleeps if sleeps is not None else []).append,
        rand=lambda: 0.5,
    )


def test_embed_batches_and_keeps_input_order() -> None:
    client = FakeClient(dim=3)
    result = make_embedder(client).embed(["a", "bb", "ccc"])
    assert client.embeddings.calls == [["a", "bb"], ["ccc"]]
    assert result.vectors == [[1.0] * 3, [2.0] * 3, [3.0] * 3]
    assert result.total_tokens == 30


def test_embed_nothing_makes_no_call() -> None:
    client = FakeClient(dim=3)
    assert make_embedder(client).embed([]).vectors == []
    assert client.embeddings.calls == []


def test_wrong_dimension_raises() -> None:
    with pytest.raises(EmbeddingDimensionError, match="expected 1536 dimensions, got 3"):
        make_embedder(FakeClient(dim=3), dim=1536).embed(["a"])


def test_missing_vector_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient(dim=3)
    empty = SimpleNamespace(data=[], usage=SimpleNamespace(total_tokens=0))
    monkeypatch.setattr(client.embeddings, "create", lambda **_: empty)
    with pytest.raises(EmbeddingError, match="expected 1 vectors, got 0"):
        make_embedder(client).embed(["a"])


@pytest.mark.parametrize(
    "error",
    [status_error(429), status_error(500), status_error(503), timeout_error()],
    ids=["429", "500", "503", "timeout"],
)
def test_transient_error_is_retried_with_backoff(error: Exception) -> None:
    sleeps: list[float] = []
    client = FakeClient(dim=3, errors=[error, error])
    result = make_embedder(client, sleeps=sleeps).embed(["a"])
    assert result.vectors == [[1.0] * 3]
    assert len(client.embeddings.calls) == 3
    assert sleeps == [0.5, 1.0]  # rand() * base * 2**attempt


def test_gives_up_after_max_attempts() -> None:
    client = FakeClient(dim=3, errors=[status_error(429)] * 3)
    with pytest.raises(openai.RateLimitError):
        make_embedder(client).embed(["a"])
    assert len(client.embeddings.calls) == 3


@pytest.mark.parametrize(
    "error",
    [status_error(429, code="insufficient_quota"), status_error(400)],
    ids=["out-of-credit", "bad-request"],
)
def test_permanent_error_is_not_retried(error: Exception) -> None:
    client = FakeClient(dim=3, errors=[error])
    with pytest.raises(type(error)):
        make_embedder(client).embed(["a"])
    assert len(client.embeddings.calls) == 1
