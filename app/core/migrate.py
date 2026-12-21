"""Apply the SQL files in migrations/ that have not been applied yet, in name order.

Usage:
    uv run python -m app.core.migrate
"""

import sys
from pathlib import Path

import psycopg

from app.core.config import get_settings
from app.core.db import connect

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"

_CREATE_LEDGER = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
)
"""


def apply_migrations(conn: psycopg.Connection, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations and return their names; each runs in its own transaction."""
    # Every statement runs inside a transaction() block: a statement outside one would open
    # an implicit transaction and turn the blocks below into savepoints that never commit.
    with conn.transaction():
        conn.execute(_CREATE_LEDGER)
        applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    pending = [p for p in sorted(migrations_dir.glob("*.sql")) if p.name not in applied]
    for path in pending:
        # The file and its ledger row commit together, so a failed file leaves no trace.
        with conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,))
    return [path.name for path in pending]


def main() -> int:
    """Run the command and return its exit code."""
    try:
        with connect(get_settings().database_url, vectors=False) as conn:
            applied = apply_migrations(conn)
    except psycopg.Error as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("\n".join(f"applied {name}" for name in applied) or "database is up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
