"""Load source PDFs as one record per page, with tables separated from the text."""

import csv
from pathlib import Path

import pymupdf

from app.ingestion.models import PageRecord
from app.ingestion.tables import table_to_lines


def load_titles(sources_csv: Path) -> dict[str, str]:
    """Return document titles keyed by filename."""
    with sources_csv.open(encoding="utf-8", newline="") as f:
        return {row["filename"].strip(): row["title"].strip() for row in csv.DictReader(f)}


def load_document(pdf_path: Path, titles: dict[str, str]) -> list[PageRecord]:
    """Return one record per page, including blank pages (the cleaner drops those)."""
    title = titles.get(pdf_path.name)
    if not title:
        raise ValueError(f"no title for {pdf_path.name!r}; add it to the sources CSV")
    with pymupdf.open(pdf_path) as doc:
        records = []
        for number, page in enumerate(doc, start=1):
            text, tables = extract_page(page)
            records.append(
                PageRecord(
                    doc_id=pdf_path.stem,
                    filename=pdf_path.name,
                    title=title,
                    page_number=number,
                    text=text,
                    tables=tables,
                )
            )
        return records


def extract_page(page: pymupdf.Page) -> tuple[str, list[str]]:
    """Return the text outside tables, and the tables as row-lines."""
    # A single row or column is usually a decorative box, so leave it in the text.
    tables = [t for t in page.find_tables().tables if t.row_count > 1 and t.col_count > 1]
    text = _text_outside(page, [pymupdf.Rect(table.bbox) for table in tables])
    return text, [line for table in tables for line in table_to_lines(table.extract())]


def _text_outside(page: pymupdf.Page, areas: list[pymupdf.Rect]) -> str:
    """Return the page text, skipping lines whose centre lies inside one of the areas."""
    kept = []
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block["lines"]:
            box = pymupdf.Rect(line["bbox"])
            centre = pymupdf.Point((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)
            if not any(centre in area for area in areas):
                kept.append("".join(span["text"] for span in line["spans"]))
    return "\n".join(kept)
