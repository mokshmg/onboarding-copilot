"""Postgres connections."""

import psycopg
from pgvector.psycopg import register_vector


def connect(url: str, *, vectors: bool = True) -> psycopg.Connection:
    """Open a connection; with `vectors`, the pgvector type is adapted to and from Python.

    Use `vectors=False` before the vector extension exists (the migration creates it).
    """
    conn = psycopg.connect(url)
    if vectors:
        register_vector(conn)
    return conn
