"""Load source PDFs as one record per page, with tables separated from the text."""

import csv
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from pydantic import ValidationError

from app.ingestion.models import HEADING_MARK, PageRecord, SourceInfo
from app.ingestion.tables import table_to_lines

_MAX_HEADING_CHARS = 120


@dataclass(frozen=True)
class _Line:
    """One extracted text line with its position and weight."""

    text: str
    box: pymupdf.Rect
    bold: bool


def load_sources(sources_csv: Path) -> dict[str, SourceInfo]:
    """Return document metadata keyed by filename; a bad row raises ValueError."""
    with sources_csv.open(encoding="utf-8", newline="") as f:
        return dict(_parse_source_row(row) for row in csv.DictReader(f))


def _parse_source_row(row: dict[str, str]) -> tuple[str, SourceInfo]:
    """Validate one CSV row, naming the file in the error if it is invalid."""
    values = {column: (value or "").strip() for column, value in row.items()}
    filename = values.pop("filename", "")
    try:
        return filename, SourceInfo.model_validate(values)
    except ValidationError as error:
        raise ValueError(f"invalid sources row for {filename!r}: {error}") from error


def load_document(pdf_path: Path, sources: dict[str, SourceInfo]) -> list[PageRecord]:
    """Return one record per page, including blank pages (the cleaner drops those)."""
    source = sources.get(pdf_path.name)
    if source is None:
        raise ValueError(f"{pdf_path.name!r} is not listed in the sources CSV")
    with pymupdf.open(pdf_path) as doc:
        records = []
        for number, page in enumerate(doc, start=1):
            text, tables = extract_page(page)
            records.append(
                PageRecord(
                    doc_id=pdf_path.stem,
                    filename=pdf_path.name,
                    title=source.title,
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
    """Return the page text without table areas, with heading lines marked."""
    lines = []
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block["lines"]:
            box = pymupdf.Rect(line["bbox"])
            if not any(_centre(box) in area for area in areas):
                text = "".join(span["text"] for span in line["spans"])
                lines.append(_Line(text, box, _is_bold(line["spans"])))
    return "\n".join(_mark_headings(lines))


def _centre(box: pymupdf.Rect) -> pymupdf.Point:
    return pymupdf.Point((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)


def _is_bold(spans: list[dict]) -> bool:
    """Return True if all visible text is bold (by font flag or font name)."""
    visible = [span for span in spans if span["text"].strip()]
    return bool(visible) and all(
        span["flags"] & pymupdf.TEXT_FONT_BOLD or "bold" in span["font"].lower() for span in visible
    )


def _mark_headings(lines: list[_Line]) -> list[str]:
    """Prefix headings with HEADING_MARK, joining a heading that wraps over several lines."""
    result: list[str] = []
    previous_was_heading = False
    for line in lines:
        text = " ".join(line.text.split())
        if not _is_heading(line, lines):
            result.append(line.text)
            # Whitespace-only lines do not separate the two halves of a wrapped heading.
            previous_was_heading = previous_was_heading and not text
            continue
        if previous_was_heading and _continues_heading(result, text):
            while not result[-1].strip():
                result.pop()
            result[-1] = f"{result[-1]} {text}"
        elif text[0].islower():
            result.append(line.text)  # a stray bold word from the middle of a sentence
            previous_was_heading = False
            continue
        else:
            result.append(f"{HEADING_MARK}{text}")
        previous_was_heading = True
    return result


def _is_heading(line: _Line, lines: list[_Line]) -> bool:
    """A heading is a short bold line with letters, alone on its row, not ending a sentence."""
    text = line.text.strip()
    if not line.bold or len(text) > _MAX_HEADING_CHARS or text.endswith((".", ";")):
        return False
    if not any(char.isalpha() for char in text):
        return False
    middle = _centre(line.box).y
    return not any(
        other is not line
        and not other.bold
        and other.text.strip()
        and other.box.y0 < middle < other.box.y1
        for other in lines
    )


def _continues_heading(result: list[str], text: str) -> bool:
    """Return True if the last heading is clearly unfinished, or `text` reads on from it."""
    heading = next(line for line in reversed(result) if line.strip())
    unfinished = heading.count("(") > heading.count(")") or heading.endswith((",", "-", "&", "/"))
    return unfinished or text[0].islower() or text[0] == "("
