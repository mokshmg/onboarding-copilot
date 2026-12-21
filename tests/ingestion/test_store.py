import hashlib
from datetime import date

import psycopg
import pytest

from app.ingestion.embedder import Embedder, EmbeddingDimensionError
from app.ingestion.models import Chunk
from app.ingestion.store import SchemaError, check_schema, sync_chunks
from tests.ingestion.fakes import FakeClient

DIM = 1536  # must match migrations/001_create_chunks.sql


def make_chunk(doc_id: str, index: int, text: str, version: str = "1.0") -> Chunk:
    digest = hashlib.sha256(text.encode()).hexdigest()[:8]
    return Chunk(
        chunk_id=f"{doc_id}-{index:04d}-{digest}",
        doc_id=doc_id,
        filename=f"{doc_id}.pdf",
        title="Title",
        doc_code="CODE",
        publisher="Bank",
        doc_type="policy",
        department="retail",
        access_level="public",
        version=version,
        effective_date=date(2026, 10, 1),
        section="Section",
        page_start=1,
        page_end=1,
        chunk_type="text",
        text=text,
        embedding_text=f"Title\nSection\n{text}",
    )


def make_doc(doc_id: str, texts: list[str], version: str = "1.0") -> list[Chunk]:
    return [make_chunk(doc_id, i, text, version) for i, text in enumerate(texts)]


@pytest.fixture
def client() -> FakeClient:
    return FakeClient(dim=DIM)


def make_embedder(client: FakeClient) -> Embedder:
    return Embedder(
        client=client,
        model="fake-model",
        dim=DIM,
        batch_size=64,
        max_attempts=1,
        backoff_base_seconds=0.0,
    )


@pytest.fixture
def embedder(client: FakeClient) -> Embedder:
    return make_embedder(client)


def stored(db: psycopg.Connection) -> dict[str, str]:
    with db.transaction():
        return dict(db.execute("SELECT chunk_id, text FROM chunks").fetchall())


def test_second_run_embeds_nothing(db: psycopg.Connection, embedder: Embedder) -> None:
    chunks = make_doc("a", ["one", "two"]) + make_doc("b", ["three"])

    first = sync_chunks(db, chunks, embedder)
    second = sync_chunks(db, chunks, embedder)

    assert (first.found, first.embedded, first.skipped, first.tokens) == (3, 3, 0, 30)
    assert (second.found, second.embedded, second.skipped, second.deleted) == (3, 0, 3, 0)
    assert second.tokens == 0
    assert len(stored(db)) == 3


def test_changed_chunk_is_embedded_and_its_old_row_deleted(
    db: psycopg.Connection, embedder: Embedder, client: FakeClient
) -> None:
    sync_chunks(db, make_doc("a", ["one", "two"]), embedder)
    client.embeddings.calls.clear()

    report = sync_chunks(db, make_doc("a", ["one", "TWO"]), embedder)

    assert client.embeddings.embedded_texts == ["Title\nSection\nTWO"]
    assert (report.embedded, report.skipped, report.deleted) == (1, 1, 1)
    assert sorted(stored(db).values()) == ["TWO", "one"]


def test_renumbered_chunks_reuse_their_embeddings(
    db: psycopg.Connection, embedder: Embedder, client: FakeClient
) -> None:
    sync_chunks(db, make_doc("a", ["one", "two"]), embedder)
    client.embeddings.calls.clear()

    # A new first chunk shifts every chunk_id, but only "zero" is new content.
    report = sync_chunks(db, make_doc("a", ["zero", "one", "two"]), embedder)

    assert client.embeddings.embedded_texts == ["Title\nSection\nzero"]
    assert (report.embedded, report.skipped, report.deleted) == (1, 2, 2)
    assert set(stored(db)) == {c.chunk_id for c in make_doc("a", ["zero", "one", "two"])}


def test_removed_chunks_are_deleted_only_in_their_document(
    db: psycopg.Connection, embedder: Embedder
) -> None:
    sync_chunks(db, make_doc("a", ["one", "two"]) + make_doc("b", ["three"]), embedder)

    report = sync_chunks(db, make_doc("a", ["one"]), embedder)

    assert report.deleted == 1
    assert sorted(stored(db).values()) == ["one", "three"]


def test_metadata_change_updates_rows_without_embedding(
    db: psycopg.Connection, embedder: Embedder
) -> None:
    sync_chunks(db, make_doc("a", ["one"]), embedder)
    with db.transaction():
        db.execute("UPDATE chunks SET updated_at = now() - interval '1 day'")

    report = sync_chunks(db, make_doc("a", ["one"], version="2.0"), embedder)

    assert report.embedded == 0
    with db.transaction():
        version, fresh = db.execute(
            "SELECT version, updated_at > now() - interval '1 hour' FROM chunks"
        ).fetchone()
    assert (version, fresh) == ("2.0", True)


def test_unchanged_rows_keep_their_updated_at(db: psycopg.Connection, embedder: Embedder) -> None:
    sync_chunks(db, make_doc("a", ["one"]), embedder)
    with db.transaction():
        db.execute("UPDATE chunks SET updated_at = '2026-01-01'")

    sync_chunks(db, make_doc("a", ["one"]), embedder)

    with db.transaction():
        (updated_at,) = db.execute("SELECT updated_at::date FROM chunks").fetchone()
    assert updated_at == date(2026, 1, 1)


def test_wrong_dimension_writes_nothing(db: psycopg.Connection) -> None:
    embedder = make_embedder(FakeClient(dim=3))
    with pytest.raises(EmbeddingDimensionError):
        sync_chunks(db, make_doc("a", ["one"]), embedder)
    assert stored(db) == {}


def test_check_schema(db: psycopg.Connection) -> None:
    check_schema(db, DIM)
    with pytest.raises(SchemaError, match="1536 dimensions but EMBEDDING_DIM is 3072"):
        check_schema(db, 3072)


def test_check_schema_without_the_table(empty_db: str) -> None:
    with psycopg.connect(empty_db) as conn, pytest.raises(SchemaError, match="migrate"):
        check_schema(conn, DIM)
