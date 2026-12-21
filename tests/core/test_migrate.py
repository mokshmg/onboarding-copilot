from pathlib import Path

import psycopg
import pytest

from app.core.db import connect
from app.core.migrate import apply_migrations


def test_migrations_create_chunks_once(empty_db: str) -> None:
    with connect(empty_db, vectors=False) as conn:
        assert apply_migrations(conn) == ["001_create_chunks.sql"]
        assert apply_migrations(conn) == []
        rows = conn.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'chunks'")
        indexes = {row[0] for row in rows}
    assert {"chunks_embedding_hnsw_idx", "chunks_doc_id_idx", "chunks_access_level_idx"} <= indexes


def test_a_failing_migration_leaves_no_trace(empty_db: str, tmp_path: Path) -> None:
    (tmp_path / "001_ok.sql").write_text("CREATE TABLE chunks (id int);", encoding="utf-8")
    bad_sql = "ALTER TABLE chunks ADD x int; SELEC 1;"  # the typo fails after the ALTER ran
    (tmp_path / "002_bad.sql").write_text(bad_sql, encoding="utf-8")
    with connect(empty_db, vectors=False) as conn:
        with pytest.raises(psycopg.errors.SyntaxError):
            apply_migrations(conn, tmp_path)
        conn.rollback()
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations")]
        columns = [
            row[0]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'chunks'"
            )
        ]
    assert (versions, columns) == (["001_ok.sql"], ["id"])
