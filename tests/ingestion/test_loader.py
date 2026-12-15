from pathlib import Path

import pymupdf
import pytest

from app.ingestion.loader import load_document, load_titles


@pytest.fixture
def pdf_path(tmp_path: Path) -> Path:
    """Build a PDF with a 2x2 table between two paragraphs, then a blank page."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Intro paragraph")
    for x in (50, 200, 350):
        page.draw_line((x, 100), (x, 160))
    for y in (100, 130, 160):
        page.draw_line((50, y), (350, y))
    for point, text in {
        (60, 120): "Service",
        (210, 120): "Charge",
        (60, 150): "Withdrawal",
        (210, 150): "Rs 21",
    }.items():
        page.insert_text(point, text)
    page.insert_text((50, 220), "Closing paragraph")
    doc.new_page()
    path = tmp_path / "fees.pdf"
    doc.save(path)
    doc.close()
    return path


def test_load_document_separates_tables_from_text(pdf_path: Path) -> None:
    first, second = load_document(pdf_path, {"fees.pdf": "Fee Schedule"})

    assert (first.doc_id, first.filename, first.title) == ("fees", "fees.pdf", "Fee Schedule")
    assert first.text.split("\n") == ["Intro paragraph", "Closing paragraph"]
    assert first.tables == ["Service: Withdrawal · Charge: Rs 21"]
    assert (second.page_number, second.text, second.tables) == (2, "", [])


def test_load_document_requires_a_title(pdf_path: Path) -> None:
    with pytest.raises(ValueError, match="no title for 'fees.pdf'"):
        load_document(pdf_path, {})


def test_load_titles_reads_sources_csv(tmp_path: Path) -> None:
    sources = tmp_path / "sources.csv"
    sources.write_text("filename,title\na.pdf,Bank A – Fees\n", encoding="utf-8")
    assert load_titles(sources) == {"a.pdf": "Bank A – Fees"}
