"""A fake OpenAI client, so tests never call the real API."""

from types import SimpleNamespace

import httpx2
import openai

_REQUEST = httpx2.Request("POST", "https://api.example/v1/embeddings")


def status_error(status: int, code: str | None = None) -> openai.APIStatusError:
    """Build the error the SDK raises for an HTTP status, e.g. 429 -> RateLimitError."""
    response = httpx2.Response(status, request=_REQUEST)
    body = {"code": code, "message": "fake"} if code else None
    error_class = {429: openai.RateLimitError, 400: openai.BadRequestError}.get(
        status, openai.InternalServerError
    )
    return error_class("fake error", response=response, body=body)


def timeout_error() -> openai.APITimeoutError:
    return openai.APITimeoutError(request=_REQUEST)


class FakeEmbeddings:
    """Returns a vector per text (each value is the text length) and 10 tokens per text."""

    def __init__(self, dim: int, errors: list[Exception] | None = None) -> None:
        self.dim = dim
        self.errors = list(errors or [])  # raised, in order, before any response
        self.calls: list[list[str]] = []

    def create(self, *, model: str, input: list[str]) -> SimpleNamespace:
        self.calls.append(list(input))
        if self.errors:
            raise self.errors.pop(0)
        # Reversed, to check the embedder puts vectors back in input order.
        data = [
            SimpleNamespace(index=i, embedding=[float(len(text))] * self.dim)
            for i, text in reversed(list(enumerate(input)))
        ]
        return SimpleNamespace(data=data, usage=SimpleNamespace(total_tokens=10 * len(input)))

    @property
    def embedded_texts(self) -> list[str]:
        """Every text sent, across calls that did not fail."""
        return [text for call in self.calls for text in call]


class FakeClient:
    def __init__(self, dim: int, errors: list[Exception] | None = None) -> None:
        self.embeddings = FakeEmbeddings(dim, errors)
