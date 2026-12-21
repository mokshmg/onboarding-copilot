from datetime import date
from pathlib import Path

import pymupdf
import pytest

from app.ingestion.loader import extract_page, load_document, load_sources
from app.ingestion.models import SourceInfo

FEES_SOURCE = SourceInfo(
    title="Fee Schedule",
    doc_code="B-SOC",
    publisher="Bank",
    doc_type="fees",
    department="retail",
    access_level="public",
    version="1.0",
    effective_date=date(2026, 10, 1),
    source="test",
)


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
    first, second = load_document(pdf_path, {"fees.pdf": FEES_SOURCE})

    assert (first.doc_id, first.filename, first.title) == ("fees", "fees.pdf", "Fee Schedule")
    assert first.text.split("\n") == ["Intro paragraph", "Closing paragraph"]
    assert first.tables == ["Service: Withdrawal · Charge: Rs 21"]
    assert (second.page_number, second.text, second.tables) == (2, "", [])


def test_load_document_requires_a_listed_source(pdf_path: Path) -> None:
    with pytest.raises(ValueError, match="'fees.pdf' is not listed"):
        load_document(pdf_path, {})


SOURCES_HEADER = (
    "filename,title,doc_code,publisher,doc_type,department,access_level,version,"
    "effective_date,source\n"
)


def write_sources(tmp_path: Path, *rows: str, header: str = SOURCES_HEADER) -> Path:
    sources_csv = tmp_path / "sources.csv"
    sources_csv.write_text(header + "".join(f"{row}\n" for row in rows), encoding="utf-8")
    return sources_csv


def test_load_sources_reads_every_column(tmp_path: Path) -> None:
    sources_csv = write_sources(
        tmp_path,
        "a.pdf, Bank A – Fees ,A-SOC,Bank A,fees,retail,public,2026.2,2026-10-01,synthetic",
        "b.pdf,Credit Policy,A-CRP,Bank A,credit_policy,credit,internal,3.4,2026-09-15,synthetic",
    )
    sources = load_sources(sources_csv)
    assert sources["a.pdf"] == SourceInfo(
        title="Bank A – Fees",
        doc_code="A-SOC",
        publisher="Bank A",
        doc_type="fees",
        department="retail",
        access_level="public",
        version="2026.2",
        effective_date=date(2026, 10, 1),
        source="synthetic",
    )
    assert sources["b.pdf"].access_level == "internal"


@pytest.mark.parametrize(
    ("access_level", "effective_date", "problem"),
    [
        ("Public", "2026-10-01", "access_level"),  # wrong case is a typo too
        ("secret", "2026-10-01", "access_level"),
        ("public", "01/10/2026", "effective_date"),
        ("public", "", "effective_date"),
    ],
)
def test_load_sources_rejects_an_invalid_value(
    tmp_path: Path, access_level: str, effective_date: str, problem: str
) -> None:
    sources_csv = write_sources(
        tmp_path, f"a.pdf,Fees,A-SOC,Bank A,fees,retail,{access_level},1.0,{effective_date},x"
    )
    with pytest.raises(ValueError, match=rf"(?s)'a\.pdf'.*{problem}"):
        load_sources(sources_csv)


def test_load_sources_rejects_an_unknown_column(tmp_path: Path) -> None:
    header = SOURCES_HEADER.replace("department", "departmnet")
    sources_csv = write_sources(
        tmp_path, "a.pdf,Fees,A-SOC,Bank A,fees,retail,public,1.0,2026-10-01,x", header=header
    )
    with pytest.raises(ValueError, match="departmnet"):
        load_sources(sources_csv)


def extract_lines(items: list[tuple[int, int, str, str]]) -> list[str]:
    """Write (x, y, font, text) items on a page and return the extracted lines."""
    with pymupdf.open() as doc:
        page = doc.new_page()
        for x, y, font, text in items:
            page.insert_text((x, y), text, fontname=font)
        return extract_page(page)[0].split("\n")


BOLD, PLAIN = "hebo", "helv"


def test_bold_lines_are_marked_as_headings() -> None:
    lines = extract_lines([(50, 50, BOLD, "CREDIT LIMIT"), (50, 80, PLAIN, "The Bank sets it.")])
    assert lines == ["## CREDIT LIMIT", "The Bank sets it."]


@pytest.mark.parametrize("text", ["12", "Use the facilities available 24x7.", "ill " * 31])
def test_bold_numbers_sentences_and_long_lines_are_not_headings(text: str) -> None:
    assert not extract_lines([(50, 50, BOLD, text)])[0].startswith("##")


def test_bold_term_beside_normal_text_is_not_a_heading() -> None:
    lines = extract_lines([(50, 50, BOLD, "Note"), (200, 50, PLAIN, "applies to all cards")])
    assert not any(line.startswith("##") for line in lines)


def test_stray_lowercase_bold_word_is_not_a_heading() -> None:
    lines = extract_lines([(50, 50, PLAIN, "Quote the card"), (50, 70, BOLD, "number")])
    assert lines == ["Quote the card", "number"]


def test_wrapped_heading_is_joined_but_separate_headings_are_not() -> None:
    lines = extract_lines(
        [
            (50, 50, BOLD, "Savings Account (excluding BSBD, KCC"),
            (50, 70, BOLD, "and Salary Package)"),
            (50, 120, BOLD, "INTEREST"),
        ]
    )
    assert lines == ["## Savings Account (excluding BSBD, KCC and Salary Package)", "## INTEREST"]
