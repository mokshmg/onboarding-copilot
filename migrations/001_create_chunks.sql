-- One row per chunk produced by the ingestion pipeline.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE chunks (
    chunk_id       text PRIMARY KEY,
    doc_id         text NOT NULL,
    filename       text NOT NULL,
    title          text NOT NULL,
    doc_code       text NOT NULL,
    publisher      text NOT NULL,
    doc_type       text NOT NULL,
    department     text NOT NULL,
    access_level   text NOT NULL CHECK (access_level IN ('public', 'internal')),
    version        text NOT NULL,
    effective_date date NOT NULL,
    section        text NOT NULL,
    page_start     integer NOT NULL CHECK (page_start >= 1),
    page_end       integer NOT NULL CHECK (page_end >= page_start),
    chunk_type     text NOT NULL CHECK (chunk_type IN ('text', 'table')),
    text           text NOT NULL,
    embedding_text text NOT NULL,
    -- sha256 of the embedding model and embedding_text: equal hash, reusable embedding.
    content_hash   text NOT NULL,
    -- Must match EMBEDDING_DIM; the ingest command checks this before it starts.
    embedding      vector(1536) NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX chunks_embedding_hnsw_idx ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX chunks_doc_id_idx ON chunks (doc_id);
CREATE INDEX chunks_access_level_idx ON chunks (access_level);
