"""Fixtures for tests that need Postgres.

They use TEST_DATABASE_URL only, are skipped if it is unset or unreachable, and fail
if it could be the dev database.
"""

from collections.abc import Iterator

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict
from pydantic import ValidationError

from app.core.config import Settings
from app.core.db import connect
from app.core.migrate import apply_migrations


def _target(url: str) -> tuple[str, str, str]:
    info = conninfo_to_dict(url)
    return str(info.get("host", "")), str(info.get("port", "5432")), str(info.get("dbname", ""))


@pytest.fixture(scope="session")
def test_database_url() -> str:
    try:
        settings = Settings()
    except ValidationError:
        pytest.skip("settings are incomplete (DATABASE_URL / OPENAI_API_KEY)")
    url = settings.test_database_url
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    target = _target(url)
    if not target[2].endswith("_test") or target == _target(settings.database_url):
        pytest.fail(f"refusing to test against {target}: name must end in _test, not be the dev DB")
    try:
        connect(url, vectors=False).close()
    except psycopg.OperationalError as error:
        pytest.skip(f"test database unreachable: {error}")
    return url


@pytest.fixture
def empty_db(test_database_url: str) -> str:
    """Return the test database URL after dropping every table the migrations create."""
    with connect(test_database_url, vectors=False) as conn:
        conn.execute("DROP TABLE IF EXISTS chunks, schema_migrations")
    return test_database_url


@pytest.fixture
def db(empty_db: str) -> Iterator[psycopg.Connection]:
    """Yield a connection to a freshly migrated, empty test database."""
    with connect(empty_db, vectors=False) as conn:
        apply_migrations(conn)
    with connect(empty_db) as conn:
        yield conn
