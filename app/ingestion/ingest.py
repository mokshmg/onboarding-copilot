"""Load, clean, chunk, embed and store a folder of PDFs, then print what changed.

Usage:
    uv run python -m app.ingestion.ingest data/raw
    uv run python -m app.ingestion.ingest data/raw --verbose   # plus per-document counts
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

import openai
import psycopg
import pymupdf
from pgvector.psycopg import register_vector

from app.core.config import Settings, get_settings
from app.core.db import connect
from app.ingestion.chunker import chunk_document
from app.ingestion.cleaner import clean_document
from app.ingestion.embedder import EmbeddingError, build_embedder
from app.ingestion.loader import load_document, load_sources
from app.ingestion.models import Chunk
from app.ingestion.store import SchemaError, SyncReport, check_schema, sync_chunks

# Errors reported as one line instead of a traceback.
_EXPECTED_ERRORS = (
    ValueError,
    OSError,
    psycopg.Error,
    openai.OpenAIError,
    EmbeddingError,
    SchemaError,
)


def ingest_folder(pdf_dir: Path, settings: Settings) -> list[Chunk]:
    """Return the chunks of every PDF in the folder, in filename order."""
    pdf_paths = sorted(pdf_dir.glob("*.pdf"))
    if not pdf_paths:
        raise ValueError(f"no PDF files found in {pdf_dir}")
    sources = load_sources(settings.sources_csv)
    chunks: list[Chunk] = []
    for pdf_path in pdf_paths:
        pages = clean_document(
            load_document(pdf_path, sources),
            symbol_rules=settings.symbol_rules,
            repeated_line_threshold=settings.repeated_line_threshold,
            edge_lines=settings.repeated_line_edge_lines,
        )
        chunks += chunk_document(
            pages,
            sources[pdf_path.name],
            target_chars=settings.chunk_target_chars,
            max_chars=settings.chunk_max_chars,
            overlap_chars=settings.chunk_overlap_chars,
        )
    return chunks


def store_chunks(chunks: list[Chunk], settings: Settings) -> SyncReport:
    """Embed new or changed chunks and write them all to the database."""
    # Check the schema before adapting the vector type: on a database that was never
    # migrated, the type does not exist and the hint to migrate would be lost.
    with connect(settings.database_url, vectors=False) as conn:
        check_schema(conn, settings.embedding_dim)
        register_vector(conn)
        return sync_chunks(conn, chunks, build_embedder(settings))


def format_report(report: SyncReport, price_per_million_tokens: float) -> str:
    """Return what the sync did and what the embedding calls cost."""
    cost = report.tokens / 1_000_000 * price_per_million_tokens
    return "\n".join(
        [
            f"Chunks found: {report.found}",
            f"Embedded: {report.embedded}",
            f"Skipped (unchanged): {report.skipped}",
            f"Deleted: {report.deleted}",
            f"Total tokens: {report.tokens:,}",
            f"Estimated cost: ${cost:.4f}",
        ]
    )


def format_summary(chunks: list[Chunk]) -> str:
    """Return the chunk counts and one sample chunk of each type."""
    counts = Counter((chunk.filename, chunk.chunk_type) for chunk in chunks)
    lines = [f"Total chunks: {len(chunks)}", "", "Chunks per document:"]
    for filename in dict.fromkeys(chunk.filename for chunk in chunks):
        text, table = counts[filename, "text"], counts[filename, "table"]
        lines.append(f"  {filename}: {text + table} ({text} text, {table} table)")
    for chunk_type in ("text", "table"):
        matching = [chunk for chunk in chunks if chunk.chunk_type == chunk_type]
        if matching:
            # The middle chunk is more typical than the first, which is often a title page.
            sample = matching[len(matching) // 2]
            lines += ["", f"Sample {chunk_type} chunk:", sample.model_dump_json(indent=2)]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Run the command and return its exit code."""
    parser = argparse.ArgumentParser(description="Ingest a folder of PDFs into the database.")
    parser.add_argument("pdf_dir", type=Path, help="folder containing the source PDFs")
    parser.add_argument(
        "--verbose", action="store_true", help="also print per-document counts and sample chunks"
    )
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # the Windows console may not handle "₹"
    pymupdf.no_recommend_layout()  # hide the advert for an optional package
    settings = get_settings()
    try:
        chunks = ingest_folder(args.pdf_dir, settings)
        report = store_chunks(chunks, settings)
    except _EXPECTED_ERRORS as error:
        print(f"error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    if args.verbose:
        print(format_summary(chunks), end="\n\n")
    print(format_report(report, settings.embedding_price_per_million_tokens))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
