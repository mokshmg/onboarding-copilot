"""Write chunks to Postgres, embedding only content that is not stored yet."""

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import psycopg
from pgvector import Vector

from app.ingestion.embedder import Embedder
from app.ingestion.models import Chunk

# Column names come from the Chunk model, never from input, so building SQL from them is safe.
_COLUMNS = [*Chunk.model_fields, "content_hash", "embedding"]
# Compared to decide whether an existing row really changed. The embedding is left out
# because it follows from content_hash.
_COMPARED = [column for column in _COLUMNS if column not in ("chunk_id", "embedding")]

_UPSERT = f"""
INSERT INTO chunks ({", ".join(_COLUMNS)})
VALUES ({", ".join(f"%({column})s" for column in _COLUMNS)})
ON CONFLICT (chunk_id) DO UPDATE SET
    {", ".join(f"{column} = EXCLUDED.{column}" for column in _COLUMNS[1:])},
    updated_at = now()
WHERE ({", ".join(f"chunks.{c}" for c in _COMPARED)})
    IS DISTINCT FROM ({", ".join(f"EXCLUDED.{c}" for c in _COMPARED)})
"""


class SchemaError(Exception):
    """The chunks table is missing or does not match the settings."""


@dataclass
class SyncReport:
    found: int = 0
    embedded: int = 0
    skipped: int = 0  # unchanged content: the stored embedding was reused
    deleted: int = 0
    tokens: int = 0

    def add(self, other: "SyncReport") -> None:
        self.found += other.found
        self.embedded += other.embedded
        self.skipped += other.skipped
        self.deleted += other.deleted
        self.tokens += other.tokens


def content_hash(chunk: Chunk, model: str) -> str:
    """Hash what the embedding depends on, so a new model means new embeddings."""
    return hashlib.sha256(f"{model}\n{chunk.embedding_text}".encode()).hexdigest()


def check_schema(conn: psycopg.Connection, dim: int) -> None:
    """Raise SchemaError unless the chunks table exists with `dim`-dimensional vectors."""
    with conn.transaction():
        # For a vector column, atttypmod holds the declared number of dimensions.
        row = conn.execute(
            "SELECT atttypmod FROM pg_attribute"
            " WHERE attrelid = to_regclass('chunks') AND attname = 'embedding'"
        ).fetchone()
    if row is None:
        raise SchemaError("table 'chunks' not found: run `uv run python -m app.core.migrate`")
    if row[0] != dim:
        raise SchemaError(
            f"chunks.embedding has {row[0]} dimensions but EMBEDDING_DIM is {dim}: "
            "add a migration or change the setting"
        )


def sync_chunks(
    conn: psycopg.Connection, chunks: Iterable[Chunk], embedder: Embedder
) -> SyncReport:
    """Sync every document in `chunks`; each document commits on its own."""
    # Group with a dict, not itertools.groupby: if a document's chunks were not adjacent,
    # syncing it in two parts would make the second part delete the first.
    by_doc: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        by_doc.setdefault(chunk.doc_id, []).append(chunk)
    report = SyncReport()
    for doc_id, doc_chunks in by_doc.items():
        report.add(sync_document(conn, doc_id, doc_chunks, embedder))
    return report


def sync_document(
    conn: psycopg.Connection, doc_id: str, chunks: Sequence[Chunk], embedder: Embedder
) -> SyncReport:
    """Make the stored rows of one document match `chunks`.

    Chunks whose content_hash is already stored for the document reuse that embedding,
    even if their chunk_id changed. Rows for chunks no longer produced are deleted.
    """
    hashes = [content_hash(chunk, embedder.model) for chunk in chunks]
    with conn.transaction():
        vectors = _stored_vectors(conn, doc_id, hashes)
    # Embed outside any transaction, so a slow API call holds no locks.
    texts = {h: chunk.embedding_text for h, chunk in zip(hashes, chunks, strict=True)}
    missing = [h for h in texts if h not in vectors]
    result = embedder.embed([texts[h] for h in missing])
    vectors.update(zip(missing, map(Vector, result.vectors), strict=True))

    rows = [
        {**chunk.model_dump(), "content_hash": h, "embedding": vectors[h]}
        for h, chunk in zip(hashes, chunks, strict=True)
    ]
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany(_UPSERT, rows)
        deleted = conn.execute(
            "DELETE FROM chunks WHERE doc_id = %s AND NOT (chunk_id = ANY(%s))",
            (doc_id, [chunk.chunk_id for chunk in chunks]),
        ).rowcount
    new_hashes = set(missing)
    embedded = sum(h in new_hashes for h in hashes)
    return SyncReport(
        found=len(chunks),
        embedded=embedded,
        skipped=len(chunks) - embedded,
        deleted=deleted,
        tokens=result.total_tokens,
    )


def _stored_vectors(conn: psycopg.Connection, doc_id: str, hashes: list[str]) -> dict[str, Vector]:
    rows = conn.execute(
        "SELECT DISTINCT ON (content_hash) content_hash, embedding FROM chunks"
        " WHERE doc_id = %s AND content_hash = ANY(%s)",
        (doc_id, hashes),
    )
    return dict(rows.fetchall())
