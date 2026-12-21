"""Load, clean and chunk a folder of PDFs, then print a summary.

Usage:
    uv run python -m app.ingestion.ingest data/raw
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

import pymupdf

from app.core.config import Settings, get_settings
from app.ingestion.chunker import chunk_document
from app.ingestion.cleaner import clean_document
from app.ingestion.loader import load_document, load_sources
from app.ingestion.models import Chunk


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
    parser = argparse.ArgumentParser(description="Load, clean and chunk a folder of PDFs.")
    parser.add_argument("pdf_dir", type=Path, help="folder containing the source PDFs")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # the Windows console may not handle "₹"
    pymupdf.no_recommend_layout()  # hide the advert for an optional package
    try:
        chunks = ingest_folder(args.pdf_dir, get_settings())
    except (ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(format_summary(chunks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
